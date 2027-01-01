import json
import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog_nested import inspect_nested,nested_graph
from framerudiments.project_importers.filmora_lottie_transform import IDENTITIES,JSON_FILES,track


def static(v):
    return {"a":0,"k":v}


def moving(a,b,*,overshoot=False):
    return {"a":1,"k":[{"t":0,"s":a,"o":{"x":.25,"y":2 if overshoot else .25},
                         "i":{"x":.75,"y":.75}},{"t":10,"s":b}]}


def fixture(root,name):
    three=name.startswith("AE")
    rel,guid=IDENTITIES[name]
    key,filename=JSON_FILES[name]
    folder=root/name
    conf=folder/rel
    conf.parent.mkdir(parents=True)
    defaults={key:filename,**({} if three else {"Overlay":"","Overlay Mask":""})}
    conf.write_text(json.dumps({"GUID":guid,"NAME":name,"OPENGL_TYPE":"OpenGLCode",
                               "PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in defaults.items()]}))
    ks={"a":static([24,24,0]),"s":static([100,100,100]),"p":moving([24,32,0],[40,32,0]),
        "o":static(100),**({"rx":static(0),"ry":moving([0],[40]),"rz":static(0),"or":static([0,0,0])}
                           if three else {"r":moving([0],[30],overshoot=True)})}
    asset={"id":"plate",**({"w":48,"h":48,"u":"images/","p":"not-read.png","e":0}
                          if three else {"layers":[]})}
    layer={"ddd":int(three),"ty":2 if three else 0,"refId":"plate","sr":1,"st":0,"bm":0,"ao":0,
           "ip":0,"op":11,"ks":ks,**({} if three else {"w":48,"h":48})}
    data={"v":"5.12.2","w":64,"h":64,"ip":0,"op":11,"fr":25,"layers":[layer],"assets":[asset]}
    jf=conf.parent/filename
    jf.write_text(json.dumps(data))
    row={"name":name,"location":name,"nested_recipe":inspect_nested(folder,name)}
    assert row["nested_recipe"]["animation_file"]==filename
    return jf,row,data


@pytest.mark.parametrize("name",IDENTITIES)
def test_pinned_native_animation(tmp_path,name):
    jf,row,_=fixture(tmp_path,name)
    three=name.startswith("AE")
    controls={"camera_fov":35} if three else {"matte_channel":"alpha"}
    base=Image.new("RGBA",(64,64),(0,0,0,0))
    plate=Image.new("RGBA",base.size,(100,180,220,255))
    mask=Image.new("RGBA",base.size,(255,255,255,128))
    def render(p):
        graph=nested_graph(row,p,install_root=tmp_path,canvas=base.size,visual_controls=controls)
        inputs={"a":base,"animation-plate":plate}
        if not three:
            inputs["animation-mask"]=mask
        return EffectGraph(graph).render(inputs)
    a,b,c=render(0),render(.5),render(1)
    assert a.tobytes()!=b.tobytes()!=c.tobytes()
    assert a.tobytes()==render(0).tobytes()
    assert a.getpixel((0,0))[3]==0
    assert a.getpixel((24,32))[3]==(255 if three else 128)
    jf.write_bytes(jf.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        render(.5)


def test_spatial_curve_and_overshoot():
    assert track(moving([0],[100],overshoot=True),1,5)[0]>100
    prop=moving([0,0,0],[100,0,0])
    prop["k"][0].update(to=[0,100,0],ti=[0,100,0])
    assert track(prop,3,5,spatial=True)==pytest.approx([50,75,0])
    prop["k"][0]["x"]="expression"
    with pytest.raises(ValueError,match="Unsupported"):
        track(prop,3,5,spatial=True)


def test_unsupported_layers_and_path(tmp_path):
    jf,row,data=fixture(tmp_path,"Animated Overlay")
    data["layers"][0]["parent"]=8
    jf.write_text(json.dumps(data))
    assert inspect_nested(tmp_path/row["name"],row["name"]) is None
