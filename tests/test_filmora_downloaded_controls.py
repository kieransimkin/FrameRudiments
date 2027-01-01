import json
import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_downloaded_controls import IDENTITIES,EXPECTED,inspect_downloaded_control,downloaded_control_graph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph

DEFAULTS={
 "copy":{},
 "empty-mosaic":{"Strength":25,"Feather":50,"Opacity":100,"Reverse":0,"FaceMosaicID":"[]"},
 "masked-mosaic":{"Strength":25,"Feather":50,"Opacity":100,"Reverse":0,"FaceMosaicID":"[]"},
 "blend":{"TexWidth":0,"TexHeight":0,"Premultiplied":1,"Blend":0,"OverlayOpacity":100,"Opacity":100},
 "adjust":{"hue":0,"saturation":0,"brightness":-100,"contrast":0},
 "position":{"scale":1.5,"rotate":0,"position_x":0,"position_y":0},
 "grid":{"TexWidth":8,"TexHeight":8},
 "lut":{"Filter":100,"Exposure":0,"Contrast":0,"Brightness":0,"Saturation":0,"Temperature":0,"Hue":0,"GlobalLutIntensity":100},
}


def resource(tmp_path,identity):
    title,guid,filename,mode=IDENTITIES[identity]
    p=tmp_path/"package"/"Data"
    p.mkdir(parents=True)
    (p/"filter.xml").write_text(f"<Filter><GUID>{guid}</GUID><Name>{title}</Name><Transition>0</Transition><GPUFilter><ConfigFile>{filename}</ConfigFile></GPUFilter></Filter>")
    params=[]
    assert set(DEFAULTS[mode])==EXPECTED[mode]
    for k,v in DEFAULTS[mode].items():
        params.append({"NAME":k,"DEFAULT":v,"TYPE":"int" if isinstance(v,int) else "float",
                       "MIN":-100,"MAX":100})
    doc={"GUID":guid,"NAME":title,"PARAMS":params}
    if mode=="lut":
        doc["TEXTURES"]=[{"TYPE":"image","FILE":"Lut.png"}]
        # A synthetic constant table exercises the exact native loader.
        Image.new("RGBA",(512,512),(120,80,60,255)).save(p/"Lut.png")
    conf=p/filename
    conf.write_text(json.dumps(doc))
    recipe=inspect_downloaded_control(p,identity)
    assert recipe
    row={"key":"fixture","resource_type":identity[0],"resource_id":identity[1],"slug":identity[2],
         "kind":"filter","name":title,"availability":"downloaded-payload","local_package":"package",
         "download_control_recipe":{**recipe,"data_directory":"Data"}}
    report=annotate_native_comparisons({"entries":[row]})
    assert row["native_status"]=="requires-local-download-control-descriptor"
    return conf,row,report


@pytest.mark.parametrize("identity",[i for i,v in IDENTITIES.items() if v[3] in DEFAULTS])
def test_downloaded_resource_graph(tmp_path,identity):
    conf,row,report=resource(tmp_path,identity)
    mode=IDENTITIES[identity][3]
    a=Image.effect_mandelbrot((96,64),(-2,-1,1,1),32).convert("RGBA")
    a.putalpha(180)
    controls={"blend_mode":"over"} if mode=="blend" else None
    inputs={"a":a}
    if mode=="blend":
        inputs["overlay"]=Image.new("RGBA",a.size,(200,10,30,200))
        with pytest.raises(ValueError,match="blend_mode"):
            downloaded_control_graph(row,tmp_path,None)
    if mode=="masked-mosaic":
        controls={"native_grid_size":[8,32],"native_feather":0,"matte_channel":"alpha","Opacity":100,"Reverse":0}
        inputs["source-matte"]=Image.new("RGBA",a.size)
        from PIL import ImageDraw
        ImageDraw.Draw(inputs["source-matte"]).rectangle((20,10,70,55),fill="white")
        with pytest.raises(ValueError,match="source matte"):
            downloaded_control_graph(row,tmp_path,controls)
    g=catalog_preview_graph(report,row["key"],profile_root=tmp_path,visual_controls=controls,source_matte=mode=="masked-mosaic")
    out=EffectGraph(g).render(inputs)
    if mode in ("copy","empty-mosaic"):
        assert out.tobytes()==a.tobytes()
    else:
        assert out.tobytes()!=a.tobytes()
    if mode=="masked-mosaic":
        assert out.getpixel((0,0))==a.getpixel((0,0))
        assert out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    if mode=="lut":
        assert out.getpixel((30,20))==(120,80,60,180)
    conf.write_bytes(conf.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        downloaded_control_graph(row,tmp_path,controls)
