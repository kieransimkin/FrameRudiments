import json
from fractions import Fraction
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_animation import (
    ALGORITHMS,EXTRA_TRANSITIONS,MG2D_RECIPES,NONE_IDS,TRANSITION_TITLES,inspect_animation_reference,
)
from framerudiments.video_clip import VideoGeometryAnimation,VideoPlacement


def fixture(root,kind,name,identity,scene,folder_name="{fixture}"):
    folder=root/folder_name
    folder.mkdir()
    info={"uuid":folder.name,"title":name,"type":256,"category":scene,"Version":2,"isDefaultItem":1}
    (folder/"info.json").write_text(json.dumps(info))
    file="None" if kind=="animation_type_none" else "reference.json"
    (folder/"param.conf").write_text(json.dumps({"Animation":file,"paramValues":{"AnimationScene":scene,"AnimationType":kind}}))
    if file!="None":
        doc={"animation":{"name":name,"stringParam":identity,"type":4 if kind=="animation_type_transition" else 5 if kind=="animation_type_MG2D" else 2},
             "projectName":"test","projectVersion":"1","serializationVersion":15}
        (folder/file).write_text(json.dumps(doc))
    return folder


def catalog(folder):
    recipe=inspect_animation_reference(folder)
    assert recipe
    return annotate_native_comparisons({"entries":[{"key":"ref","kind":"animation-new",
        "location":folder.name,"animation_reference":recipe}]})


TRANSITIONS=list(TRANSITION_TITLES.items())+[(k,v[0]) for k,v in EXTRA_TRANSITIONS.items()]


@pytest.mark.parametrize("identity,name",TRANSITIONS)
@pytest.mark.parametrize("scene",["animation_scene_in","animation_scene_out"])
def test_installed_transition_reference_uses_native_graph(tmp_path,identity,name,scene):
    folder=fixture(tmp_path,"animation_type_transition",name,identity,scene)
    report=catalog(folder)
    image=Image.new("RGBA",(80,64),"#213456")
    ImageDraw.Draw(image).rectangle((10,10,55,48),fill="#ffb13d")
    for p in (0,.5,1):
        graph=catalog_preview_graph(report,"ref",p,install_root=tmp_path)
        with EffectGraph(graph).render({"a":image}) as out:
            assert out.size==image.size
            if p in (0,1):
                visible=(p==1)==(scene=="animation_scene_in")
                assert (out.getchannel("A").getextrema()==(255,255))==visible
                if not visible:
                    assert out.getchannel("A").getextrema()==(0,0)
    graph=catalog_preview_graph(report,"ref",install_root=tmp_path,duration_beats="4",start_beat="8")
    assert graph["nodes"][-1]["timing"]["duration_beats"]==4
    EffectGraph(graph).close()


@pytest.mark.parametrize("identity,entry",ALGORITHMS.items())
def test_algorithm_reference_uses_known_native_node(tmp_path,identity,entry):
    name,mode,direction=entry
    scene="animation_scene_loop" if mode=="roll" else "animation_scene_in"
    folder=fixture(tmp_path,"animation_type_algorithm",name,identity,scene)
    result=catalog_preview_graph(catalog(folder),"ref",install_root=tmp_path,duration_beats="4",start_beat="8")
    if mode=="directional":
        assert result["nodes"][-1]["direction"]==direction
        EffectGraph(result).close()
    else:
        g=result["placement"]
        place=VideoPlacement.from_spec(g,(1920,1080),(1920,1080))
        anim=VideoGeometryAnimation.from_spec(g["animation"])
        assert anim.sample(place,Fraction(8)).offset!=anim.sample(place,Fraction(12)).offset
        assert result["repeat"]==("one-loop-period" if mode=="roll" else "once")


@pytest.mark.parametrize("folder_name,scene",NONE_IDS.items())
def test_none_uses_source_identity(tmp_path,folder_name,scene):
    folder=fixture(tmp_path,"animation_type_none","None",None,scene,folder_name)
    result=catalog_preview_graph(catalog(folder),"ref",install_root=tmp_path)
    assert result=={"nodes":[{"id":"a","type":"source"}],"output":"a"}


def test_reference_metadata_change_rejected(tmp_path):
    folder=fixture(tmp_path,"animation_type_transition","Fade1","0CAA397E-6EB2-4e51-9DF7-B7DDB338EB22","animation_scene_in")
    report=catalog(folder)
    p=folder/"reference.json"
    p.write_text(p.read_text()+" ")
    with pytest.raises(ValueError,match="changed after audit"):
        catalog_preview_graph(report,"ref",install_root=tmp_path)


def test_character_descriptor_returns_native_style_patch(tmp_path):
    from framerudiments.text_unit_animation import TextUnitAnimation
    folder=tmp_path/"{fixture}"
    folder.mkdir()
    scene="animation_scene_in"
    (folder/"info.json").write_text(json.dumps({"uuid":folder.name,"title":"Type Writer","type":256,
        "category":scene,"Version":2,"isDefaultItem":1}))
    (folder/"param.conf").write_text(json.dumps({"Animation":"char.json","paramValues":{
        "AnimationScene":scene,"AnimationType":"animation_type_char"}}))
    xml='<AnimationParam MotionID="" TransitionID="">'
    for kind,vals in ((0,(0,255)),(1,(255,0))):
        xml+=f'<AnimationConfig AnimationType="{kind}" InterpolateType="0" DurationType="1" StartValue="{vals[0]}" EndValue="{vals[1]}" Property="0"/>'
    xml+='</AnimationParam>'
    (folder/"char.json").write_text(json.dumps({"animation":{"name":"Type Writer","charXml":xml,"type":3},
        "projectName":"test","projectVersion":"1","serializationVersion":15}))
    result=catalog_preview_graph(catalog(folder),"ref",install_root=tmp_path,duration_beats="2",start_beat="8")
    assert result["kind"]=="native-timed-subtitle-style-patch"
    anim=TextUnitAnimation(result["style_patch"]["unit_animation"])
    assert anim.easing=="step" and anim.clock=="beat"
    assert anim.duration==2 and anim.start==8
    assert len(result["observed_controls"])==2


@pytest.mark.parametrize("identity,scene,name",[(key,scene,name)
    for key,(names,_) in MG2D_RECIPES.items() for scene,name in names.items()])
def test_motion_graphics_references_render_native_text_units(tmp_path,identity,scene,name):
    from framerudiments.text_unit_animation import TextUnitAnimation
    from test_text_unit_animation import block
    folder=fixture(tmp_path,"animation_type_MG2D",name,identity,"animation_scene_"+scene)
    result=catalog_preview_graph(catalog(folder),"ref",install_root=tmp_path,duration_beats="2",start_beat="8")
    assert result["opaque_reference_id"]==identity
    anim=TextUnitAnimation(result["style_patch"]["unit_animation"])
    b=block()
    image=Image.new("RGBA",(240,120))
    static=Image.new("RGBA",image.size)
    b.draw(static,"ABC DEF")
    anim.draw(b,image,"ABC DEF",1 if scene=="in" else 0)
    assert image.tobytes()==static.tobytes()
    moving=Image.new("RGBA",image.size)
    anim.draw(b,moving,"ABC DEF",.5)
    assert moving.tobytes()!=static.tobytes()
