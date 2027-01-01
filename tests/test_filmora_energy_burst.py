"""Compound template phases reuse ordinary native clip-effect DAGs."""
from fractions import Fraction
from hashlib import sha256
import json

import pytest
from PIL import Image
from framerudiments.compound_transition import CompoundTransition
from framerudiments.source_dissolves import SourceDissolves
from framerudiments.project_importers import filmora_effects as fx,filmora_energy_burst as energy
from framerudiments.project_importers import filmora_transitions as tr
from test_project_importers import paired_overlay_videos, transition_payload, zoom_family_effect


def test_compound_transition_exact_phases_and_endpoints():
    spec={"duration":"2","phases":[
        {"side":"from","begin":"0","end":"1/2","clip_begin":"0","clip_end":"1","stages":[]},
        {"side":"from","begin":"1/2","end":"1","clip_begin":"1/2","clip_end":"1",
         "stages":[{"optic":"rgb_split","optic_spread":.8}]},
        {"side":"to","begin":"1","end":"2","clip_begin":"1/2","clip_end":"2","stages":[
         {"optic":"phase_shake","phase_clock":"source","optic_frequency":2,"optic_x":.1,"optic_y":.1,"optic_angle":3}]}]}
    recipe=CompoundTransition(spec,(96,96))
    with Image.new("RGBA",(96,96),"black") as a, Image.new("RGBA",(96,96),"black") as b:
        a.paste("white",(12,16,45,67))
        b.paste("orange",(50,20,78,54))
        results=[]
        for t in (0,Fraction(1,8),Fraction(3,8),Fraction(3,4),1,Fraction(3,8)):
            with SourceDissolves.blend(a,b,Fraction(t),"compound_graph",recipe) as out:
                results.append(out.tobytes())
        assert results[0]==results[1]==a.tobytes() and results[4]==b.tobytes()
        assert results[0]!=results[2]!=results[3] and results[2]==results[5]
    spec["phases"][1]["begin"]="3/4"
    with pytest.raises(ValueError,match="cover"):
        CompoundTransition(spec,(96,96))


def test_energy_burst_embedded_exact_template_compiles_native_dags(tmp_path,monkeypatch):
    def effect(eid,display,params,maps=None):
        rid,name=fx.INLINE_RESOURCES[eid]
        resource={"id":rid,"infoType":7,"is_custom":0,"name":name,"res_sub_type":0,
                  "res_type":4 if eid==fx.ENERGY_OVERLAY_ID else 3,"resourceRate":-1,
                  "sale_mode":0 if eid==fx.EXTREME_ID else 1}
        if eid==fx.ENERGY_OVERLAY_ID:
            resource["related_slug"]=""
        result=zoom_family_effect(eid,display,params,resource,maps=maps)
        del result["placeholder"],result["placeholderStatus"]
        return result
    payload={"Version":2,"ParameterType":0,"MD5":"a"*32,
             "keyframeSets":[{"_time":0,"_value":0,"Interpolation":1,"_rightDerivative":400},
                             {"_time":.5,"_value":200,"Interpolation":1,"_leftDerivative":400}]}
    curve={"name":"Frequency","key":3,"keyFrame":{"parameter":json.dumps(payload)}}
    shake=effect(fx.EXTREME_ID,"Extreme",[("Frequency",3,200),("Pos_X",3,.04),("Pos_Y",3,.04)],[curve])
    overlay=effect(fx.ENERGY_OVERLAY_ID,"Energy VFX Overlay 12 16-9",[])
    fast=effect(fx.FAST_ZOOM_ID,"Fast zoom",[])
    template={"timelineInfos":[{"trackInfos":[{"clipList":[{"transSide":side,"tlBegin":begin,"tlEnd":end,
                                                           "effectChainList":[{"effectList":[]},{"effectList":effects}]}]}
                        for side,begin,end,effects in [(2,5200000,20000000,[overlay,shake,fast]),
                                                       (1,0,10000000,[]),
                                                       (1,5200000,10000000,[shake,overlay,fast])]]}]}
    raw=json.dumps(template)
    monkeypatch.setattr(energy,"RAW_SHA",sha256(raw.encode()).hexdigest())
    virtual="0987B8A4-3D48-4EFF-933C-4378A1F518FE"
    q=transition_payload(virtual,"",2,b"{C09628E2-4216-435d-A236-03A8994C7334}",
                         tr._resource(58933762,"Energy_Burst_Conversion_Transition_03",sale=1,source=1,rate=6,sub=203),0,800000)
    q.update(id="",timeline_json_=raw,timelineId=3)
    clip={"tlBegin":0,"tlEnd":800000,"postTransition":q}
    color,alpha=paired_overlay_videos(tmp_path)
    assets={f"effect-overlay:{fx.ENERGY_OVERLAY_ID}:color":color,
            f"effect-overlay:{fx.ENERGY_OVERLAY_ID}:alpha":alpha}
    r=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10000000,assets=assets)
    row=r["optical_edges"][0]
    assert row["style"]=="compound_graph" and len(row["embedded_curve_sha256"])==2
    assert [i["optic"] for i in row["compound_recipe"]["phases"][1]["stages"]]==["phase_shake","pinned_video_overlay","pulse_zoom"]
    recipe=CompoundTransition(row["compound_recipe"],(32,32))
    with Image.new("RGBA",(32,32),"red") as a,Image.new("RGBA",(32,32),"blue") as b:
        with recipe.render(a,b,Fraction(3,8)) as mid:
            assert mid.size==a.size and mid.tobytes()!=a.tobytes()
    q["timeline_json_"]+=" "
    with pytest.raises(ValueError,match="embedded"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10000000,assets=assets)
