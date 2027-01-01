import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers import pin
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_colour_plugins import COMPONENTS,component_rows
from framerudiments.project_importers.filmora_catalog_colour_presets import VIGNETTE


@pytest.mark.parametrize("identity",list(COMPONENTS))
def test_independent_native_component(tmp_path,identity):
    family,name=identity
    rel,guid,mode,mapped=COMPONENTS[identity]
    folder=tmp_path/family
    f=folder/rel
    f.parent.mkdir(parents=True)
    values={k:0 for k in mapped}
    if mode in ("combined","vignette"):
        values.update({k:50 if k=="feather" else 100 if k=="size" else 0 for k in VIGNETTE})
    if mode=="clarity":
        values.update(intensity=0,saturation=100)
    if mode=="lut":
        values.update(alpha=100)
    fields=[{"NAME":k,"DEFAULT":v,"MIN":-100,"MAX":100} for k,v in values.items()]
    fields.append({"NAME":"opaque_vendor_parameter","DEFAULT":0})
    f.write_text(json.dumps({"GUID":guid,"PARAMS":fields}))
    rows=list(component_rows(folder,tmp_path))
    assert len(rows)==1
    row=rows[0]
    report=annotate_native_comparisons({"entries":rows})
    assert row["native_status"]=="requires-local-colour-component-descriptor"
    a=Image.new("RGBA",(96,64),(110,100,80,160))
    ImageDraw.Draw(a).rectangle((20,10,70,55),fill=(220,40,20,160))
    def graph(controls=None):
        return catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)
    if mode=="lut":
        with pytest.raises(ValueError,match="Explicit pinned"):
            graph()
        lut=tmp_path/"invert.cube"
        lut.write_text("LUT_3D_SIZE 2\n"+"".join(f"{1-r} {1-g} {1-b}\n" for b in range(2) for g in range(2) for r in range(2)))
        ctl={"lut_asset":pin(lut),"lut_encoding":"cube-3d-red-fastest"}
    else:
        assert EffectGraph(graph()).render({"a":a}).tobytes()==a.tobytes()
        if mode in ("combined","vignette"):
            ctl={"amount":-80,"size":40}
        elif mode=="clarity":
            ctl={"intensity":75}
        else:
            key=next(iter(mapped))
            ctl={key:75}
    out=EffectGraph(graph(ctl)).render({"a":a})
    assert out.tobytes()!=a.tobytes()
    assert out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    with pytest.raises(ValueError,match="unverified"):
        graph({"opaque_vendor_parameter":1})
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        graph(ctl)
