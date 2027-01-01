import json

import pytest
from PIL import Image, ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_controls import ROOT_CONFIGS, MASK_IDS, inspect_control_recipe


def fixture(tmp_path, name):
    folder=tmp_path/name
    folder.mkdir()
    if name in MASK_IDS:
        (folder/"Data").mkdir()
        path=folder/"Data"/"data.xml"
        path.write_text(f'<TimeLine><Properties><Property key="z.FilterID" value="{MASK_IDS[name]}"/></Properties></TimeLine>')
    else:
        filename,guid=ROOT_CONFIGS[name]
        path=folder/filename
        if name.startswith("Curso"):
            fields={k:("int",0,255,d) for k,d in zip(("ColorR","ColorG","ColorB"),(0,255,0))}
            fields.update({k:("float",0,1,d) for k,d in
                           (("Radius",.1),("Enable",1))})
            if name=="CursoSpotlight":
                fields["Opacity"]=("float",0,1,.3)
            else:
                fields.update({"ZoomRate":("float",0,1,1),"thickness":("float",0,1,.01)})
            fields.update({k:("float",0,100000,500) for k in ("iMouseX","iMouseY")})
        elif name=="Light":
            fields={k:("float",-100,100,0) for k in ("exposure","contrast","highlight","shadow","whiteLevel","blackLevel")}
        else:
            fields={k:("float",0,1,d) for k,d in (("roi_x",0),("roi_y",0),("roi_width",1),("roi_height",1))}
            fields["cropType"]=("int",0,4,0)
        path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"TYPE":t,"MIN":lo,"MAX":hi,"DEFAULT":d}
                                                           for k,(t,lo,hi,d) in fields.items()]}))
    recipe=inspect_control_recipe(folder,name)
    assert recipe is not None
    row={"key":"test","kind":"video-effect","name":name,"location":name,"control_recipe":recipe}
    return annotate_native_comparisons({"entries":[row]}),path


@pytest.mark.parametrize("name", sorted(ROOT_CONFIGS | MASK_IDS))
def test_control_recipe_native_graph(tmp_path,name):
    report,path=fixture(tmp_path,name)
    image=Image.new("RGBA",(96,64),(12,45,117,255))
    ImageDraw.Draw(image).rectangle((33,20,62,40), fill=(240,70,18,255))
    matte=Image.new("RGBA",image.size,"black")
    ImageDraw.Draw(matte).rectangle((20,10,60,50),fill="white")
    controls={}
    if name.startswith("Curso"):
        with pytest.raises(ValueError,match="Explicit pointer"):
            catalog_preview_graph(report,"test",install_root=tmp_path,canvas=image.size)
        controls={"iMouseX":32,"iMouseY":24,"Radius":.25}
    elif name=="Light":
        controls={"exposure":20,"highlight":20}
    elif name=="Ratio Crop":
        controls={"roi_x":.25,"roi_y":.25,"roi_width":.5,"roi_height":.5}
    else:
        with pytest.raises(ValueError,match="Explicit source matte"):
            catalog_preview_graph(report,"test",install_root=tmp_path,canvas=image.size)
    graph=catalog_preview_graph(report,"test",install_root=tmp_path,canvas=image.size,
                                source_matte=True,visual_controls=controls)
    sources={"a":image}
    if name in MASK_IDS:
        sources["source-matte"]=matte
    with EffectGraph(graph).render(sources) as out:
        assert out.size==image.size and out.tobytes()!=image.tobytes()
        if name in MASK_IDS or name=="Ratio Crop":
            assert out.getpixel((0,0))[3]==0 and out.getpixel((48,32))[3]==255
    with pytest.raises(ValueError,match="Unknown installed"):
        catalog_preview_graph(report,"test",install_root=tmp_path,visual_controls={"unknown":1})
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,"test",install_root=tmp_path,source_matte=True,visual_controls=controls)


def test_crop_default_and_boundaries(tmp_path):
    report,_=fixture(tmp_path,"Ratio Crop")
    image=Image.new("RGBA",(96,64),"white")
    for controls in ({},{"roi_width":0}):
        graph=catalog_preview_graph(report,"test",install_root=tmp_path,canvas=image.size,visual_controls=controls)
        with EffectGraph(graph).render({"a":image}) as out:
            assert out.getpixel((10,10))[3]==(255 if not controls else 0)
    for controls in ({"cropType":1},{"roi_width":.8,"roi_x":.3}):
        with pytest.raises(ValueError):
            catalog_preview_graph(report,"test",install_root=tmp_path,visual_controls=controls)
