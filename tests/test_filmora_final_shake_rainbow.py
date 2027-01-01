"""Native graph comparisons for observed installed shake and rainbow effects."""
from fractions import Fraction
from types import SimpleNamespace
import json

import pytest
from PIL import Image
from framerudiments.project_importers import filmora_effects as fx
from framerudiments.clip_optics import ClipOpticalStack, clip_optical_graph
from framerudiments.video_clip import ClipClock
from test_project_importers import zoom_family_effect


@pytest.mark.parametrize("mild",[True,False])
def test_final_dmitri_shake_defaults(mild):
    eid,name,display,marker,label,rid=(fx.MILD_SHAKE_ID,"Mild","Mild",b"{20421A03-4128-4384-991E-BECCFA076806}",b"Mild",111574) if mild else (
        fx.CHAOS_SHAKE_ID,"Chaos_2","Chaos 2",b"{1647BC71-9880-4410-AA9C-7E0B8267A517}",b"Chaos 02",111553)
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,"source":0,"res_sub_type":0,"res_type":3,
          "smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
    e=zoom_family_effect(eid,display,[],info,marker,label)
    result=fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)
    assert result["comparison_defaults"]["Frequency"]==(1 if mild else 166)
    assert [stage["optic"] for stage in result["native"]["stages"]]==(["phase_shake","rgb_split","directional"] if mild else ["phase_shake","rgb_split"])
    stack=ClipOpticalStack([result["native"]],(96,96))
    clock=ClipClock(1000,0,1000,0,1000)
    with Image.new("RGBA",(96,96),"black") as img:
        img.paste("white",(10,20,30,50))
        rendered=[]
        for t in (Fraction(0),Fraction(1,5),Fraction(0)):
            stages,_=stack.sample(clock,t,SimpleNamespace())
            with clip_optical_graph(stages).render({"source":img}) as out:
                rendered.append(out.tobytes())
        assert rendered[0]!=rendered[1] and rendered[0]==rendered[2]
    e["paramList"]=[{"name":"Frequency","fxParam":{"paramType":3,"unValue":2}}]
    with pytest.raises(ValueError,match="authored shake"):
        fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)


@pytest.mark.parametrize("rid,name,marker,label,alpha",[
    (38945,"Rainbow_1",b"{C6FC8F1E-B344-45a4-8102-1A7C04967237}",b"Rainbow 1",41),
    (111581,"Rainbow_2",b"{347E6339-4154-41b8-BFB3-40564A6227C5}",b"Rainbow 2",39)])
def test_final_dmitri_rainbow_alpha(rid,name,marker,label,alpha):
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,"source":1,"res_sub_type":0,"res_type":3,
          "smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
    payload={"Version":3,"ParameterType":1,"_minVal":-100,"_maxVal":100,"_baseRatio":1,"MD5":"1"*32,
             "keyframeSets":[{"_time":5.35,"_value":alpha,"Interpolation":1}]}
    e=zoom_family_effect(fx.RAINBOW_ID,"Rainbow1",[("alpha",5,100)],info,marker,label,
                         maps=[{"key":5,"name":"alpha","keyFrame":{"parameter":json.dumps(payload)}}])
    result=fx.effect_candidate(e,(64,64),profile=fx.REACTIVE_PROFILE)
    stack=ClipOpticalStack([result["native"]],(64,64))
    clock=ClipClock(1000,0,10000,0,10000)
    stages,_=stack.sample(clock,Fraction(107,20),SimpleNamespace())
    assert stages[0]["optic_amount"]==alpha/100
    with Image.new("RGBA",(64,64),(50,50,50,255)) as img:
        with clip_optical_graph(stages).render({"source":img}) as out:
            assert out.tobytes()!=img.tobytes()
    e["paramMapList"][0]["name"]="Bad"
    with pytest.raises(ValueError,match="curve binding"):
        fx.effect_candidate(e,(64,64),profile=fx.REACTIVE_PROFILE)
