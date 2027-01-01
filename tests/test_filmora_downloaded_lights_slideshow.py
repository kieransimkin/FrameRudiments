import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_downloaded_controls import IDENTITIES,inspect_downloaded_control,downloaded_control_graph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph


def resource(tmp_path,identity):
    title,guid,filename,mode=IDENTITIES[identity]
    p=tmp_path/"pkg"/"Data"
    p.mkdir(parents=True)
    (p/"filter.xml").write_text(f"<Filter><GUID>{guid}</GUID><Name>{title}</Name><Transition>0</Transition><GPUFilter><ConfigFile>{filename}</ConfigFile></GPUFilter></Filter>")
    params=[]
    def numeric(k,v,low,high,kind="float"):
        params.append({"NAME":k,"DEFAULT":v,"TYPE":kind,"MIN":low,"MAX":high})
    if mode=="relight":
        for i in range(1,9):
            numeric(f"LightEnable{i}",int(i<=2),0,1,"int")
            for k,labels,v in (("LightType","Directional,Point",1),("MainBody","Both,People,Background",0)):
                params.append({"NAME":k+str(i),"TYPE":"Choice","LIST":labels,"DEFAULT":v})
            numeric(f"LightColor{i}",16711680 if i==1 else 255,0,16777215,"int")
            numeric(f"PositionXX{i}",20 if i==1 else 80,-50,150)
            numeric(f"PositionYY{i}",50,-50,150)
            numeric(f"LightDistance{i}",0,-100,100)
            numeric(f"LightIntensity{i}",100,0,100)
            numeric(f"Highlight{i}",0,0,100)
            numeric(f"LightRadius{i}",40,0,100)
        numeric("Intensity",100,0,100)
    if mode=="slideshow-style":
        for k in ("Speed","Blur","Glow"):
            numeric(k,50,0,100)
    conf=p/filename
    conf.write_text(json.dumps({"GUID":guid,"NAME":title,"PARAMS":params}))
    rec=inspect_downloaded_control(p,identity)
    assert rec
    row={"key":"fixture","resource_type":identity[0],"resource_id":identity[1],"slug":identity[2],
         "kind":"filter","name":title,"availability":"downloaded-payload","local_package":"pkg",
         "download_control_recipe":{**rec,"data_directory":"Data"}}
    report=annotate_native_comparisons({"entries":[row]})
    return conf,row,report


def test_coloured_lights_preserve_subject_alpha(tmp_path):
    identity=next(i for i,v in IDENTITIES.items() if v[3]=="relight")
    conf,row,r=resource(tmp_path,identity)
    a=Image.new("RGBA",(96,64),(30,30,30,127))
    def graph(controls=None,source_matte=False):
        return catalog_preview_graph(r,row["key"],profile_root=tmp_path,canvas=a.size,
                                     visual_controls=controls,source_matte=source_matte)
    out=EffectGraph(graph()).render({"a":a})
    left=out.getpixel((19,32))
    right=out.getpixel((77,32))
    assert left[0]>left[2] and right[2]>right[0]
    assert out.getchannel("A").getextrema()==(127,127)
    assert EffectGraph(graph({"Intensity":0})).render({"a":a}).tobytes()==a.tobytes()
    with pytest.raises(ValueError,match="Explicit source matte"):
        graph({"MainBody1":1})
    mask=Image.new("RGBA",a.size,(0,0,0,0))
    ImageDraw.Draw(mask).rectangle((0,0,47,63),fill=(0,0,0,255))
    selected=EffectGraph(graph({"MainBody1":1,"LightEnable2":0},True)).render({"a":a,"source-matte":mask})
    assert selected.getpixel((77,32))==a.getpixel((77,32))
    conf.write_bytes(conf.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        graph()


@pytest.mark.parametrize("identity",[i for i,v in IDENTITIES.items() if v[3].startswith("slideshow")])
def test_explicit_perspective_slideshow(tmp_path,identity):
    _,row,r=resource(tmp_path,identity)
    a=Image.new("RGBA",(96,64),(40,50,80,255))
    ImageDraw.Draw(a).rectangle((20,10,60,45),fill="red")
    controls={"start_pose":{"plane_rotate_y":-24,"plane_scale_x":.8},"end_pose":{"plane_rotate_y":24,"plane_scale_x":1.2}}
    with pytest.raises(ValueError,match="Explicit start_pose"):
        downloaded_control_graph(row,tmp_path,None,canvas=a.size)
    def render(p):
        spec=catalog_preview_graph(r,row["key"],p,profile_root=tmp_path,canvas=a.size,visual_controls=controls)
        return EffectGraph(spec).render({"a":a})
    assert len({render(p).tobytes() for p in (0,.5,1)})==3
