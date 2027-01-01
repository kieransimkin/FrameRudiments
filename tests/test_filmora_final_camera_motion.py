"""Native comparisons for the remaining authored camera/clone/glitch effects."""
from fractions import Fraction
from types import SimpleNamespace

import pytest
from PIL import Image
from framerudiments.project_importers import filmora_effects as fx
from framerudiments.clip_optics import ClipOpticalStack, clip_optical_graph
from framerudiments.video_clip import ClipClock
from test_project_importers import zoom_family_effect
from test_filmora_final_prism_zoom import curve


CASES=[
    (fx.PERSPECTIVE_CLONE_ID,"Perspective Clone",59927590,"Perspective_Clone",
     b"{12A57E25-C6A5-4513-9451-DA3578EBC5F5}",
     [("Opacity",5,63),("Distance",3,.02),("Amount",5,10),("PerspectiveScale",3,100)]),
    (fx.RGB_EDGE_SHAKE_ID,"RGB Edge Shake",14871154,"RGB_Edge_Shake",
     b"{A385B598-259C-44dc-97D5-D31F96E01E61}",[]),
    (fx.GLITCH16_ID,"Glitch Effect 16",1459046,"Glitch_Effect_16",
     b"{379B986C-E455-4034-A92A-D96ABC425EDA}",[("speed",3,10),("strength",3,.6100000143)]),
    (fx.S_SHAPE_ID,"S-shape Camera Motion",15570194,"S_shape_Camera_Motion_131932",
     b"{EEC2DE28-2C0A-422d-A55D-492F04BA3E26}",[]),
]


def effect(case):
    eid,display,rid,name,marker,params=case
    clone=eid==fx.PERSPECTIVE_CLONE_ID
    rgb=eid==fx.RGB_EDGE_SHAKE_ID
    glitch=eid==fx.GLITCH16_ID
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0 if glitch else 1,
          "source":0 if clone or rgb else 5,"res_sub_type":0,"res_type":3,"related_slug":"",
          "name":name,"resourceRate":-1 if clone else 6,"user_string":{}}
    if not rgb:
        info["smart_res_relative_path"]=""
    return zoom_family_effect(eid,display,params,info,marker,display.encode(),False,
                              [curve("PerspectiveScale",3,62.89,34.02)] if clone else [])


@pytest.mark.parametrize("case",CASES)
def test_dmitri_final_camera_motion(case):
    e=effect(case)
    native=fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)["native"]
    stack=ClipOpticalStack([native],(96,96))
    clock=ClipClock(1000,0,2000,3600000,3602000)
    with Image.new("RGBA",(96,96),"black") as img:
        img.paste("white",(12,18,38,49))
        img.paste("red",(52,43,78,70))
        results=[]
        for t in (3600,Fraction(7201,2),3601,Fraction(7201,2)):
            stages,_=stack.sample(clock,Fraction(t),SimpleNamespace())
            assert all("phase_rate" not in s for s in stages)
            if case[0]==fx.PERSPECTIVE_CLONE_ID:
                assert stages[0]["optic_clone_count"]==10
                assert stages[0]["optic_clone_distance"]==pytest.approx(.02)
                assert stages[0]["optic_clone_scale"]==pytest.approx((62.89+(34.02-62.89)*float(t-3600))/100)
            with clip_optical_graph(stages).render({"source":img}) as out:
                assert out.size==img.size
                results.append(out.tobytes())
        assert results[0]!=results[1] and results[1]==results[3]
    e["display"]="Unrecognized matching version"
    with pytest.raises(ValueError):
        fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)


def test_clone_zero_and_phase_rate_bounds():
    with Image.new("RGBA",(32,32),"blue") as img:
        cfg={"optic":"perspective_clone","optic_clone_count":0}
        with clip_optical_graph([cfg]).render({"source":img}) as result:
            assert result.tobytes()==img.tobytes()
    for cfg in ({"optic":"signal","phase_clock":"source","phase_rate":101},
                {"optic":"outline","phase_rate":1},
                {"optic":"sway","phase_clock":"source","phase_rate":float("nan")}):
        with pytest.raises(ValueError):
            ClipOpticalStack([cfg],(32,32))
