import json

import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_paths import IDENTITIES
from framerudiments import optics

PATH={"points":[[.1,.5],[.6,.5],[.9,.5]],"closed":False}
DEFAULTS={"ImagePath":"","Size":20,"StartNodeSize":100,"EndNodeSize":100,"SizeRandomness":20,
          "Opacity":100,"StartNodeOpacity":100,"EndNodeOpacity":100,"OpacityRandomness":0,
          "Angle":0,"AngleRandomness":20,"ReverseDirection":0,"DiffusionIntensity":1,
          "ReverseDiffusionDirection":0,"LifeSize":1,"LifeOpacity":1,"Spacing":100,"Hue":0,"BlendMode":0}
CONTROLS={"path_spec":PATH,"stamp_size_px":8,"stamp_spacing_px":20,"diffusion_px":0,"seed":77}


def texture():
    im=Image.new("RGBA",(100,80))
    ImageDraw.Draw(im).rectangle((45,36,54,43),fill=(10,220,30,180))
    return im


def test_arc_stamps_are_deterministic_and_reveal_without_relocating():
    im=texture()
    c={"optic":"path_texture_stamps","optic_path_spec":PATH,"optic_stamp_size_px":8,
       "optic_stamp_spacing_px":20,"optic_amount":1,"optic_stamp_seed":42}
    optics.validate(c,1)
    full=optics.render(im,c)
    partial=optics.render(im,dict(c,optic_path_progress=.55))
    assert full.crop((0,0,55,80)).tobytes()==partial.crop((0,0,55,80)).tobytes()
    assert full.getpixel((70,40))[3]>0 and partial.getpixel((70,40))[3]==0
    assert full.getpixel((10,40))[3]>0 and full.getpixel((20,40))[3]==0
    assert optics.render(im,dict(c,optic_mix=0)).tobytes()==im.tobytes()
    assert optics.render(im,dict(c,optic_path_progress=0)).getbbox() is None
    jitter=dict(c,optic_stamp_size_jitter=.5,optic_stamp_diffusion_px=4,optic_stamp_angle_jitter=30)
    assert optics.render(im,jitter).tobytes()==optics.render(im,jitter).tobytes()
    assert optics.render(im,jitter).tobytes()!=optics.render(im,dict(jitter,optic_stamp_seed=43)).tobytes()
    with pytest.raises(ValueError,match="stamp count"):
        optics.render(Image.new("RGBA",(6000,16)),dict(c,optic_stamp_spacing_px=1))


@pytest.mark.parametrize("name",["Vector Path Effect","Vector Path Material Effect"])
def test_installed_descriptor_texture_stamps(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS.items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    with pytest.raises(ValueError,match="Explicit path_spec"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    im=texture()
    graph=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=im.size,
        progress=1,visual_controls=CONTROLS))
    with graph.render({"texture":im}) as result:
        assert result.getbbox() and result.tobytes()!=im.tobytes()
        assert graph.control_descriptors("stamps")["optic_stamp_spacing_px"]["units"]=="pixels"
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=CONTROLS)


def test_closed_path_keeps_single_start_and_reverses_arc_order():
    im=texture()
    c={"optic":"path_texture_stamps","optic_path_spec":{"points":[[.1,.25],[.5,.25],[.5,.75],[.1,.75]],"closed":True},
       "optic_stamp_size_px":8,"optic_stamp_spacing_px":40,"optic_amount":1}
    full=optics.render(im,c)
    assert full.getpixel((10,20))[3]==180
    fwd=optics.render(im,dict(c,optic_path_progress=.26))
    reverse=optics.render(im,dict(c,optic_path_progress=.26,optic_path_reverse=1))
    assert fwd.getpixel((50,20))[3]>0 and fwd.getpixel((10,60))[3]==0
    assert reverse.getpixel((10,60))[3]>0 and reverse.getpixel((50,20))[3]==0
