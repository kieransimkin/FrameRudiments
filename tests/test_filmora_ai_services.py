import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_ai_services import AI_IDENTITIES,pose_corners
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph

DEFAULTS={"EnableTransform":1,"Position_x":.5,"Position_y":.5,"Scale_x":100,"Scale_y":100,
          "Rotation":0,"EnableShadow":0,"nPortraitAlpha":100}


def item(tmp_path,name):
    rel,identity=AI_IDENTITIES["service-effect",name]
    path=tmp_path/"resources/wfx_effect/desc_service"/name/rel
    path.parent.mkdir(parents=True)
    defaults=DEFAULTS if name=="ai_portrait_transform" else {}
    path.write_text(json.dumps({"type":"video_effect","display_name":name,"unique_name":identity,
                                "params":[{"name":k,"default_value":v} for k,v in defaults.items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    return path,report,row


@pytest.mark.parametrize("name",["ai_background_effect","ai_portrait_effect","ai_portrait_transform"])
def test_subject_graphs(tmp_path,name):
    path,report,row=item(tmp_path,name)
    assert row["native_status"]=="requires-local-service-descriptor"
    a=Image.new("RGBA",(96,64),(190,40,20,255))
    processed=Image.new("RGBA",a.size,(30,160,220,255))
    matte=Image.new("RGBA",a.size,(255,255,255,0))
    ImageDraw.Draw(matte).rectangle((20,10,50,40),fill=(0,0,0,255))
    def graph(controls=None,source_matte=True):
        return catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,
                                     source_matte=source_matte,visual_controls=controls)
    with pytest.raises(ValueError,match="Explicit source matte"):
        graph(source_matte=False)
    inputs={"a":a,"source-matte":matte}
    if name!="ai_portrait_transform":
        inputs["processed"]=processed
    out=EffectGraph(graph()).render(inputs)
    if name=="ai_portrait_transform":
        assert out.getpixel((30,20))==a.getpixel((30,20))
        assert out.getpixel((5,5))[3]==0
        shifted=EffectGraph(graph({"Position_x":.75,"nPortraitAlpha":50})).render(inputs)
        assert shifted.getpixel((54,20))[3]==128
        assert shifted.getpixel((25,20))[3]==0
    else:
        inside,outside=(processed,a) if name=="ai_portrait_effect" else (a,processed)
        assert out.getpixel((30,20))==inside.getpixel((30,20))
        assert out.getpixel((5,5))==outside.getpixel((5,5))
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        graph()


def test_explicit_pose_binding_pixel_metric(tmp_path):
    _,report,row=item(tmp_path,"ai_pose_binding")
    assert row["native_status"]=="requires-local-service-descriptor"
    a=Image.new("RGBA",(96,64),(0,0,0,0))
    plate=Image.new("RGBA",a.size,(0,0,0,0))
    ImageDraw.Draw(plate).rectangle((15,20,35,40),fill="red")
    c={"source_points":[[.25,.5],[.5,.5]],"target_points":[[.5,.5],[.75,.5]]}
    assert pose_corners(a.size,c)[0]==[.25,0]
    graph=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=c)
    out=EffectGraph(graph).render({"a":a,"pose-plate":plate})
    assert out.getpixel((49,30))==(255,0,0,255)
    assert out.getpixel((25,30))[3]==0
    # A 24px horizontal segment becomes a 24px vertical segment on 3:2 canvas.
    rotated=dict(c,target_points=[[.5,.25],[.5,.625]])
    assert pose_corners(a.size,rotated)[0]==pytest.approx([.8333333333333,-.125])
    with pytest.raises(ValueError,match="distinct"):
        pose_corners(a.size,dict(c,target_points=[[.5,.5],[.5,.5]]))


def test_combine_boundary_is_inventory_only(tmp_path):
    _,report,row=item(tmp_path,"ai_combine_effect_end")
    assert row["native_status"]=="inventory-container"
    assert row["native_kind"]=="ai-workflow-boundary"
    with pytest.raises(ValueError):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
