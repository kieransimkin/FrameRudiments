"""Exact sequence frame selection and local-only Filmora binding."""
from hashlib import sha256
from fractions import Fraction
from types import SimpleNamespace

import pytest
from PIL import Image
from framerudiments.project_importers import pin
from framerudiments.project_importers import filmora_effects as fx, filmora_glitch_sequence as gl
from framerudiments.clip_optics import ClipOpticalStack, clip_optical_graph
from framerudiments.video_clip import ClipClock
from test_project_importers import zoom_family_effect


def table(path,color,mode="RGB"):
    with Image.new(mode,(512,512),color) as im:
        im.save(path)
    return pin(path)


def test_native_pinned_lut_sequence_exact_clock_and_alpha(tmp_path):
    r=table(tmp_path/"r.png",(255,0,0))
    b=table(tmp_path/"b.png",(0,0,255,255),"RGBA")
    line=tmp_path/"line.png"
    with Image.new("RGBA",(96,96),(255,255,255,0)) as im:
        im.paste((255,255,255,100),(10,20,15,60))
        im.save(line)
    stages=[{"optic":"pinned_lut_sequence","frames":[{"asset":r,"encoding":"tiled-64-row-major-rgb"},
                    {"asset":b,"encoding":"tiled-64-row-major-rgba-opaque"}],
             "rate":"25","clock":"clip_loop","optic_mix":1},
            {"optic":"pinned_image_overlay","asset":pin(line),"optic_mix":1,"blend":"screen"}]
    stack=ClipOpticalStack(stages,(96,96))
    clock=ClipClock(1000,0,1000,3600000,3601000)
    with Image.new("RGBA",(96,96),(0,100,0,127)) as im:
        outputs=[]
        for t,expected in ((Fraction(3600),r),(Fraction(90001,25),b),(Fraction(90002,25),r),(Fraction(90001,25),b)):
            sampled,_=stack.sample(clock,t,SimpleNamespace())
            assert sampled[0]["asset"]==expected and sampled[0]["optic"]=="pinned_lut"
            with clip_optical_graph(sampled).render({"source":im}) as out:
                assert out.getchannel("A").tobytes()==im.getchannel("A").tobytes()
                outputs.append(out.tobytes())
        assert outputs[0]==outputs[2] and outputs[1]==outputs[3] and outputs[0]!=outputs[1]
    table(tmp_path/"b.png",(0,0,255,0),"RGBA")
    with pytest.raises(ValueError,match="hash mismatch"):
        ClipOpticalStack(stages,(96,96))


def test_filmora_glitch_sequence_pins_all_frames_and_original_line(tmp_path,monkeypatch):
    p=tmp_path/"Psychedelic Glitch.conf"
    p.write_text("synthetic descriptor")
    monkeypatch.setattr(gl,"DESCRIPTOR_SHA",pin(p)["sha256"])
    for name,attr in (("data.xml","TIMELINE_SHA"),("filter.xml","XML_SHA"),("t.png","PLACEHOLDER_SHA")):
        f=tmp_path/name
        f.write_text(name)
        monkeypatch.setattr(gl,attr,pin(f)["sha256"])
    refs=[]
    for i in range(43):
        refs.append(table(tmp_path/f"filter_{i:05d}.png",(i,30,80)))
    monkeypatch.setattr(gl,"FRAME_CHAIN_SHA",sha256("".join(r["sha256"] for r in refs).encode()).hexdigest())
    line=tmp_path/"line.png"
    with Image.new("RGBA",(96,96),(255,255,255,100)) as im:
        im.save(line)
    monkeypatch.setattr(gl,"LINE_SHA",pin(line)["sha256"])
    eid=fx.PSYCHEDELIC_GLITCH_ID
    resource={"id":15784394,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":6,
              "sale_mode":1,"source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"",
              "related_slug":"","name":"Psychedelic_Glitch","user_string":{}}
    e=zoom_family_effect(eid,"Psychedelic Glitch",[],resource,b"{125DE729-8500-459d-A4A3-26B801BA36B0}")
    with pytest.raises(ValueError,match="local installed"):
        fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE)
    assets={f"effect-graph:{eid}":p}
    result=fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE,assets=assets)
    assert len(result["native"]["stages"][0]["frames"])==43
    assert result["comparison_defaults"]=={"Color":0,"Strength":100,"Speed":30}
    assert result["native"]["stages"][1]["asset"]==pin(line)
    table(tmp_path/"filter_00042.png",(255,0,0))
    with pytest.raises(ValueError,match="sequence fingerprint"):
        fx.effect_candidate(e,(96,96),profile=fx.REACTIVE_PROFILE,assets=assets)
