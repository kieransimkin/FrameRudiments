from hashlib import sha256
import json
from PIL import Image
import pytest

from framerudiments.cube_lut import render_lut
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_lut import inspect_builtin_lut
from framerudiments.effect_graph import EffectGraph


def pin(path):
    return {"path":str(path),"sha256":sha256(path.read_bytes()).hexdigest()}


@pytest.mark.parametrize("height,encoding",[(1,"rgb-curve-256x1"),(3,"rgb-curve-256x3-row-rgb")])
def test_native_curve_encodings_preserve_alpha_and_exact_channel_lookup(tmp_path,height,encoding):
    path=tmp_path/"curve.png"
    curve=Image.new("RGB",(256,height))
    for y in range(height):
        for x in range(256):
            curve.putpixel((x,y),(255-x,x//2,min(255,x+20)) if height==1 else
                           (255-x,0,0) if y==0 else (0,x//2,0) if y==1 else (0,0,min(255,x+20)))
    curve.save(path)
    source=Image.new("RGBA",(2,1),(20,100,200,75))
    assert render_lut(source,pin(path),encoding).getpixel((0,0))==(235,50,220,75)
    assert render_lut(source,pin(path),encoding,0).tobytes()==source.tobytes()


def test_installed_curve_descriptor_and_component_scope(tmp_path):
    folder=tmp_path/"Aegean"
    data=folder/"Data"
    data.mkdir(parents=True)
    curve=Image.new("RGB",(256,3),"white")
    curve.save(data/"TuneMap_BeachCurve.bmp")
    cfg={"GUID":"A679E80D-8647-4028-A366-6BFFEE34715A","OPENCL":"Aegean.cl","OPENGL":"Aegean.frag","NAME":"Aegean",
         "TEXTURES":[{"TYPE":"image","FILE":"TuneMap_BeachCurve.bmp"},{"TYPE":"image","FILE":"other.png"}],
         "PARAMS":[{"NAME":"alpha","TYPE":"int","DEFAULT":100,"MIN":0,"MAX":100}],"ENCRYPT":"1"}
    path=data/"Aegean.conf"
    path.write_text(json.dumps(cfg))
    recipe=inspect_builtin_lut(folder,"Aegean")
    assert recipe["comparison_scope"]=="lut-component-only"
    assert recipe["unmapped_textures"]==["other.png"]
    row={"key":"test","kind":"video-effect","name":"Aegean","availability":"installed-builtin",
         "location":"Aegean","asset_recipe":recipe}
    report=annotate_native_comparisons({"entries":[row]})
    image=Image.new("RGBA",(4,4),(12,34,56,78))
    with EffectGraph(catalog_preview_graph(report,"test",install_root=tmp_path)).render({"a":image}) as out:
        assert out.getpixel((1,1))==(255,255,255,78)
    path.write_text(path.read_text()+" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,"test",install_root=tmp_path)


def test_opaque_rgba_cube_and_transparent_rejection(tmp_path):
    path=tmp_path/"cube.png"
    import numpy as np
    arr=np.zeros((512,512,4),dtype=np.uint8)
    arr[:,:,:3]=[50,100,150]
    arr[:,:,3]=255
    Image.fromarray(arr).save(path)
    image=Image.new("RGBA",(1,1),(20,60,180,90))
    assert render_lut(image,pin(path),"tiled-64-row-major-rgba-opaque").getpixel((0,0))==(50,100,150,90)
    arr[0,0,3]=0
    Image.fromarray(arr).save(path)
    with pytest.raises(ValueError,match="opaque"):
        render_lut(image,pin(path),"tiled-64-row-major-rgba-opaque")


def test_downloaded_gpu_filter_lut_descriptor_guid_binding(tmp_path):
    from framerudiments.project_importers.filmora_catalog_lut import inspect_downloaded_lut
    package=tmp_path/"pkg"
    data=package/"Data"
    data.mkdir(parents=True)
    guid="36c21516-ee8e-e9ae-331e-b23c7efea542"
    (data/"filter.xml").write_text(f"<Filter><GUID>{guid}</GUID><Name>ContrastTwo</Name><Transition>0</Transition>"
                                   "<GPUFilter><ConfigFile>ContrastTwo.conf</ConfigFile></GPUFilter></Filter>")
    cfg={"GUID":guid,"TEXTURES":[{"TYPE":"image","FILE":"ContrastTwo.png"}],
         "PARAMS":[{"NAME":"alpha","TYPE":"int","DEFAULT":100,"MIN":0,"MAX":100}],
         "OPENCL":"Ash.cl","OPENGL":"ContrastTwo.frag"}
    (data/"ContrastTwo.conf").write_text(json.dumps(cfg))
    Image.new("RGBA",(512,512),(50,80,120,255)).save(data/"ContrastTwo.png")
    recipe=inspect_downloaded_lut(data)
    assert recipe and recipe["kind"]=="downloaded-filter-lut"
    row={"key":"contrast","kind":"colour-filter","name":"Contrast 02","availability":"downloaded-payload",
         "local_package":"pkg","asset_recipe":{**recipe,"data_directory":"Data"}}
    report=annotate_native_comparisons({"entries":[row]})
    image=Image.new("RGBA",(4,4),(200,200,200,90))
    with EffectGraph(catalog_preview_graph(report,"contrast",profile_root=tmp_path)).render({"a":image}) as out:
        assert out.getpixel((0,0))==(50,80,120,90)
    cfg["GUID"]="A679E80D-8647-4028-A366-6BFFEE34715A"
    (data/"ContrastTwo.conf").write_text(json.dumps(cfg))
    assert inspect_downloaded_lut(data) is None
