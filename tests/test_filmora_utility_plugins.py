import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.path_mattes import rounded_rectangle_path
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_utility_plugins import COMPONENTS,component_rows

DEFAULTS={
    "left_upx":0.,"left_upy":0.,"right_upx":1.,"right_upy":0.,"left_downx":0.,"left_downy":1.,"right_downx":1.,"right_downy":1.,
    "left":0.,"right":0.,"top":0.,"bottom":0.,"autoZoom":0,"blurEdges":0,"alpha":100,"invert_mask":0,
    "x":.5,"y":.5,"width":.3,"height":.3,"angle":0.,"Type":0,"Intensity":50,"Opacity":100,
    "Size":3.,"Blur":0.,"Start":16777215,"End":16777215,"Gradient Direction":0,
    "LeftTop":0.,"RightTop":0.,"LeftBottom":0.,"RightBottom":0.,
    "blurStrength":0.,"invertMask":0,"ptsX":.25,"roiX":0.,"roiY":0.,"roiWidth":1.,"roiHeight":1.,"roiAngle":0.,
    "intensity":.8,"size":.1,"centerX":.5,"centerY":.5,"rotation":0.,
}
CONTROLS={"Corner pin":{"left_upx":.15},"Crop":{"left":20.},"Do Mask":{"matte_channel":"alpha"},
          "Face Off":{"matte_channel":"alpha"},"Image Mask":{"matte_channel":"alpha","native_pose":{"x":.15}},
          "Mosaic":{},"Border":{},"Round rectangle":{"LeftTop":70.,"RightBottom":82.},
          "Shape Mask":{"path_spec":{"closed":True,"points":[[.1,.1],[.8,.2],[.5,.9]]}},
          "Circular Tilt Shift":{},"Linear Tilt Shift":{"rotation":30.}}


@pytest.mark.parametrize("name",list(COMPONENTS))
def test_utility_plugin(tmp_path,name):
    folder=tmp_path/"Utility"
    rel,guid,keys=COMPONENTS[name]
    f=folder/rel
    f.parent.mkdir(parents=True)
    params=[{"NAME":k,"TYPE":"string"} if k=="Profile" else
            {"NAME":k,"DEFAULT":DEFAULTS[k],"MIN":-360,"MAX":16777215} for k in keys]
    f.write_text(json.dumps({"GUID":guid,"PARAMS":params}))
    rows=list(component_rows(folder,tmp_path))
    assert len(rows)==1
    row=rows[0]
    report=annotate_native_comparisons({"entries":rows})
    assert row["native_status"]=="requires-local-utility-component-descriptor"
    a=Image.new("RGBA",(128,96),(30,40,65,255))
    ImageDraw.Draw(a).rectangle((20,20,80,70),fill=(255,40,30,255))
    mask=Image.new("RGBA",a.size)
    ImageDraw.Draw(mask).rectangle((30,10,105,85),fill="white")
    if name=="Border":
        a.putalpha(mask.getchannel("A"))
    def graph(controls=CONTROLS[name],source_matte=True):
        return catalog_preview_graph(report,row["key"],install_root=tmp_path,
                                     canvas=a.size,source_matte=source_matte,visual_controls=controls)
    if name in ("Do Mask","Face Off","Image Mask"):
        with pytest.raises(ValueError,match="source matte"):
            graph(source_matte=False)
    out=EffectGraph(graph()).render({"a":a,"source-matte":mask,"replacement":Image.new("RGBA",a.size,"yellow")})
    assert out.size==a.size and out.tobytes()!=a.tobytes()
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        graph()


def test_independent_corner_path():
    spec=rounded_rectangle_path((128,96),[1,0,0,0])
    assert len(spec["points"])<=128
    a=Image.new("RGBA",(128,96),"orange")
    g=EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"r","type":"optical","inputs":["a"],
                        "optic":"path_fill_polygon","optic_amount":1,"optic_path_spec":spec}],"output":"r"})
    out=g.render({"a":a})
    assert out.getpixel((0,0))[3]==0
    assert out.getpixel((127,0))[3]==255
    assert rounded_rectangle_path((64,64),[1,1,1,1])["closed"]
