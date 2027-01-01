"""Model-free camera-first, real registered field geometry, legacy replay regression."""
import math
from pathlib import Path
import hashlib

import numpy as np
import pytest
from PIL import Image

from framerudiments.detail_following_zoom import (
    choose_detail_target, plan_detail_following, expanded_swept_plan,
)
from framerudiments.integrated_full_field import IntegratedFieldPlan, _registered_parent_box
from framerudiments.musical_timing import MusicalTiming
from framerudiments.raster_overscan_zoom import fast_zoom_clock
from framerudiments.raster_pan_atlas import Rect
from framerudiments.smooth_fast_pan import (
    PROFILE, INDEPENDENT, WIDE_REUSE, DEPTH_REUSE, SmoothFastPanCamera, PanSegment,
    prepare_smooth_fast_pan, swept_pan_requirements, select_reused_smooth_pan,
    ReallocatedDepthCurve, _hermite_fraction, _inverse,
)
from framerudiments.timeline import BeatClock


def fixture():
    with Image.new("RGB", (128,128)) as image:
        center, shift = (32,32,96,96), (48,24,112,88)
        decisions = [choose_detail_target(image,(64,64),authored_crop=c)
                     for c in (center,center,shift,center,center)]
    plan = plan_detail_following(1,Rect(0,0,1,1),(64,64),decisions)
    clock = fast_zoom_clock(timing=MusicalTiming(BeatClock(bpm=142),60))
    return plan, clock


def test_camera_first_zoom_speed_unchanged_and_C2_pan_reverse():
    plan, clock = fixture()
    assert clock == {"fps":60.,"first_frame":0,"apex_frame":51,"hold_end_frame":51,
                     "last_frame":101,"recipe_profile":PROFILE}
    pan = SmoothFastPanCamera(plan, clock, aspect=1, segments=[PanSegment(8,45,.03125,-.015625)])
    fixed = SmoothFastPanCamera(plan, clock, aspect=1, segments=[])
    assert pan.mode == INDEPENDENT and pan.segments[0].end-pan.segments[0].start == 37
    assert max(abs(pan(i/10).zoom-fixed(i/10).zoom) for i in range(511)) == 0
    assert pan(0) == pan(101)
    assert pan(51).zoom == 32
    for i in range(0, 52):
        assert pan(i).view.xywh() == pytest.approx(pan(101-i*50/51).view.xywh(), abs=1e-14)
    def x(t):
        v = pan(t).view
        return (v.x0+v.x1)/2
    e=1e-3
    for t in (8,45):
        assert abs((x(t+e)-x(t-e))/(2*e)) < 1e-9
        assert abs((x(t+e)-2*x(t)+x(t-e))/e**2) < 1e-6


def test_approved_wide_profile_exact_window_and_bounded_hermite():
    curve = ReallocatedDepthCurve(17,51,60,(11,),mass=16,pre=1.5,post=1.)
    assert _inverse(curve,9.5) == pytest.approx(20.3742791234, abs=1e-10)
    assert _inverse(curve,13.) == pytest.approx(40.3950403691, abs=1e-10)
    values = [_hermite_fraction(i/1000) for i in range(1001)]
    assert values[0] == 0 and values[-1] == 1
    assert all(a <= b for a,b in zip(values,values[1:]))
    for t in (.4, 1.):
        e=1e-5
        f=_hermite_fraction
        assert (f(t+e)-f(t))/e == pytest.approx((f(t)-f(t-e))/e,abs=1e-4)
        assert (f(t+2*e)-2*f(t+e)+f(t))/e**2 == pytest.approx(
            (f(t)-2*f(t-e)+f(t-2*e))/e**2,abs=.01)


def test_swept_expansion_geometry_proof_and_no_legacy_fallback(tmp_path):
    plan, clock = fixture()
    integrated = IntegratedFieldPlan(plan, 1.)
    camera = SmoothFastPanCamera(plan, clock, aspect=1)
    receipt = swept_pan_requirements(integrated,camera)
    assert receipt["dense_samples"] == 10101 and receipt["exposure_samples"] == 920
    assert receipt["requires_real_source_expansion"] and not receipt["existing_geometry_covers"]
    assert receipt["fields"][0]["extension_pixels_ltrb"] == [0]*4
    with pytest.raises(ValueError,match="expansion"):
        prepare_smooth_fast_pan(integrated,camera)
    expanded = expanded_swept_plan(integrated,receipt)
    for i,d in enumerate(expanded.depths[1:],1):
        p=plan.depths[i]
        assert d.nominal_bounds == p.nominal_bounds
        assert d.output_size[0] >= p.output_size[0] and d.output_size[1] >= p.output_size[1]
        box = _registered_parent_box(expanded,i)
        assert d.output_size == (2*(box[2]-box[0]),2*(box[3]-box[1]))
    new=IntegratedFieldPlan(expanded,1.)
    proof,final = prepare_smooth_fast_pan(new,SmoothFastPanCamera(expanded,clock,aspect=1))
    assert final["existing_geometry_covers"] and len(proof.frames) == 102
    # Native proof cannot be rebound to old geometry even if a filename exists.
    assert proof.geometry_sha256 == new.sha256 != integrated.sha256
    from framerudiments.bounded_integrated import bounded_display_budget, prepare_bounded_integrated_display
    budget = bounded_display_budget(expanded,stripe=8)
    paths, pins = [], []
    for d in expanded.depths:
        yy,xx=np.indices((d.output_size[1],d.output_size[0]))
        image=Image.fromarray(np.uint8(np.repeat(((xx+yy+d.ordinal*3)%255)[...,None],3,axis=2)))
        path=Path(tmp_path)/f"{d.ordinal}.png"
        image.save(path)
        paths.append(path)
        pins.append(hashlib.sha256(path.read_bytes()).hexdigest())
    comp=prepare_bounded_integrated_display(expanded,paths,pins,Path(tmp_path)/"display",
         guard=lambda:None,max_display_bytes=budget["required_disk_bytes"]+1024,
         max_working_bytes=budget["required_working_bytes"]+1024,stripe=8,handoff_zoom=1.)
    cp=comp.prepare_fast_camera((32,32),timing=MusicalTiming(BeatClock(bpm=142),60))
    assert cp.manifest()==proof.manifest()
    with comp.frame(cp,0,(32,32)) as a, comp.frame(cp,101,(32,32)) as b:
        assert a.tobytes()==b.tobytes()


def test_explicit_existing_source_candidate_and_unknown_profile():
    plan, clock=fixture()
    chosen, result=select_reused_smooth_pan(IntegratedFieldPlan(plan,1.),clock,aspect=1)
    assert chosen.mode in (INDEPENDENT,WIDE_REUSE,DEPTH_REUSE)
    assert result["requires_visual_review"]
    assert result["attempts"][0]["camera"]["pan_mode"]==INDEPENDENT
    assert chosen.mode != INDEPENDENT  # independent actual coverage insufficient
    assert result["selected"]["existing_geometry_covers"]
    assert math.isfinite(chosen(40).zoom)
    with pytest.raises(ValueError,match="Unknown smooth pan"):
        SmoothFastPanCamera(plan,clock,aspect=1,mode="legacy")
