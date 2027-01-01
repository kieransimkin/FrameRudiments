import pytest
from PIL import Image
from framerudiments.hue_curves import HueCurves, validate_hue_curves
from framerudiments.effect_graph import EffectGraph


def constant(value,offset="0"):
    return {"offset":offset,"curve":{"knots":[["0",value],["1",value]],
        "first_controls":[["1/3",value]],"second_controls":[["2/3",value]]}}


def test_hue_curve_shift_and_neutral_alpha():
    native=HueCurves({"channels":{"hue_hue":constant("2/3","1/7")}})
    with Image.new("RGBA",(3,1)) as image:
        image.putdata([(255,0,0,200),(128,128,128,127),(0,0,255,170)])
        with native.apply(image) as result:
            assert result.getpixel((0,0))==(255,255,0,200)
            assert result.getpixel((1,0))==(128,128,128,127)
            assert result.getpixel((2,0))==(255,0,255,170)


@pytest.mark.parametrize("name", ["hue_sat","lum_sat","sat_sat"])
def test_cross_property_saturation_gain(name):
    native=HueCurves({"channels":{name:constant("0")}})
    with Image.new("RGBA",(3,1),(255,0,0,200)) as image, native.apply(image) as result:
        assert result.getpixel((0,0))==(128,128,128,200)


def test_native_hue_curves_graph_and_identity():
    config={"channels":{"hue_lum":constant("1/4")}}
    graph=EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"c","type":"optical","inputs":["s"],
                                 "optic":"hue_curves","optic_hue_curves":config,"optic_amount":1}],"output":"c"})
    with Image.new("RGBA",(32,32),(255,0,0,180)) as image:
        with graph.render({"s":image}) as result, HueCurves(config).apply(image) as native:
            assert result.tobytes()==native.tobytes()
            assert result.getpixel((0,0))==(128,0,0,180)
        with HueCurves({"channels":{}}).apply(image) as result:
            assert result.tobytes()==image.tobytes()


def test_periodic_curve_closure_and_crossed_handle_derivative():
    with pytest.raises(ValueError,match="close exactly"):
        validate_hue_curves({"channels":{"hue_sat":{"offset":"0","curve":{"knots":[["0","0"],["1","1"]],
            "first_controls":[["1/3","0"]],"second_controls":[["2/3","1"]]}}}})
    config={"channels":{"sat_sat":{"offset":"0","curve":{"knots":[["0","0"],["1","1"]],
            "first_controls":[["0.50000003","0"]],"second_controls":[[".5","1"]]}}}}
    assert HueCurves(config).tables["sat_sat"][1][2048]==pytest.approx(.5,abs=1e-6)
    with pytest.raises(ValueError, match="periodic"):
        validate_hue_curves({"channels":{"sat_lum":constant("1/2","1/4")}})
