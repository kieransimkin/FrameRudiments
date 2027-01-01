import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments import optics
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_background_plugins import COMPONENTS,component_rows


@pytest.mark.parametrize("name",list(COMPONENTS))
def test_plugin_component(tmp_path,name):
    folder=tmp_path/"BackgroundFill"
    rel,guid,keys=COMPONENTS[name]
    f=folder/rel
    f.parent.mkdir(parents=True)
    d={"blurriness":15,"direction":45,"XBlurCenter":.5,"YBlurCenter":.5,"BlurRadius":1,
       "FocusRadius":.1,"Type":1,"Angle":45,"Smoothness":3,"uEclosion":32,
       "RBlurIntension":1,"GBlurIntension":.85,"BBlurIntension":.979}
    params=[{"NAME":k,"DEFAULT":d.get(k,1),"MIN":0,"MAX":200} for k in keys]
    f.write_text(json.dumps({"GUID":guid,"PARAMS":params}))
    rows=list(component_rows(folder,tmp_path))
    assert len(rows)==1
    report=annotate_native_comparisons({"entries":rows})
    row=rows[0]
    def graph(controls=None):
        return catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)
    if name=="Beam Eclosion":
        assert row["native_status"]=="reference-required"
        with pytest.raises(ValueError):
            graph()
        return
    a=Image.new("RGBA",(128,96),(10,20,30,255))
    ImageDraw.Draw(a).rectangle((28,30,90,70),fill=(240,10,20,255))
    if name=="Radial Blur":
        with pytest.raises(ValueError,match="Explicit native radial"):
            graph()
        controls={"native_mode":"radial_zoom_blur","XBlurCenter":.25}
    else:
        controls=None
    g=graph(controls)
    out=EffectGraph(g).render({"a":a})
    assert out.size==a.size
    if name=="Copy":
        assert out.tobytes()==a.tobytes()
    else:
        assert out.tobytes()!=a.tobytes()
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        graph(controls)


@pytest.mark.parametrize("mode",["radial_zoom_blur","radial_spin_blur"])
def test_radial_focus_off_centre(mode):
    a=Image.new("RGBA",(128,96),"navy")
    ImageDraw.Draw(a).rectangle((30,22,40,34),fill="white")
    ImageDraw.Draw(a).rectangle((85,55,108,80),fill="orange")
    def apply(**kwargs):
        return optics.render(a,{"optic":mode,"optic_amount":1,"optic_size":.12,**kwargs})
    centre=apply()
    off=apply(optic_x=-.23,optic_y=-.2)
    assert centre.tobytes()!=off.tobytes()
    assert off.getpixel((35,28))==a.getpixel((35,28))
    assert optics.render(a,{"optic":mode,"optic_amount":0}).tobytes()==a.tobytes()
