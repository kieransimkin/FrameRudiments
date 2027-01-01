import pytest
from PIL import Image
from framerudiments.color_wheels import color_wheels, validate_color_wheels, ZONES
from framerudiments.effect_graph import EffectGraph


def all_zones(config):
    return {z: config for z in ZONES}


@pytest.mark.parametrize("hue,expected", [(60,(255,255,0)), (120,(0,255,0)), (180,(0,255,255)),
                                          (240,(0,0,255)), (300,(255,0,255)), (-60,(255,0,255))])
def test_wheel_hue_rotation(hue, expected):
    with Image.new("RGBA", (32,32), (255,0,0,127)) as source:
        with color_wheels(source, all_zones({"hue": hue})) as result:
            assert result.getpixel((10,10)) == (*expected,127)


def test_wheel_gain_isolated_and_neutral():
    with Image.new("RGBA", (3,1)) as source:
        source.putdata([(64,64,64,255), (128,128,128,127), (240,240,240,255)])
        with color_wheels(source,{}) as result:
            assert result.tobytes()==source.tobytes()
        with color_wheels(source,{"gain":{"exposure":-1}}) as result:
            assert result.getpixel((0,0)) == (64,64,64,255)
            assert result.getpixel((1,0)) == (128,128,128,127)
            assert 120 < result.getpixel((2,0))[0] < 130


def test_wheel_alpha_and_channel_stops():
    with Image.new("RGBA",(2,1)) as source:
        source.putdata([(60,80,100,127),(45,85,230,0)])
        with color_wheels(source,all_zones({"red":1,"green":-1})) as result:
            assert result.getpixel((0,0)) == (120,40,100,127)
            assert result.getpixel((1,0)) == (45,85,230,0)


@pytest.mark.parametrize("config",[{"unknown":{}},{"gain":{"red":True}},{"gain":{"hue":361}},
                                  {"gamma":{"saturation":-1.1}},{"lift":{"red":float("nan")}}])
def test_invalid_wheel(config):
    with pytest.raises(ValueError):
        validate_color_wheels(config)


def test_optical_graph_matches_native():
    config = {"gamma":{"exposure":-.5},"gain":{"hue":184,"red":-.8}}
    graph = EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"w","type":"optical","inputs":["s"],
            "optic":"color_wheels","optic_color_wheels":config,"optic_amount":1}], "output":"w"})
    with Image.new("RGBA",(32,32),(128,200,220,155)) as image:
        with graph.render({"s":image}) as result, color_wheels(image,config) as expected:
            assert result.tobytes()==expected.tobytes()
