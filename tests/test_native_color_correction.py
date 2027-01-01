import pytest
from PIL import Image

from framerudiments.color_correction import color_correction, validate_color_correction
from framerudiments.effect_graph import EffectGraph


def test_global_correction_identity_and_alpha_preservation_across_blocks():
    with Image.new("RGBA",(3,257),(100,100,100,127)) as image:
        image.putpixel((2,256),(0,0,0,0))
        with color_correction(image,{}) as identity:
            assert identity.tobytes() == image.tobytes()
        with color_correction(image,{"brightness":.5}) as bright:
            assert bright.getpixel((0,0)) == (178,178,178,127)
            assert bright.getpixel((2,256)) == (128,128,128,0)
            assert bright.getchannel("A").tobytes() == image.getchannel("A").tobytes()


def test_native_optical_color_correction_reuses_exact_source_operator():
    graph = EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"c","type":"optical","inputs":["s"],
                                     "optic":"color_correction","optic_amount":1,"optic_brightness":.5,
                                     "optic_tint":.25,"optic_vibrance":.2}],"output":"c"})
    with Image.new("RGBA",(32,32),(100,150,45,180)) as image:
        with graph.render({"s":image}) as result, color_correction(image,{"brightness":.5,"tint":.25,"vibrance":.2}) as native:
            assert result.tobytes() == native.tobytes()
            assert graph.control_descriptors("c")["optic_tint"]["range"] == [-1,1]


@pytest.mark.parametrize("config", [{"warmth":2},{"brightness":True},{"exposure":4},{"unmapped":0},{"tint":float("nan")}])
def test_native_color_boundaries(config):
    with pytest.raises(ValueError):
        validate_color_correction(config)


def test_selective_hsl_native_primaries_and_neutrals():
    with Image.new("RGBA",(5,1)) as image:
        image.putdata([(255,0,0,200),(0,255,0,190),(0,0,255,170),(128,128,128,127),(0,0,0,0)])
        with color_correction(image,{"red_hue":1,"blue_saturation":-1,"green_lightness":-1}) as result:
            assert [result.getpixel((i,0)) for i in range(5)] == [(255,255,0,200),(0,0,0,190),(128,128,128,170),
                                              (128,128,128,127),(0,0,0,0)]
        with color_correction(image,{"red_hue":1},mix=.5) as mixed:
            assert mixed.getpixel((0,0)) == (255,128,0,200)


def test_hue_band_wrap_and_smooth_interpolation():
    import colorsys
    import numpy as np
    from framerudiments.color_correction import selective_hsl

    hues = (359.99, 0.01, 15, 30, 45, 60)
    rgb = np.array([[colorsys.hls_to_rgb(h/360,.5,1) for h in hues]],dtype=np.float32)
    adjusted = selective_hsl(rgb,{"red_hue":1})
    actual = [colorsys.rgb_to_hls(*px)[0]*360 for px in adjusted[0]]
    assert abs(actual[0]-actual[1]) < .03
    assert actual[2] == pytest.approx(45,abs=.001)
    assert actual[3] == pytest.approx(30,abs=.001)
    assert actual[4] == pytest.approx(45,abs=.001)
    assert actual[5] == pytest.approx(60,abs=.001)


def test_native_graph_exposes_and_applies_selective_hsl():
    graph = EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"c","type":"optical","inputs":["s"],
                                     "optic":"color_correction","optic_amount":1,
                                     "optic_magenta_hue":-.5}],"output":"c"})
    rows=graph.control_descriptors("c")
    assert rows["optic_magenta_hue"]["range"] == [-1,1]
    assert rows["optic_aqua_lightness"]["default"] == 0
    with Image.new("RGBA",(32,32),(255,0,255,127)) as image:
        with graph.render({"s":image}) as result, color_correction(image,{"magenta_hue":-.5}) as native:
            assert result.tobytes() == native.tobytes()
            assert native.getpixel((0,0)) == (128,0,255,127)


def test_native_color_exact_clock_bases_and_bounds():
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.video_clip import ClipClock
    from framerudiments.color_correction import ColorCorrectionAnimation

    clock=ClipClock(10_000_000,10000000,20000000,20000000,30000000)
    source_time=Fraction(9,4)
    keys={"red_hue":{"keys":[{"time":"0","value":"0"},{"time":"1","value":"1"}]}}
    for basis,expected in (("clip",Fraction(1,4)),("source",Fraction(9,4)),
                           ("timeline",Fraction(5,4)),("beat",Fraction(3,4))):
        animation=ColorCorrectionAnimation.from_spec({"clock":basis,"channels":keys})
        time=animation.sample_time(clock,source_time,SimpleNamespace(beat=.75))
        assert time==expected
        sample=animation.sample({"brightness":.5},time)
        assert sample=={"brightness":.5,"red_hue":float(min(expected,1))}
    with pytest.raises(ValueError):
        ColorCorrectionAnimation.from_spec({"clock":"clip","channels":{"red_hue":{"keys":[{"time":0,"value":2}]}}})
