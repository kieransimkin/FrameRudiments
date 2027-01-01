"""Pinned default-bearing variants from the final Dmitri project."""
import json

import pytest
from PIL import Image
from test_project_importers import transition_payload, zoom_family_effect


@pytest.mark.parametrize("kind",["wall","enhance","blur_default","blur_partial","mini"])
def test_dmitri_final_project_default_variants(kind):
    import base64
    from framerudiments.project_importers import filmora_effects as fx
    from framerudiments.clip_optics import clip_optical_graph
    rows={
        "wall":(fx.TV_WALL_ID,111665,"TVWall","TVwall",b"{269A67C7-69FF-4a54-9BE0-6F74D48C98DF}",b"TV Wall",[],0,0,{"optic":"tile","optic_size":.25}),
        "enhance":(fx.AUTO_ENHANCE_ID,39004,"AutoEnhance","Auto_Enhance",b"{74F7DC04-32D1-48e7-909A-821FCBA38ABC}",b"Auto Enhance",[],0,1,{"optic":"auto_levels","optic_amount":.5}),
        "blur_default":(fx.PHASE_BLUR_ID,38876,"Blur","Blur",b"{8EB857A4-BFFE-4bf9-B9C5-9E935194DAA3}",b"Radial Blur",[],0,0,{"optic":"drawing_blur","optic_amount":.04,"optic_angle":1,"optic_mix":1}),
        "blur_partial":(fx.PHASE_BLUR_ID,38876,"Blur","Blur",b"{FBAC8881-C8E4-447d-854D-A09FE5121EE8}",b"Radial Blur",[("ZoomRate",5,5),("alpha",5,20)],0,1,{"optic":"drawing_blur","optic_amount":.05,"optic_angle":1,"optic_mix":.2}),
        "mini":(fx.MINI_ZOOM_ID,1861898,"Mini zoom","Mini_zoom",b"{E516AB50-4A5A-49fd-B378-A3BE17043CA3}",b"Mini Zoom",[("Range",3,6),("Speed",3,24)],1,0,{"optic":"pulse_zoom","optic_amount":.06,"optic_frequency":.24,"phase_clock":"source"}),
    }
    eid,rid,display,name,marker,label,params,sale,source,expected=rows[kind]
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":sale,"source":source,
          "res_sub_type":0,"res_type":3,"related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
    if kind!="wall":
        info["smart_res_relative_path"]=""
    if kind in ("blur_default","blur_partial"):
        info["resourceState"]=0
    e=zoom_family_effect(eid,display,params,info,marker,label)
    stage=fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)["native"]
    assert stage==expected
    if kind!="mini":
        with Image.new("RGBA",(96,96),(30,50,80,255)) as img:
            img.paste((180,170,140,255),(12,18,37,41))
            with clip_optical_graph([stage]).render({"source":img}) as out:
                assert out.size==img.size and out.tobytes()!=img.tobytes()
                if kind=="wall":
                    assert out.crop((0,0,32,32)).tobytes()==out.crop((32,32,64,64)).tobytes()
    info["source"]=5
    raw=json.dumps(info).encode()
    next(q for q in e["userData"] if q["key"]==12).update(size=len(raw),data=base64.b64encode(raw).decode())
    with pytest.raises(ValueError):
        fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)


def test_dmitri_final_project_rise_dissolve_marker():
    from framerudiments.project_importers import filmora_transitions as tr
    eid="8E84F124-DC5B-475B-A8B8-518393DB1AE4"
    marker=b"{624DAC77-6D34-4614-92EB-8473331ED63A}"
    resource=tr._resource(15734546,"Fade_Dissolve_Up",sale=1,source=0,rate=-1,sub=201)
    q=transition_payload(eid,"Fade Dissolve Up",1,marker,resource,0,800000)
    assert tr._optical_style(q,1)=="rise_dissolve"
    with pytest.raises(ValueError):
        tr._optical_style(q,2)
