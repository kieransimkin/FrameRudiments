import json
from hashlib import sha256

import numpy as np
import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_raster import render_raster,render_raster_with_alpha,raster_parameter_descriptors
from framerudiments.hdr_signal import pq_decode,pq_encode,hlg_decode,hlg_encode
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_colour import IDENTITIES

DEFAULTS=json.loads(r'''{"generate_lut":{"pointsNums":2},"HDRToSDR":{"k1":0.5,"k3":0.93,"sdr_ip":70,"PqMode":0,"MaxCLL":1000,"inprimary":6,"outprimary":3},"LutProcess":{"Filter":100},"SDRToHDR":{"k1":0.5,"k3":0.93,"sdr_ip":70,"sdrMode":1,"PqMode":0,"MaxCLL":1000},"Tensor Flow Map":{"GetEFG":0,"tensor_sigma":2}}''')


def test_calibrated_pq_and_hlg_round_trip():
    nits=np.array([0,1,100,1000,10000],dtype=np.float64)
    encoded=pq_encode(nits)
    assert encoded[2]==pytest.approx(.5080784,abs=1e-7)
    assert encoded[3]==pytest.approx(.7518271,abs=1e-7)
    assert np.allclose(pq_decode(encoded),nits,rtol=1e-9,atol=1e-8)
    code=np.array([[[.15,.4,.6],[.5,.5,.5],[1.,1.,1.]]])
    assert np.allclose(hlg_encode(hlg_decode(code,1000,1.2,"rec2020"),1000,1.2,"rec2020"),code,atol=1e-7)
    assert np.allclose(hlg_decode(np.ones((1,1,3)),1000,1.2,"rec2020"),1000,atol=.001)
    a=Image.new("RGBA",(32,32),(255,255,255,180))
    cfg={"raster_type":"sdr_to_hdr_preview","hdr_white_nits":100}
    x=render_raster(a,cfg)
    assert x.getpixel((3,3))==(130,130,130,180)
    back=render_raster(x,{"raster_type":"hdr_to_sdr_preview","hdr_tone_map":"clip"})
    assert back.getpixel((3,3))[0]>=253
    with pytest.raises(ValueError,match="exact zero or full mix"):
        render_raster(a,dict(cfg,raster_mix=.5))
    assert not raster_parameter_descriptors(cfg)["raster_mix"]["animatable"]


def test_structure_tensor_stays_tile_and_polarity_invariant():
    raw=np.zeros((69,83,4),dtype=np.uint8)
    raw[...,3]=255
    raw[:,42:,:3]=255
    a=Image.fromarray(raw)
    cfg={"raster_type":"structure_tensor","tensor_sigma":2}
    out=render_raster(a,cfg)
    pix=np.asarray(out)
    assert tuple(pix[30,41,:3])==(255,128,255)
    assert tuple(pix[30,3,:3])==(128,128,0)
    reverse=raw.copy()
    reverse[...,:3]=255-reverse[...,:3]
    assert render_raster(Image.fromarray(reverse),cfg).tobytes()==out.tobytes()
    assert render_raster_with_alpha(a,cfg,original_alpha=a.getchannel("A"),tile_rows=1)[1].tobytes()==a.getchannel("A").tobytes()


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_actual_colour_reference(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-explicit-colour-signal-tensor-or-lut-reference"
    if name in ("HDRToSDR","SDRToHDR"):
        controls={"transfer":"pq","primaries":"rec2020","white_nits":100}
    elif name=="generate_lut":
        controls={"curves":{"channels":{"red":{"knots":[[0,0],[1,.5]],
                  "first_controls":[[.3,.15]],"second_controls":[[.7,.35]]}}}}
    elif name=="LutProcess":
        lut=tmp_path/"reference.png"
        pixels=np.tile(np.arange(256,dtype=np.uint8)[None,:,None],(1,1,3))
        pixels[...,0]=255-pixels[...,0]
        Image.fromarray(pixels).save(lut)
        controls={"lut_asset":{"path":str(lut),"sha256":sha256(lut.read_bytes()).hexdigest()},
                  "lut_encoding":"rgb-curve-256x1"}
    else:
        controls=None
    a=Image.new("RGBA",(64,48),(200,100,50,180))
    g=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls))
    with g.render({"a":a}) as out:
        assert out.tobytes()!=a.tobytes() and out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)
