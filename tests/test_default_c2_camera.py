import math
from types import SimpleNamespace
import pytest
from framerudiments.fractal_camera import CameraTimeline
from framerudiments.space_flight import SpaceTimeline


def derivatives(fn,t,h=1e-4):
    return ((fn(t)-fn(t-h))/h,(fn(t+h)-fn(t))/h,
            (fn(t)-2*fn(t-h)+fn(t-2*h))/h**2,
            (fn(t+2*h)-2*fn(t+h)+fn(t))/h**2)


def test_default_camera_c2_and_no_zoom_key_pan_pause():
    rows=[{"at":0,"pan":[0,0],"zoom":1},{"at":1,"zoom":2},
          {"at":2,"pan":[.4,.1],"zoom":4},{"at":3,"zoom":8},
          {"at":4,"pan":[.8,.2],"zoom":16}]
    a=CameraTimeline({"field_camera_timeline":{"clock":"output_seconds","keyframes":rows}})
    assert a.independent and a.pan_path=="linear"
    assert a.path_at(0)==((0.,0.),1)
    assert a.path_at(4)==((.8,.2),16)
    for t in (1,2,3):
        for fn in (lambda x:a.path_at(x)[0][0],lambda x:math.log2(a.path_at(x)[1])):
            left,right,al,ar=derivatives(fn,t)
            assert left==pytest.approx(right,abs=1e-4)
            assert al==pytest.approx(ar,abs=.003)
            assert min(left,right)>0
    assert a.path_at(1)[0][0]>0
    assert a.path_at(3)[0][0]>.4


def test_centered_and_space_c2_sparse_tracks():
    rows=[{"at":0,"center":[.2,.3],"zoom":1},{"at":1,"zoom":2},
          {"at":2,"center":[.8,.7],"zoom":4}]
    a=CameraTimeline({"field_camera_timeline":{"keyframes":rows}})
    assert a.path_at(1)[0]==pytest.approx((.5,.5))
    assert a.path_at(1)[1]==2
    motion=SpaceTimeline({"space_timeline":{"keyframes":[{"at":0,"space_x":0,"space_fov":4},
                      {"at":1,"space_fov":2},{"at":2,"space_x":100,"space_fov":1}]}})
    assert motion.values(SimpleNamespace(output_seconds=1))==pytest.approx({"space_x":50,"space_fov":2})
    assert derivatives(lambda t:motion.values(SimpleNamespace(output_seconds=t))["space_x"],1)[:2]==pytest.approx((93.75,93.75))


def test_explicit_legacy_zoom_weighted_preserved():
    a=CameraTimeline({"field_camera_timeline":{"easing":"linear","keyframes":[
        {"at":0,"pan":[0,0],"zoom":1},{"at":2,"pan":[1,0],"zoom":16}]}})
    assert a.path_at(1)[0][0]==pytest.approx(.8)
    assert not a.independent
