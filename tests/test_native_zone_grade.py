import numpy as np
import pytest
from PIL import Image
from framerudiments.zone_grade import zone_grade, zone_weight, validate_zone_grade
from framerudiments.effect_graph import EffectGraph


def zone(**kwargs):
    return {"low":-4,"threshold":0,"high":2,"falloff":.5,"direction":"above",**kwargs}


def test_zone_weights_smooth_monotone_and_complementary():
    ev=np.array([-5,-2,-1,0,1,2],dtype=np.float32)
    above=zone_weight(ev,zone())
    below=zone_weight(ev,zone(direction="below"))
    assert np.all(np.diff(above)>=0)
    assert np.allclose(above+below,1)
    assert above[0]==0 and above[-1]==1
    assert 0<above[2]<above[3]<1
    assert np.array_equal(zone_weight(ev,zone(falloff=0)),[0,0,0,1,1,1])


def test_linear_exposure_and_alpha():
    with Image.new("RGBA",(3,1)) as source:
        source.putdata([(64,64,64,255),(180,180,180,127),(45,85,230,0)])
        with zone_grade(source,{"zones":[zone(falloff=0,exposure=1)]}) as result:
            assert result.getpixel((0,0))==(64,64,64,255)
            expected=round(255*(1.055*(2*((180/255+.055)/1.055)**2.4)**(1/2.4)-.055))
            assert result.getpixel((1,0))==(expected,expected,expected,127)
            assert result.getpixel((2,0))==(45,85,230,0)
        with zone_grade(source,{"zones":[zone()]}) as result:
            assert result.tobytes()==source.tobytes()


def test_tint_saturation_and_mix():
    with Image.new("RGBA",(2,1)) as source:
        source.putdata([(100,100,100,127),(180,60,120,255)])
        with zone_grade(source,{"global":{"angle":0,"strength":1}}) as result:
            r,g,b,a=result.getpixel((0,0))
            assert r>g==b and a==127
        with zone_grade(source,{"global":{"saturation":0}}) as result:
            r,g,b,a=result.getpixel((1,0))
            assert r==g==b and a==255
        with zone_grade(source,{"global":{"exposure":2}},mix=0) as result:
            assert result.tobytes()==source.tobytes()


@pytest.mark.parametrize("config",[{"zones":[zone(threshold=3)]},{"zones":[zone(falloff=-1)]},
    {"zones":[zone(direction="other")]},{"zones":[zone(exposure=True)]},{"global":{"angle":361}},
    {"global":{"saturation":float("nan")}},{"zones":[zone()]*17}])
def test_validation(config):
    with pytest.raises(ValueError):
        validate_zone_grade(config)


def test_graph_uses_same_grade():
    config={"zones":[zone(exposure=-1,angle=240,strength=.4,saturation=1.3)]}
    graph=EffectGraph({"nodes":[{"id":"s","type":"source"},
        {"id":"g","type":"optical","inputs":["s"],"optic":"zone_grade","optic_zone_grade":config,
         "optic_amount":1}],"output":"g"})
    with Image.new("RGBA",(32,32),(200,185,220,155)) as source:
        with graph.render({"s":source}) as result, zone_grade(source,config) as expected:
            assert result.tobytes()==expected.tobytes()
