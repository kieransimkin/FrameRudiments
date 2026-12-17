from contextlib import closing
from math import log2
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_integration import evaluate_effect_graph
from framerudiments.fractal_camera import CameraTimeline
from framerudiments.io import sha256, write_json
from framerudiments.motion import Motion
from framerudiments.raster_detail import RasterMovesSession
from framerudiments.raster_lod_fade import frame_depth_weights
from framerudiments.timeline import BeatClock
from test_raster_detail_motion import engine, project
from test_variable_bpm_words import beat_document, clock

__all__ = ["engine", "project"]


KEYS = [
    {"at": 0, "center": [.31, .51], "zoom": 2},
    {"at": 1, "center": [.40, .42], "zoom": 2.6},
    {"at": 3, "center": [.63, .51], "zoom": 4},
    {"at": 4, "center": [.68, .47], "zoom": 3.2},
]


def config(**options):
    return {
        "field_camera_timeline": {"clock": "source_beat", "keyframes": KEYS, "easing": "continuous", **options},
        "rastermoves_zoom": {},
    }


def speeds(fn, at, dt=1e-5):
    return (fn(at) - fn(at - dt)) / dt, (fn(at + dt) - fn(at)) / dt


def test_continuous_camera_passes_keys_without_overshoot_or_pausing():
    camera = CameraTimeline(config())
    for key in KEYS:
        p, z = camera.path_at(key["at"])
        assert p == tuple(key["center"])
        assert z == key["zoom"]
    x_speed = speeds(lambda t: camera.path_at(t)[0][0], 1)
    z_speed = speeds(lambda t: log2(camera.path_at(t)[1]), 1)
    assert x_speed[0] == pytest.approx(x_speed[1], rel=1e-4)
    assert z_speed[0] == pytest.approx(z_speed[1], rel=1e-4)
    assert x_speed[0] > .05 and z_speed[0] > .1
    assert speeds(lambda t: camera.path_at(t)[0][1], 1) == pytest.approx((0, 0), abs=1e-5)
    for a, b in zip(KEYS, KEYS[1:]):
        for t in np.linspace(a["at"], b["at"], 81):
            position, zoom = camera.path_at(t)
            for val, va, vb in zip((*position, zoom), (*a["center"], a["zoom"]), (*b["center"], b["zoom"])):
                assert min(va, vb) - 1e-10 <= val <= max(va, vb) + 1e-10


def test_continuous_camera_preserves_explicit_cut_and_lod_planner_covers_curve():
    from framerudiments.raster_lod_fade import depth_for_zoom
    from framerudiments.raster_timeline_plan import compile_timeline_depth_plan

    keys = [dict(row) for row in KEYS]
    keys[1]["easing"] = "step"
    camera = CameraTimeline(config(keyframes=keys))
    assert camera.path_at(3, left=True) == (tuple(keys[1]["center"]), keys[1]["zoom"])
    assert camera.path_at(3) == (tuple(keys[2]["center"]), keys[2]["zoom"])
    regions = dict(compile_timeline_depth_plan(camera, (128, 128), (128, 128), 1, 2).boxes_by_depth)
    for t in np.linspace(0, 4, 721):
        (cx, cy), zoom = camera.path_at(t)
        x, y, radius = 128 * cx, 128 * cy, 64 / zoom
        depth = depth_for_zoom(zoom, 1, 2)
        assert any(a <= max(0, x-radius) and b <= max(0, y-radius) and
                   c >= min(128, x+radius) and d >= min(128, y+radius)
                   for a, b, c, d in regions[depth])


@pytest.mark.parametrize("measured", [False, True])
def test_smooth_phase_keeps_beat_anchors_and_has_continuous_velocity(measured):
    if measured:
        doc = beat_document(origin=2)
        times = [row["frame"] / 8000 for row in doc["beats"]]
        beat_clock = clock(doc)
    else:
        times = [.1, .4, 1.25, 1.7]
        beat_clock = BeatClock(beats=times)
    for t in times:
        assert beat_clock.smooth_beat_at(t) == beat_clock.beat_at(t)
        left, right = speeds(beat_clock.smooth_beat_at, t, 1e-6)
        assert left == pytest.approx(right, abs=5e-5)
        assert left > 0.
    samples = [beat_clock.smooth_beat_at(t) for t in np.linspace(times[0], times[-1], 300)]
    assert all(a < b for a, b in zip(samples, samples[1:]))


def test_smooth_native_motion_keeps_samples_and_passes_through_pips():
    motion = Motion({"pattern": "sway", "interpolate": True}, None, None)
    for pip in range(-130, 130):
        t = pip / 64
        assert motion._sample_beat(t, smooth=True) == motion._sample_beat(t)
    t = 9 / 64
    cubic = speeds(lambda beat: motion._sample_beat(beat, smooth=True)[0], t, 1e-7)
    linear = speeds(lambda beat: motion._sample_beat(beat)[0], t, 1e-7)
    assert cubic[0] == pytest.approx(cubic[1], abs=1e-5)
    assert abs(linear[0] - linear[1]) > .01


def test_motion_gain_envelope_uses_beat_keys_and_bounds_tile_planning():
    shot = config(motions=[{"target": "zoom", "axis": "x", "amount": .75, "clock": "beat",
                           "gain_keyframes": [{"at": 1, "gain": 0}, {"at": 3, "gain": .5},
                                              {"at": 5, "gain": 0}],
                           "motion": {"pattern": "sway", "rate": .5, "phase_beats": -.25}}])
    t = CameraTimeline(shot)
    motion = t.motions["zoom"]
    low, high = t.zoom_motion_factors
    assert high == 2 ** .375 and low == 2 ** -.375
    assert motion.gain_at(0) == motion.gain_at(6) == 0
    assert motion.gain_at(2) == motion.gain_at(4) == .25
    assert motion.at(0) == motion.at(6) == 0
    assert speeds(motion.gain_at, 3) == pytest.approx((0., 0.), abs=1e-5)
    values = t.values(SimpleNamespace(source_beat=2., beat=0.))
    assert values["field_camera_zoom"] == t.path_at(2.)[1]


def test_hybrid_reversal_fades_to_same_depth_on_each_side_of_boundary():
    older = (2.6, 2.6, 2.6)
    above, below = 2.00001, 1.99999
    assert frame_depth_weights(above, 1, 4, older) == {2: 1.}
    weights = frame_depth_weights(above, 1, 4, older, zoom_blend=.4)
    assert sum(weights.values()) == pytest.approx(1.)
    assert weights[2] < 1e-8
    assert frame_depth_weights(below, 1, 4, older, zoom_blend=.4) == {1: 1.}


def test_compositor_uses_smooth_beat_for_camera_motion_and_model_keys(project, monkeypatch):
    def tile(self, image, mask=None, **kwargs):
        self.generated_tiles += 1
        return image.resize((image.width * 2, image.height * 2), Image.Resampling.BICUBIC)

    monkeypatch.setattr(RasterMovesSession, "tile", tile)
    art = project.base / "gradient.png"
    pixels = np.linspace(0, 255, project.width, dtype=np.uint8)
    Image.fromarray(np.tile(pixels, (project.height, 1))).save(art)
    times = [0., .5, 1.2, 1.6, 2.1]
    grid = project.base / "camera-grid.json"
    write_json(grid, {"beats": times, "source_sha256": project.audio_ref["sha256"]})
    shot = config(beat_interpolation="smooth", motions=[
        {"target": "pan_x", "amount": .05, "interpolation": "smooth", "motion": {"pattern": "sway"}},
    ])
    shot["rastermoves_zoom"].update(lod_blend_frames=5, lod_blend_mode="hybrid", depth_tree={
        "clock": "source_beat",
        "keyframes": [{"at": 1.1, "set": {"session": {"model": "alternate"}}}],
    })
    camera = {"id": "camera", "type": "viewport_camera", "inputs": ["frame"], **shot}
    spec = {"nodes": [{"id": "frame", "type": "source"}, camera], "output": "camera"}
    data = dict(project.data, effect_graph=spec,
                background={"image": {"path": art.name, "sha256": sha256(art)}},
                clock={**project.data["clock"], "beat_grid": {"path": grid.name, "sha256": sha256(grid)}})
    with closing(Compositor(Project(data, project.base))) as comp:
        ctx = comp.context(36)
        assert ctx.smooth_source_beat != ctx.source_beat
        t = comp.effect_graph.raster_camera_timelines["camera"]
        tree = comp.effect_graph.raster_depth_trees["camera"]
        assert t.time_at(ctx) == ctx.smooth_source_beat
        shifted = SimpleNamespace(source_beat=0., smooth_source_beat=1.2)
        assert tree.at(shifted)[0][0] == pytest.approx(t.path_at(1.1)[1])
        renders = {n: comp.frame(n, apply_quality=False)[0].tobytes() for n in (22, 36, 47)}
        assert len(set(renders.values())) == 3
        for n in reversed(renders):
            assert comp.frame(n, apply_quality=False)[0].tobytes() == renders[n]
        assert comp.effect_graph.rastermoves_reports()["camera"]["lod_blend_mode"] == "hybrid"


def test_planned_hybrid_uses_same_history_at_60fps_and_120fps(engine):
    spec = config()
    spec["rastermoves_zoom"].update(lod_blend_frames=8, lod_blend_mode="hybrid")
    graph = {"nodes": [{"id": "frame", "type": "source"},
                       {"id": "camera", "type": "viewport_camera", "inputs": ["frame"], **spec}],
             "output": "camera"}
    source = Image.new("RGBA", (64, 64), "#357f84")
    with closing(EffectGraph(graph)) as effect:
        def at_60(n):
            return SimpleNamespace(frame=n, source_beat=n / 60)

        def at_120(n):
            return SimpleNamespace(frame=n, source_beat=n / 120)

        a = evaluate_effect_graph(effect, None, at_60(75), source, {}, context_at=at_60)
        b = evaluate_effect_graph(effect, None, at_120(150), source, {},
                                  context_at=at_120, encoded_frame_stride=2)
        assert a.tobytes() == b.tobytes()
