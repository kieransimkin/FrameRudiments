"""Common complex-plane flights and reusable RGBA viewport camera."""
from contextlib import closing
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from framerudiments import Compositor, Project
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_fields import render_procedural_field
from framerudiments.fractal_camera import CameraTimeline, camera_coordinates, render_viewport_camera
from framerudiments.fractals import _plane
from framerudiments.timeline import BeatClock
from test_effect_graph_fields_project import project
from test_music_motion import record

__all__ = ["project"]


def flight(**changes):
    return dict(field_camera_timeline=dict(easing="linear", keyframes=[
        dict(at=0, pan=[0, 0], zoom=1), dict(at=2, pan=[1, -.5], zoom=16)], **changes))


def test_geometric_zoom_and_zoom_weighted_pan():
    c = CameraTimeline(flight())
    mid = c.values(SimpleNamespace(beat=1))
    assert mid == pytest.approx({"field_camera_zoom": 4, "field_camera_pan.x": .8, "field_camera_pan.y": -.4})
    assert c.values(SimpleNamespace(beat=2))["field_camera_zoom"] == 16
    linear = CameraTimeline(flight(pan_path="linear"))
    assert linear.values(SimpleNamespace(beat=1))["field_camera_pan.x"] == .5


@pytest.mark.parametrize("mode,end,later", [("hold", 16, 16), ("loop", 1, 4), ("ping_pong", 16, 4)])
def test_phase_wrap_and_reversal_are_exact(mode, end, later):
    timeline = CameraTimeline(flight(mode=mode))
    assert timeline.values(SimpleNamespace(beat=2))["field_camera_zoom"] == end
    assert timeline.values(SimpleNamespace(beat=3))["field_camera_zoom"] == pytest.approx(later)
    assert timeline.values(SimpleNamespace(beat=-1))["field_camera_zoom"] == 1


def test_camera_clock_uses_measured_variable_tempo_and_supports_all_time_bases():
    beats = BeatClock(beats=[.1, .35, .9, 1.2])
    c = CameraTimeline(flight())
    assert c.values(SimpleNamespace(beat=beats.beat_at(.35)))["field_camera_zoom"] == 4
    assert c.values(SimpleNamespace(beat=beats.beat_at(.5)))["field_camera_zoom"] != 4
    context = SimpleNamespace(source_seconds=1, output_seconds=2, source_beat=.5, beat=9)
    for clock, expected in [("source_seconds", 4), ("output_seconds", 16), ("source_beat", 2)]:
        c = CameraTimeline(flight(clock=clock))
        assert c.values(context)["field_camera_zoom"] == pytest.approx(expected)


def test_sparse_camera_channels_do_not_overwrite_the_other_controls():
    c = CameraTimeline(dict(field_camera_zoom=2, field_camera_timeline={
        "easing": "linear", "keyframes": [{"at": 0, "pan": [0, 0], "easing": "step"},
                                         {"at": 1, "pan": [1, 1]}, {"at": 2}]}))
    assert c.values(SimpleNamespace(beat=.9)) == {"field_camera_pan.x": 0, "field_camera_pan.y": 0}
    assert c.values(SimpleNamespace(beat=1)) == {"field_camera_pan.x": 1, "field_camera_pan.y": 1}


def test_formula_pan_is_independent_of_old_fractal_rotation_zoom_and_seed():
    x, y = np.meshgrid([-.7, 0., .9], [-.4, .6])
    params = dict(field_fractal_rotation=.43, field_fractal_zoom=1.7,
                  field_camera_pan=[.37, -.29], field_camera_zoom=5)
    u, v = camera_coordinates(x, y, params, "field_fractal")
    old = _plane(x/5, y/5, zoom=1.7, rotation=.43, center=(0, 0))
    new = _plane(u, v, zoom=1.7, rotation=.43, center=(0, 0))
    np.testing.assert_allclose(new, old + .37 - .29j, atol=1e-15)
    assert camera_coordinates(.2, -.1, dict(field_camera_anchor=[.2, -.1], field_camera_zoom=50)) == (.2, -.1)


def test_drift_offsets_the_same_number_of_screen_pixels_at_large_and_small_zooms():
    # A marker at the camera target is observed at output u=-drift for any zoom.
    for z in (2, 200, 2**20):
        u, v = camera_coordinates(-.025, .04, dict(field_camera_zoom=z, field_camera_drift=[.025, -.04]))
        assert (u, v) == (0, 0)


@pytest.mark.parametrize("family", ["julia", "mandelbrot", "halley", "magnet_ii_julia", "menger_sponge"])
def test_common_camera_rerenders_families_before_rasterization(family):
    image = Image.new("RGBA", (78, 58))
    cfg = dict(field_type=family, field_output="color", field_scale=[37, 37], field_julia_iterations=40,
               field_fractal_iterations=40, field_volume_size=25)
    before = render_procedural_field(image, cfg)
    camera = dict(cfg, field_camera_pan=[.12, -.075], field_camera_zoom=2.4)
    after = render_procedural_field(image, camera, tile_rows=1)
    assert before.tobytes() != after.tobytes()
    assert after.tobytes() == render_procedural_field(image, camera, tile_rows=23).tobytes()


def test_rgba_camera_is_premultiplied_and_transforms_original_alpha_the_same_way():
    img = Image.new("RGBA", (8, 8), (0, 0, 255, 0))
    img.paste((255, 0, 0, 255), (3, 3, 5, 5))
    alpha = img.getchannel("A")
    unchanged, unchanged_alpha = render_viewport_camera(img, {}, original_alpha=alpha)
    assert unchanged.tobytes() == img.tobytes() and unchanged_alpha.tobytes() == alpha.tobytes()
    moved, lineage = render_viewport_camera(img, {"field_camera_pan": [.5/8, 0]}, original_alpha=alpha)
    assert moved.getpixel((2, 3)) == (255, 0, 0, 128)
    assert lineage.getpixel((2, 3)) == 128
    assert moved.getpixel((0, 0)) == (0, 0, 0, 0)


def test_viewport_border_choices_and_graph_preflight():
    s = {"id": "frame", "type": "source"}
    c = {"id": "cam", "type": "viewport_camera", "inputs": ["frame"], "field_camera_pan": [.5, 0]}
    g = EffectGraph({"nodes": [s, c], "output": "cam"})
    source = Image.new("RGBA", (16, 16), (190, 70, 120, 255))
    normal = g.render({"frame": source})
    clamp = g.render({"frame": source}, parameter_values={("cam", "field_camera_border"): "clamp"})
    assert normal.getpixel((15, 8))[3] == 0 and clamp.tobytes() == source.tobytes()
    descriptors = g.control_descriptors("cam")
    assert descriptors["field_camera_pan.x"]["units"] == "canvas_fraction"
    plan = g.backend_plan({"frame": source.size})
    assert plan["nodes"]["cam"]["alpha_owner"] == "cam"
    assert plan["nodes"]["cam"]["selected_backend"] == "cpu"


def test_real_raster_and_native_layer_follow_camera_peak_and_motion_bindings(project):
    ref = record(project.base)
    data = dict(project.data)
    data["effect_graph"] = {"nodes": [
        dict(id="layer:native", type="source"),
        dict(id="raster", type="raster_effect", inputs=["layer:native"], raster_type="pixelate"),
        dict(id="cam", type="viewport_camera", inputs=["raster"], **flight()),
    ], "output": "cam"}
    data["effect_graph_controls"] = [
        dict(node="cam", property="field_camera_zoom", axis="level", range=[1, 1.2], combine="multiply",
             motion=dict(kind="analysis", file=ref, axes=["peak"], interpolate=False)),
        dict(node="cam", property="field_camera_drift.y", axis="x", range=[-.035, .035],
             motion=dict(kind="named", pattern="sway")),
    ]
    with closing(Compositor(Project(data, project.base))) as comp:
        contexts = [comp.context(f) for f in (0, 15, 30, 33)]
        values = [comp.effect_graph_controls.values(c, comp.effect_graph) for c in contexts]
        camera = CameraTimeline(flight())
        assert values[0][("cam", "field_camera_zoom")] == 1
        assert values[2][("cam", "field_camera_zoom")] == pytest.approx(
            camera.values(contexts[2])["field_camera_zoom"] * 1.2)
        assert len({row[("cam", "field_camera_drift.y")] for row in values}) > 1
        frames = {c.frame: comp.frame(c.frame, apply_quality=False)[0].tobytes() for c in contexts}
        assert len(set(frames.values())) > 1
    with closing(Compositor(Project(data, project.base))) as cold:
        for f in reversed(frames):
            assert cold.frame(f, apply_quality=False)[0].tobytes() == frames[f]


@pytest.mark.parametrize("bad", [
    {"field_camera_timeline": {"mode": "ping", "keyframes": [{"at": 0, "zoom": 1}, {"at": 1, "zoom": 2}]}},
    {"field_camera_timeline": {"keyframes": [{"at": 1, "pan": [0, 0]}, {"at": 1, "pan": [1, 1]}]}},
    {"field_camera_timeline": {"keyframes": [{"at": 0, "zoom": 0}, {"at": 1, "zoom": 2}]}},
    {"field_camera_timeline": {"keyframes": [{"at": 0}, {"at": 1}]}},
])
def test_invalid_camera_authoring_fails_before_render(bad):
    with pytest.raises(ValueError):
        CameraTimeline(bad)


def test_output_clock_wrapper_needs_no_beat_when_no_beat_tracks_are_authored():
    timeline = flight(clock="output_seconds")
    graph = EffectGraph({"nodes": [
        {"id": "frame", "type": "source"},
        {"id": "cam", "type": "viewport_camera", "inputs": ["frame"], **timeline},
    ], "output": "cam"})
    context = SimpleNamespace(output_seconds=1)
    assert graph._resolved_configs(context=context)["cam"]["field_camera_zoom"] == pytest.approx(4)
