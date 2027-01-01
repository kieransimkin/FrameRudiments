"""Exact Filmora V3 curves mapped onto existing optical graph operations."""
from fractions import Fraction
from types import SimpleNamespace
import json

import pytest
from PIL import Image
from framerudiments.project_importers import filmora_effects as fx
from framerudiments.clip_optics import ClipOpticalStack, clip_optical_graph
from framerudiments.video_clip import ClipClock
from test_project_importers import zoom_family_effect


def curve(name, kind, start, end):
    # Authored source-hour equal Hermite derivatives, exact rational time.
    payload={"Version":3,"ParameterType":0 if kind==3 else 1,"MD5":"a"*32,
             "keyframeSets":[{"_time":3600,"_value":start,"Interpolation":1,"_rightDerivative":end-start},
                             {"_time":3601,"_value":end,"Interpolation":1,"_leftDerivative":end-start}]}
    if kind==5:
        payload.update(_minVal=-100,_maxVal=100,_baseRatio=1)
    return {"key":kind,"name":name,"keyFrame":{"parameter":json.dumps(payload)}}


@pytest.mark.parametrize("prism",[True,False])
def test_dmitri_prism_zoom_all_authored_curves(prism):
    eid=fx.UNDERGROUND_PRISM_ID if prism else fx.CHROMATIC_ZOOM_ID
    name,display,marker,label,rid=("Underground_Prism_870106","Underground Prism",b"{C8A3A8E1-E36C-42b2-90EB-4AD05ECC774D}",b"Underground Prism",1873338) if prism else (
        "4_Chromatic_Zoom","Chromatic_Zoom",b"{2F5E6F85-ABF1-49c0-A023-4519A6DA2F02}",b"Chromatic Zoom",1300092)
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":int(prism),"source":5 if prism else 1,
          "res_sub_type":0,"res_type":3 if prism else 4,"smart_res_relative_path":"","related_slug":"",
          "name":name,"resourceRate":6 if prism else -1,"user_string":{}}
    controls=[("Strength",3,0,100),("Range",3,0,100),("Size",3,0,100),("Blur",3,0,100)] if prism else [
        ("alpha",5,0,100),("offset",3,1,15),("amplitude",3,0,5)]
    e=zoom_family_effect(eid,display,[(n,k,a) for n,k,a,_ in controls],info,marker,label,prism,
                         [curve(n,k,a,b) for n,k,a,b in controls])
    result=fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)
    assert result["native"]["optic"]==("prism" if prism else "chromatic_zoom")
    assert set(result["curve_sha256"])=={q[0] for q in controls}
    stack=ClipOpticalStack([result["native"]],(96,96))
    clock=ClipClock(1000,0,2000,3600000,3602000)
    with Image.new("RGBA",(96,96),"black") as img:
        img.paste("white",(12,18,38,49))
        results=[]
        for t in (3600,Fraction(7201,2),3601,Fraction(7201,2)):
            stages,_=stack.sample(clock,Fraction(t),SimpleNamespace())
            v=stages[0]
            f=float(t-3600)
            assert v["optic_amount"]==pytest.approx(f)
            if prism:
                assert v["optic_size"]==v["optic_softness"]==v["optic_spread"]==pytest.approx(f)
            else:
                assert v["optic_mix"]==pytest.approx(f)
                assert v["optic_spread"]==pytest.approx((1+14*f)/15)
            with clip_optical_graph(stages).render({"source":img}) as out:
                results.append(out.tobytes())
        assert results[0]==img.tobytes() and results[0]!=results[1]!=results[2] and results[1]==results[3]
    e["paramMapList"][0]["key"]=5 if prism else 3
    with pytest.raises(ValueError,match="curve binding"):
        fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)
