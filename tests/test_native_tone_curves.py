import numpy as np
import pytest
from PIL import Image
from framerudiments.tone_curves import ToneCurve, ToneCurves, tone_fraction
from framerudiments.effect_graph import EffectGraph


def line(a,b):
    from fractions import Fraction as F
    a,b=F(a),F(b)
    return {"knots":[["0",str(a)],["1",str(b)]],
            "first_controls":[["1/3",str(a+(b-a)/3)]],
            "second_controls":[["2/3",str(a+(b-a)*2/3)]]}


def test_tone_curve_bisection_inverts_nonuniform_x_and_clamps():
    curve=ToneCurve.from_spec({"knots":[["1/4","0"],["3/4","1"]],
        "first_controls":[["1/4","0"]],"second_controls":[["1/4","1"]]})
    # Bezier at parameter 1/2: x=5/16, y=1/2.
    assert curve.sample(np.array([0,.25,.3125,.75,1])).tolist()==pytest.approx([0,0,.5,1,1])
    assert float(curve.sample(.3125))==pytest.approx(.5)
    assert str(tone_fraction("0.0038461538461538604","value"))=="9615384615384651/2500000000000000000"


def test_tone_curves_native_luma_and_channel_alpha():
    with Image.new("RGBA",(3,129),(100,100,100,127)) as image:
        native=ToneCurves({"channels":{"luma":line("1/5","1"),"red":line("0","1/2")}})
        with native.apply(image) as result:
            assert result.getpixel((0,128))==(66,131,131,127)
            assert result.getchannel("A").tobytes()==image.getchannel("A").tobytes()
        with ToneCurves({"channels":{"red":line("0","1")}}).apply(image) as result:
            assert result.tobytes()==image.tobytes()


def test_tone_curve_optical_graph_same_native_pixels():
    config={"channels":{"red":line("0","1/2")}}
    graph=EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"curve","type":"optical","inputs":["s"],
        "optic":"tone_curves","optic_curves":config,"optic_amount":1}],"output":"curve"})
    with Image.new("RGBA",(32,32),(200,100,50,180)) as image:
        with graph.render({"s":image}) as result, ToneCurves(config).apply(image) as native:
            assert result.tobytes()==native.tobytes()
            assert result.getpixel((0,0))==(100,100,50,180)


@pytest.mark.parametrize("spec", [
    {"knots":[["0","0"],["0","1"]],"first_controls":[["0","0"]],"second_controls":[["0","1"]]},
    {"knots":[["0","0"],["1","1"]],"first_controls":[["3/4","0"]],"second_controls":[["1/4","1"]]},
    {"knots":[["0","0"],["1","2"]],"first_controls":[["0","0"]],"second_controls":[["1","1"]]},
    {"knots":[["0","0"],["1","1"]],"first_controls":[],"second_controls":[["1","1"]]},
])
def test_reject_invalid_tone_curve_geometry(spec):
    with pytest.raises(ValueError):
        ToneCurve.from_spec(spec)
