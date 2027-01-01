"""Motion descriptors resolve to the existing exact geometry animation."""
from fractions import Fraction
import json
import pytest

from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_motion import NAMED_RECIPES, inspect_motion_recipe
from framerudiments.video_clip import VideoGeometryAnimation, VideoPlacement


def key(time, value, token=7):
    return {"_time": time, "_value": value, "Interpolation": token}


def legacy(*keys):
    return {"ParameterType":0,"_minVal":-100,"_maxVal":100,"_baseRatio":1,"keyframeSets":list(keys)}


def curve(name, data):
    return {"key":3,"name":name,"keyFrame":{"parameter":json.dumps(data)}}


def plan(path, root, **kwargs):
    row={"key":"motion","kind":"clip-motion","location":path.name,"motion_recipe":inspect_motion_recipe(path)}
    report=annotate_native_comparisons({"entries":[row]})
    return catalog_preview_graph(report,"motion",install_root=root,**kwargs)


def samples(result, time):
    geometry=result["placement"]
    base=VideoPlacement.from_spec(geometry,(1920,1080),(1920,1080))
    return VideoGeometryAnimation.from_spec(geometry["animation"]).sample(base,Fraction(time))


def test_actual_schema_beat_clock_and_collapse(tmp_path):
    path=tmp_path/"zoom.conf"
    path.write_text(json.dumps({"Opacity":json.dumps(legacy(key(0,0),key(10000000,100))),
        "Transform":json.dumps({"paramList":[],"paramMapList":[
            curve("Position_x",legacy(key(0,1),key(1,.5))),
            curve("Scale_x",legacy(key(0,0),key(1,100))),
            curve("Scale_y",legacy(key(0,0),key(1,100)))]})}))
    result=plan(path,tmp_path,duration_beats="4",start_beat="16")
    assert result["clock"]=="beat" and result["duration"]=="4"
    assert result["collapsed_scale_endpoints"]==["16"]
    assert samples(result,16).opacity==0
    assert samples(result,18).offset==(480.,0.)
    assert samples(result,20).scale==(1.,1.)
    assert samples(result,20).opacity==1
    assert result["output_parity"]=="unverified"


def test_downloaded_source_clock_last_frame_hold(tmp_path):
    pkg=tmp_path/"pkg"
    data=pkg/"Data"
    data.mkdir(parents=True)
    path=data/"data.json"
    cv={"Version":2,"ParameterType":0,"MD5":"0"*32,
        "keyframeSets":[key(0,50,13),key(1.96,100,15)]}
    effect={"display":"motion","id":"video/effect/motion","paramList":[],
        "paramMapList":[curve("Scale_x",cv)],"thisUId":"fixture","type":3,
        "userData":[{"data":"MQ==","key":50003,"size":1}]}
    path.write_text(json.dumps({"effectChain":{"effectList":[effect],"name":"motion"},
        "outPoint":20000000,"projectName":"test","projectVersion":"1","serializationVersion":1}))
    recipe=inspect_motion_recipe(path,downloaded=True)
    assert recipe
    row={"key":"motion","kind":"clip-motion","local_package":"pkg",
         "motion_recipe":{**recipe,"data_directory":"Data"}}
    report=annotate_native_comparisons({"entries":[row]})
    result=catalog_preview_graph(report,"motion",profile_root=tmp_path,duration_beats="4")
    assert result["source_duration_seconds"]=="2"
    assert result["interpolation_tokens"]["Scale_x"]==[13,15]
    assert samples(result,0).scale[0]==.5
    assert samples(result,Fraction(98,25)).scale[0]==1.
    assert samples(result,4).scale[0]==1.
    path.write_text(path.read_text()+" ")
    with pytest.raises(ValueError,match="changed after audit"):
        catalog_preview_graph(report,"motion",profile_root=tmp_path,duration_beats="4")


@pytest.mark.parametrize("name",sorted(NAMED_RECIPES))
def test_named_native_comparisons_use_native_geometry(tmp_path,name):
    path=tmp_path/"motion.conf"
    path.write_text(json.dumps({"Animation":name}))
    result=plan(path,tmp_path,duration_beats="4",start_beat="16")
    assert result["comparison"]=="named-native-motion"
    if name=="No Motion":
        assert "animation" not in result["placement"]
    else:
        for t in (16,18,20):
            assert samples(result,t).opacity>=0


def test_zero_reverse_offset_is_supported_without_guessing(tmp_path):
    path=tmp_path/"Pause.conf"
    cv=curve("Position_x",legacy(key(0,0),key(1,.5)))
    cv["keyFrame"]["reverseOffset"]=0.
    path.write_text(json.dumps({"Transform":json.dumps({"paramList":[],"paramMapList":[cv]})}))
    assert samples(plan(path,tmp_path),1).offset==(0.,0.)
    cv["keyFrame"]["reverseOffset"]=.5
    path.write_text(json.dumps({"Transform":json.dumps({"paramList":[],"paramMapList":[cv]})}))
    assert inspect_motion_recipe(path) is None


def test_scene_motion_payload_and_folder_pins(tmp_path):
    from framerudiments.project_importers.filmora_catalog_motion import inspect_animation_folder
    folder=tmp_path/"{fixture}"
    folder.mkdir()
    info={"uuid":folder.name,"title":"Fixture","Version":2,"isDefaultItem":1,"type":256,"category":"animation_scene_loop"}
    (folder/"info.json").write_text(json.dumps(info))
    (folder/"param.conf").write_text(json.dumps({"Animation":"scene.json","paramValues":{
        "AnimationScene":"animation_scene_loop","AnimationType":"animation_type_motion"}}))
    cv=legacy(key(0,100,1),key(1,120,1))
    cv["MD5"]="0"*32
    effect={"display":"","enable":True,"id":"video/effect/motion","inPoint":0,
        "internalEffectData":"","locked":False,"outPoint":0,"tlBegin":0,"tlEnd":0,
        "paramList":[],"paramMapList":[curve("Scale_x",cv)],"thisUId":"fixture","type":3,"userData":[]}
    (folder/"scene.json").write_text(json.dumps({"effectChain":{"effectList":[effect],"enable":True,"name":"motion"},
        "outPoint":10000000,"projectName":"test","projectVersion":"1","serializationVersion":15}))
    recipe=inspect_animation_folder(folder,"animation-new")
    assert recipe and recipe["scene"]=="animation_scene_loop"
    row={"key":"motion","kind":"animation-new","location":folder.name,"motion_recipe":recipe}
    report=annotate_native_comparisons({"entries":[row]})
    result=catalog_preview_graph(report,"motion",install_root=tmp_path,duration_beats="2",start_beat="4")
    assert samples(result,4).scale[0]==1
    assert samples(result,6).scale[0]==1.2
    (folder/"param.conf").write_text((folder/"param.conf").read_text()+" ")
    with pytest.raises(ValueError,match="changed after audit"):
        catalog_preview_graph(report,"motion",install_root=tmp_path,duration_beats="2")


def test_panzoom_normalized_crop_reuses_native_affine(tmp_path):
    from framerudiments.project_importers.filmora_catalog_motion import inspect_panzoom
    path=tmp_path/"Zoom.conf"
    curves=[legacy(key(0,a,1),key(10000000,b,1)) for a,b in ((0,.5),(0,.5),(1,.5),(1,.5))]
    path.write_text(json.dumps({"PanZoom":"PANZOOMKEYFRAMESEPARATOR".join(map(json.dumps,curves))})[:-1]+",\n}")
    recipe=inspect_panzoom(path)
    assert recipe
    row={"key":"motion","kind":"pan-zoom","location":path.name,"motion_recipe":recipe}
    report=annotate_native_comparisons({"entries":[row]})
    result=catalog_preview_graph(report,"motion",install_root=tmp_path,duration_beats="4",start_beat="8")
    assert result["comparison"]=="sampled-normalized-crop-native-affine"
    assert samples(result,8).scale==(1.,1.)
    assert samples(result,10).scale==(4/3,4/3)
    assert samples(result,12).scale==(2.,2.)
    assert samples(result,12).offset==(-960.,-540.)


def test_shader_motion_comparisons_reuse_native_optics():
    from PIL import Image, ImageDraw
    from framerudiments.effect_graph import EffectGraph
    from framerudiments.project_importers.filmora_catalog import SHADER_MOTION_COMPARISONS
    image=Image.new("RGBA",(80,64),"#235678")
    ImageDraw.Draw(image).rectangle((10,12,40,36),fill="#ffbb33")
    for rid,slug in SHADER_MOTION_COMPARISONS:
        row={"key":"motion","kind":"clip-motion","resource_id":rid,"slug":slug,
             "resource_type":28,"availability":"downloaded-payload"}
        report=annotate_native_comparisons({"entries":[row]})
        for progress in (.25,1):
            with EffectGraph(catalog_preview_graph(report,"motion",progress)).render({"a":image}) as out:
                assert out.size==image.size
                assert (out.tobytes()==image.tobytes())==(progress==1)


def test_scene_tail_samples_own_declared_outpoint():
    from framerudiments.project_importers.filmora_catalog_motion import _mapped_curve
    cv=legacy(key(0,0,1),key(2,100,1))
    cv["MD5"]="0"*32
    spec,_=_mapped_curve(cv,Fraction(1),Fraction(4),Fraction(199,100),
                         Fraction(1,100),Fraction(0),Fraction(0),"Opacity",trim_scene_tail=True)
    assert spec["keys"][-1]=={"time":"4","value":"199/200"}
    with pytest.raises(ValueError,match="outside template"):
        _mapped_curve(cv,Fraction(1),Fraction(4),Fraction(199,100),
                      Fraction(1,100),Fraction(0),Fraction(0),"Opacity")
