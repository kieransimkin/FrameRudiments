import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers import pin
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_plugins import RECIPES,OPAQUE,EXPECTED,inspect_plugin


def fixture(tmp_path,key):
    if key in RECIPES:
        rel,guid,mode=RECIPES[key]
    else:
        rel,guid=OPAQUE[key]
        mode="reference-required"
    f=tmp_path/"pkg"/rel
    f.parent.mkdir(parents=True)
    values={"color":-1 if mode=="packed" else 65280,"red":0,"green":255,"blue":0,
            "pedestal":30,"tolerance":20,"thickness":0,"feather":0,"shadow":0,
            "spill_suppression":0,"offset":20,"mode":0}
    fields=[{"NAME":k,"DEFAULT":values[k],"MIN":-1 if k=="color" else -10 if k=="thickness" else 0,
             "MAX":16777215 if k=="color" else 255 if k in ("red","green","blue") else 100}
            for k in sorted(EXPECTED.get(mode,[]))]
    if mode=="lut":
        fields=[{"NAME":"lut3dPath"}]
        if key[1]=="LUT":
            fields.append({"NAME":"alpha","DEFAULT":100,"MIN":0,"MAX":100})
    if mode=="alpha-transition":
        fields=[{"NAME":"imagePath"}]
    f.write_text(json.dumps({"GUID":guid,"PARAMS":fields}))
    recipe=inspect_plugin(tmp_path/"pkg",*key)
    assert recipe
    row={"key":"fixture","kind":key[0],"name":key[1],"availability":"installed-builtin","location":"pkg",
         "plugin_recipe":recipe}
    report=annotate_native_comparisons({"entries":[row]})
    return f,report,mode


@pytest.mark.parametrize("key",[k for k,v in RECIPES.items() if v[2] in EXPECTED])
def test_chroma_versions_reuse_native_key(tmp_path,key):
    f,r,mode=fixture(tmp_path,key)
    if mode=="packed":
        with pytest.raises(ValueError,match="colour required"):
            catalog_preview_graph(r,"fixture",install_root=tmp_path)
    controls={"color":65280} if mode=="packed" else None
    g=catalog_preview_graph(r,"fixture",install_root=tmp_path,visual_controls=controls)
    a=Image.new("RGBA",(64,32),(0,255,0,185))
    ImageDraw.Draw(a).rectangle((32,0,63,31),fill=(255,0,0,185))
    out=EffectGraph(g).render({"a":a})
    assert out.getpixel((12,15))[3]==0
    assert out.getpixel((50,15))[3]==185
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,"fixture",install_root=tmp_path,visual_controls=controls)


@pytest.mark.parametrize("key",[k for k,v in RECIPES.items() if v[2]=="lut"])
def test_explicit_lut(tmp_path,key):
    _,r,_=fixture(tmp_path,key)
    with pytest.raises(ValueError,match="hash-pinned"):
        catalog_preview_graph(r,"fixture",install_root=tmp_path)
    path=tmp_path/"invert.cube"
    path.write_text("LUT_3D_SIZE 2\n"+"".join(f"{1-red} {1-green} {1-blue}\n" for blue in range(2) for green in range(2) for red in range(2)))
    g=catalog_preview_graph(r,"fixture",install_root=tmp_path,
                            visual_controls={"lut_asset":pin(path),"lut_encoding":"cube-3d-red-fastest"})
    a=Image.new("RGBA",(16,16),(255,0,0,127))
    assert EffectGraph(g).render({"a":a}).getpixel((4,4))==(0,255,255,127)


def test_alpha_matte(tmp_path):
    _,r,_=fixture(tmp_path,("effect-plugin","AlphaTransition"))
    with pytest.raises(ValueError,match="source matte"):
        catalog_preview_graph(r,"fixture",install_root=tmp_path)
    g=catalog_preview_graph(r,"fixture",.5,install_root=tmp_path,source_matte=True)
    a,b=Image.new("RGBA",(32,16),"red"),Image.new("RGBA",(32,16),"blue")
    matte=Image.new("RGBA",(32,16),"black")
    ImageDraw.Draw(matte).rectangle((16,0,31,15),fill="white")
    out=EffectGraph(g).render({"a":a,"b":b,"source-matte":matte})
    assert out.getpixel((0,0))!=out.getpixel((31,0))


@pytest.mark.parametrize("key",list(OPAQUE))
def test_opaque_reference_required(tmp_path,key):
    _,r,_=fixture(tmp_path,key)
    assert r["entries"][0]["native_status"]=="reference-required"
    with pytest.raises(ValueError):
        catalog_preview_graph(r,"fixture",install_root=tmp_path)
