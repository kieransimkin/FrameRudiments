import pytest
from PIL import Image
from framerudiments.clip_optics import validate_clip_optics, apply_clip_optics
from framerudiments.optics import render
from framerudiments.effect_graph import EffectGraph


def test_independent_channel_offsets_on_transparent_canvas():
    stage={"optic":"channel_offset","optic_red_offset":.25,"optic_green_offset":-.25}
    with Image.new("RGBA",(8,4)) as source:
        source.putpixel((3,2),(255,255,255,255))
        with render(source,stage) as result:
            assert result.getpixel((5,2))==(255,0,0,255)
            assert result.getpixel((1,2))==(0,255,0,255)
            assert result.getpixel((3,2))==(0,0,255,255)
            assert result.getpixel((0,0))[3]==0
        graph=EffectGraph({"nodes":[{"id":"s","type":"source"},
            {"id":"o","type":"optical","inputs":["s"],**stage}],"output":"o"})
        with graph.render({"s":source}) as a,render(source,stage) as b:
            assert a.tobytes()==b.tobytes()


def test_static_stack_applies_after_placement_and_expands_bounds():
    stages=[{"optic":"channel_offset","optic_red_offset":.25},{"optic":"hue","optic_amount":.5}]
    validate_clip_optics(stages,(8,4))
    tile=Image.new("RGBA",(1,1),(255,0,0,255))
    result,origin=apply_clip_optics((tile,(2,2)),(8,4),stages)
    with result:
        assert origin==(0,0)
        assert result.size==(8,4)
        r,g,b,a=result.getpixel((4,2))
        assert r<3 and g>250 and b>250 and a==255


@pytest.mark.parametrize("stages", [[{"optic":"shake"}],[{"optic":"hue","optic_keys":{"optic_amount":[[0,1]]}}],
                                      [{"optic":"channel_offset","optic_red_offset":1.1}],
                                      [{"optic":"hue"}]*17])
def test_reject_dynamic_invalid_or_excessive_stack(stages):
    with pytest.raises(ValueError):
        validate_clip_optics(stages,(32,32))



@pytest.mark.parametrize("clock,start,end", [("clip","0","2"),("source","3600","3602"),
                                               ("timeline","10","12"),("beat","4","6")])
def test_exact_optical_clock_sampling(clock,start,end):
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    stack=ClipOpticalStack([{"optic":"hue_shift","optic_hue_turns":0,
        "animation":{"clock":clock,"channels":{"optic_hue_turns":{"keys":[
            {"time":start,"value":"-1"},{"time":end,"value":"1"}]}}}}],(32,32))
    clock_spec=ClipClock(1,10,12,3600,3602)
    sampled,times=stack.sample(clock_spec,Fraction(3601),SimpleNamespace(beat=5))
    assert sampled[0]["optic_hue_turns"]==0
    assert times==[str(int(start)+1)]
    assert "animation" not in sampled[0]


def test_invalid_curve_channel_and_hull():
    from framerudiments.clip_optics import ClipOpticalStack
    for channel,keys in [("optic_angle",[{"time":"0","value":"0"}]),
        ("optic_hue_turns",[{"time":"0","value":"0","ease":"hermite","out_tangent":"10"},
                            {"time":"1","value":"1","in_tangent":"0"}])]:
        with pytest.raises(ValueError):
            ClipOpticalStack([{"optic":"hue_shift","animation":{"clock":"source","channels":{
                  channel:{"keys":keys}}}}],(32,32))


def test_tinted_halation_alpha_and_zero_controls():
    from framerudiments.optics import render,validate
    from PIL import Image
    config={"optic":"tinted_halation","optic_amount":1,"optic_radius_px":4,"optic_glow":1,
            "optic_tint_red":0,"optic_tint_green":1,"optic_tint_blue":0}
    validate(config,1)
    with Image.new("RGBA",(32,32),(0,0,0,255)) as source:
        source.paste((255,255,255,255),(12,12,20,20))
        source.paste((255,255,255,0),(0,0,4,4))
        with render(source,config) as result:
            assert result.getchannel("A").tobytes()==source.getchannel("A").tobytes()
            r,g,b,a=result.getpixel((10,16))
            assert r==b==0 and g>0 and a==255
            assert result.getpixel((4,1))[:3]==(0,0,0)
        for control in ("optic_amount","optic_glow","optic_mix"):
            with render(source,{**config,control:0}) as result:
                assert result.tobytes()==source.tobytes()


def test_contour_native_beat_clock_exact_period():
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    spec={"optic":"alpha_contour","width":2,"spread":4,"blur":3,"strength":1,
          "palette":["#ff0000","#0000ff"],"core_color":"#ffffff",
          "clock":"beat","period_beats":2,"pulse_depth":.5}
    stack=ClipOpticalStack([spec],(32,32))
    clock=ClipClock(1,0,4,0,4)
    first,_=stack.sample(clock,Fraction(0),SimpleNamespace(beat=0))
    mid,_=stack.sample(clock,Fraction(0),SimpleNamespace(beat=1))
    again,_=stack.sample(clock,Fraction(2),SimpleNamespace(beat=2))
    assert first==again and first!=mid
    assert mid[0]["strength"]==.5 and mid[0]["palette"]==["#0000ff"]*2
    with pytest.raises(ValueError,match="beat clock"):
        ClipOpticalStack([{**spec,"clock":"source"}],(32,32))
