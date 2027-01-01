import json
import math
import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.path_mattes import flatten_cubic_path
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_shape_library import FILES,PREFIX,shape_segments


def library(tmp_path):
    folder=tmp_path/"resources/wfx_effect/desc_service/path_shape"
    folder.mkdir(parents=True)
    for filename,(key,names) in FILES.items():
        (folder/filename).write_text(json.dumps({key:[PREFIX+n+".json" for n in names]}))
        for name in names:
            preset=name.startswith("preset_")
            line=name=="preset_line"
            pts=[{"pos":[0,0]},{"pos":[1,1]}] if line else [{"pos":[0,0]},{"pos":[1,0]},{"pos":[.5,1]}]
            doc={"name":name,"points":pts,**({"closed":not line} if preset else
                 {"auto_scale":True,"scale_ratio":.5,"min_scale":1,"fill":True})}
            (folder/(name+".json")).write_text(json.dumps(doc))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in report["entries"] if x["name"]=="path_shape")
    assert row["native_status"]=="requires-local-service-descriptor"
    assert len(row["service_recipe"]["shapes"])==12
    return folder,report,row


def test_all_shapes_and_changed_descriptor(tmp_path):
    folder,report,row=library(tmp_path)
    a=Image.new("RGBA",(96,64),(0,0,0,0))
    def render(name,**controls):
        graph=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,
                 visual_controls={"shape":name,"bounds":[.25,.25,.5,.5],**controls})
        return EffectGraph(graph).render({"a":a})
    for name in row["service_recipe"]["shapes"]:
        out=render(name,**({"stroke_width":4} if name=="preset_line" else {}))
        assert out.getpixel((48,32))[3]==255 and out.getpixel((5,5))[3]==0
        assert out.getbbox()
    with pytest.raises(ValueError,match="stroke_width"):
        render("preset_line")
    with pytest.raises(ValueError,match="Unknown"):
        render("../outside")
    f=folder/"preset_circle.json"
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        render("preset_rectangle")


def test_curve_conventions():
    # Synthetic quarter curves, not copies of vendor point records.
    preset={"name":"Curved","close":True,"points":[
        {"pos":[.1,.1],"right":[.2,.05],"left":[.05,.2]},
        {"pos":[.9,.1],"right":[.95,.2],"left":[.8,.05]},
        {"pos":[.5,.9],"right":[.3,.85],"left":[.7,.85]}]}
    segments,closed=shape_segments(preset,True)
    assert segments[0][1:3]==[[.2,.05],[.8,.05]]
    result=flatten_cubic_path(segments,closed)
    assert len(result["points"])==96
    assert result["points"][16]==pytest.approx([.5,.0625])
    marker={"name":"End","auto_scale":True,"scale_ratio":1,"min_scale":1,"fill":True,"points":[
        {"pos":[-1,0]},{"pos":[1,0],"right":[-1,2],"left":[1,2]},{"pos":[0,-1]}]}
    segments,closed=shape_segments(marker,False)
    assert segments[0][1:3]==[[0,1],[1,1]]
    assert flatten_cubic_path(segments,closed)["closed"]
    preset["points"][0]["right"]=[math.inf,0]
    with pytest.raises(ValueError):
        shape_segments(preset,True)


def test_native_fill_preserves_alpha():
    im=Image.new("RGBA",(64,48),(45,130,190,128))
    graph={"nodes":[{"id":"a","type":"source"},{"id":"fill","type":"optical","inputs":["a"],
        "optic":"path_fill_polygon","optic_amount":1,
        "optic_path_spec":{"points":[[.25,.25],[.75,.25],[.75,.75],[.25,.75]],"closed":True}}],"output":"fill"}
    g=EffectGraph(graph)
    result=g.render({"a":im})
    assert result.getpixel((32,24))==im.getpixel((32,24))
    assert result.getpixel((3,3))[3]==0
    assert g.render({"a":im},parameter_values={("fill","optic_mix"):0}).tobytes()==im.tobytes()
    graph["nodes"][1]["optic_path_spec"]["closed"]=False
    with pytest.raises(ValueError,match="closed"):
        EffectGraph(graph)
