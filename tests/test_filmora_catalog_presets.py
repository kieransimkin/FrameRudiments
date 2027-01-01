import json

import pytest
from PIL import Image, ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog_nested import IDENTITIES
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph, _builtin_groups
from framerudiments.project_importers.filmora_catalog_presets import TRANSITIONS, MASKS, MODERN


def build_mask(root,name):
    if name in MODERN:
        filename,identity=MODERN[name]
        path=root/name/"Data"/(filename+".conf")
    else:
        identity=name
        path=root/(name+".conf")
    path.parent.mkdir(parents=True,exist_ok=True)
    preset,shape=MASKS[identity]
    defaults={"Position_x":.5,"Position_y":.5,"Rotation":0,"Feather":0,"InvMask":False}
    if shape not in ("wipe","external","none"):
        defaults.update(Scale=.5,Horizontal=1.5 if shape in ("ellipse","rectangle") else .9)
    if shape not in ("wipe","band","external","none"):
        defaults["Vertical"]=.9
    if shape in ("rectangle","star"):
        defaults["Radius"]=0 if shape=="rectangle" else .5
    data=json.dumps({"paramList":[{"name":k,"fxParam":{"unValue":v,"valid":True}} for k,v in defaults.items()]})
    path.write_text(json.dumps({"Mask":"" if shape=="none" else data,"paramValues":{"MaskPresetType":preset}}))
    return path,shape


@pytest.mark.parametrize("name",sorted(set(MASKS)-{"AI Mask"} | set(MODERN)))
def test_mask_presets(tmp_path,name):
    path,shape=build_mask(tmp_path/"configs/MaskPreset/default",name)
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-preset-descriptor"
    image=Image.new("RGBA",(96,64),"red")
    matte=Image.new("RGBA",image.size,"black")
    ImageDraw.Draw(matte).rectangle((20,10,60,50),fill="white")
    if shape=="external":
        with pytest.raises(ValueError,match="Explicit source matte"):
            catalog_preview_graph(report,row["key"],install_root=tmp_path)
    graph=catalog_preview_graph(report,row["key"],install_root=tmp_path,source_matte=True)
    sources={"a":image,**({"source-matte":matte} if shape=="external" else {})}
    with EffectGraph(graph).render(sources) as out:
        assert out.size==image.size
        if shape=="none":
            assert out.tobytes()==image.tobytes()
        else:
            assert out.getchannel("A").getextrema()==(0,255)
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,source_matte=True)


@pytest.mark.parametrize("name",sorted(TRANSITIONS))
def test_default_transition(tmp_path,name):
    guid,title,conf,style=TRANSITIONS[name]
    path=tmp_path/"configs/Transition/Default Transitions"/name/"filter.xml"
    path.parent.mkdir(parents=True)
    path.write_text(f"<Filter><GUID>{guid}</GUID><Name>{title}</Name><Transition>1</Transition>"
                    f"<GPUFilter><ConfigFile>{conf}</ConfigFile></GPUFilter></Filter>")
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=report["entries"][0]
    assert row["preset_recipe"]["style"]==style
    a,b=Image.new("RGBA",(32,32),"red"),Image.new("RGBA",(32,32),"blue")
    for t in (0,.5,1):
        with EffectGraph(catalog_preview_graph(report,row["key"],t,install_root=tmp_path)).render({"a":a,"b":b}) as out:
            if t in (0,1):
                assert out.tobytes()==(a if t==0 else b).tobytes()
            elif style.startswith("dip"):
                assert out.getpixel((0,0))==((255,255,255,255) if style=="dip_white" else (0,0,0,255))


def test_container_and_explicit_mask_transition(tmp_path):
    base=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"
    nested=base/"child"/"Data"/"child.conf"
    nested.parent.mkdir(parents=True)
    nested.write_text(json.dumps({"GUID":"9AE1A39B-CF3C-4F62-8EB7-E1B5925A2BE7"}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    container,child=report["entries"]
    assert container["native_status"]=="inventory-container"
    assert child["kind"]=="nested-video-effect" and child["native_status"]=="unmapped"
    assert child["nested_descriptors"][0]["name"]=="Data/child.conf"
    for kind in ("video-transition","video-merge"):
        row={"key":"mask","kind":kind,"name":"MaskBlend","availability":"installed-builtin",
             "descriptors":[{"guid":"9ae1a39b-cf3c-4f62-8eb7-e1b5925a2be7"}]}
        r=annotate_native_comparisons({"entries":[row]})
        with pytest.raises(ValueError,match="Explicit source matte"):
            catalog_preview_graph(r,"mask")
        a,b=Image.new("RGBA",(32,32),"red"),Image.new("RGBA",(32,32),"blue")
        m=Image.new("RGBA",a.size,"black")
        ImageDraw.Draw(m).rectangle((16,0,31,31),fill="white")
        with EffectGraph(catalog_preview_graph(r,"mask",source_matte=True)).render({"a":a,"b":b,"source-matte":m}) as out:
            assert out.getpixel((4,4))!=out.getpixel((24,4))



@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_nested_utilities(tmp_path,name):
    rel,guid=IDENTITIES[name]
    path=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    path.parent.mkdir(parents=True)
    defaults={"Amplitude":50,"Swivel":0,"Tilt":0,"intensity":1,"red":0,"green":255,"blue":0,"strength":10,
              "shadow":10,"direction":0,"blur_length":10,"uSigma":4,"uOffset":1,"uIterations":2,
              "PositionX":.5,"PositionY":.5,"Width":30,"Height":30,"Rotate":0,"uRadius":4,"uStrength":1,
              "BlurWidth":.2,"BlurIntension":3.5,"BlurRadius":1,"Size":2,"alpha":100,
              "Color":16777215,"Intensity":50,"Range":50,"uComplexity":2,
              "fdog_n":1,"fdog_sigma_e":1,"fdog_sigma_r":1.6,"fdog_tau":.99,"fdog_sigma_m":3,"fdog_phi":2,"radio":100}
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in defaults.items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["kind"]=="nested-video-effect")
    assert row["native_status"]=="requires-local-nested-descriptor"
    a=Image.new("RGBA",(96,64),"#00ff00")
    ImageDraw.Draw(a).rectangle((20,12,74,54),fill="white")
    with EffectGraph(catalog_preview_graph(report,row["key"],.3,install_root=tmp_path,canvas=a.size)).render({"a":a}) as out:
        assert out.size==a.size
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size)
