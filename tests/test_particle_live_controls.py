"""Paint-time modulation samples the native clock without accumulating state."""

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from framerudiments.motion import Motion
from framerudiments.particle_live_controls import LiveParticleControls, transform_position
from framerudiments.timeline import BeatClock
from test_music_motion import record


@dataclass
class Context:
    frame: int
    source_seconds: float
    beat: float


def setup(root, *, source_offset=0, beat_offset=0):
    clock = BeatClock(beats=[0, .5, 1.15, 1.65, 2.4])
    project = SimpleNamespace(base=root, clock=clock)
    calls = []

    def context(frame):
        calls.append(frame)
        source_seconds = frame/60 + source_offset
        return Context(frame, source_seconds, clock.beat_at(source_seconds)+beat_offset)

    return project, context, calls


def beat_driver(target, interval, **kwargs):
    return dict(target="style."+target, axis="pulse", range=interval,
                motion=dict(kind="beat-envelope", hold=.04, release=.18, curve="linear"), **kwargs)


def test_native_live_paths_stick_to_variable_grid_and_replay_after_seek(tmp_path):
    project, context, _ = setup(tmp_path)
    rows = [
        beat_driver("path_rotation", [-15, 45]),
        beat_driver("path_x", [0, .18]),
        beat_driver("path_y", [-.12, 0]),
        beat_driver("path_scale", [.9, 1.6]),
        beat_driver("sprite_frame_offset", [-2, 2.65]),
        beat_driver("trail_width", [.4, 2], combine="multiply"),
        beat_driver("trail_opacity", [.2, .85]),
    ]
    live = LiveParticleControls(project, rows, context)
    style = {"trail_width": .6, "rotation": 16, "size": 8}
    current = live.sample(69, style)  # canonical beat 2 occurs at 1.15s, not a fixed 120 BPM
    at_1 = live.sample(30, style)    # canonical beat 1 occurs exactly at .5s
    quiet = live.sample(60, style)
    assert at_1 == current
    assert current[1] == pytest.approx({"x": .18, "y": 0, "rotation": 45, "scale": 1.6})
    assert quiet[1] == pytest.approx({"x": 0, "y": -.12, "rotation": -15, "scale": .9})
    assert current[0]["sprite_frame_offset"] == current[2]["style.sprite_frame_offset"]["value"] == 3
    assert current[0]["trail_width"] == pytest.approx(1.2)
    assert quiet[0]["trail_width"] == pytest.approx(.24)
    assert current[0]["rotation"] == style["rotation"]
    assert current == live.sample(69, style)
    assert "path_scale" not in current[0]


def test_source_and_continuous_beat_options_distinguish_excerpt_repeats(tmp_path):
    project, context, _ = setup(tmp_path, source_offset=.5, beat_offset=.4)
    continuous = beat_driver("path_x", [0, .2])
    source = beat_driver("path_y", [0, .3])
    source["motion"]["repeat_clock"] = "source"
    _, pose, _ = LiveParticleControls(project, [continuous, source], context).sample(0, {})
    # At the repeat start the source remains on beat one. The stitched beat is
    # already at 1.4, beyond the end of the continuous gesture.
    assert pose["x"] == 0
    assert pose["y"] == pytest.approx(.3)


def test_lagged_live_modulation_uses_no_future_frames(tmp_path):
    project, context, calls = setup(tmp_path)
    row = beat_driver("opacity", [0, 1], lag_frames=2, smoothing_frames=3)
    live = LiveParticleControls(project, [row], context)
    paint, _, report = live.sample(1, {"opacity": .6})
    assert not report and paint["opacity"] == .6
    calls.clear()
    live.sample(32, {"opacity": .6})
    assert calls == [32, 30, 29, 28, 27]


def test_cache_keys_relative_drivers_by_relevant_birth_baseline(tmp_path):
    project, context, calls = setup(tmp_path)
    live = LiveParticleControls(project, [beat_driver("opacity", [0, .3], combine="add")], context)
    first = live.sample(30, {"opacity": .2, "size": 7})
    assert first[0]["opacity"] == pytest.approx(.5)
    called = len(calls)
    first[0]["opacity"] = 0
    first[1]["scale"] = 0
    first[2]["style.opacity"]["value"] = 0
    second = live.sample(30, {"opacity": .2, "size": 3})
    assert len(calls) == called
    assert second[0]["size"] == 3
    assert second[0]["opacity"] == second[2]["style.opacity"]["value"] == pytest.approx(.5)
    assert second[1]["scale"] == 1
    third = live.sample(30, {"opacity": .5})
    assert len(calls) > called
    assert third[0]["opacity"] == pytest.approx(.8)


def test_recorded_peak_and_named_rudiment_are_owned_by_native_motion(tmp_path):
    project, context, _ = setup(tmp_path)
    pinned = record(tmp_path)
    phase = dict(kind="named", pattern="circle", rate=.5)
    peak = dict(kind="analysis", file=pinned, axes=["peak"], response="pulse",
                threshold=.05, gain=2, rise_seconds=.04, hold_seconds=.06, release_seconds=.13)
    rows = [
        dict(target="style.brightness", motion=peak, axis="value", range=[.4, 2.4]),
        dict(target="style.path_rotation", motion=phase, axis="x", range=[-35, 35]),
    ]
    live = LiveParticleControls(project, rows, context)
    assert live.files[0]["sha256"] == pinned["sha256"]
    assert len(live.evidence) == 2
    assert live.sample(29, {})[0]["brightness"] == pytest.approx(.4)
    hit, pose, report = live.sample(30, {})
    value = Motion(phase, tmp_path, project.clock).values(.5, continuous_beat=1)[0]
    assert hit["brightness"] == pytest.approx(2.4)
    assert pose["rotation"] == pytest.approx(35*value)
    assert report["style.path_rotation"]["source_value"] == pytest.approx(value)
    assert live.sample(60, {})[0]["brightness"] == pytest.approx(.4)


def test_no_live_modulations_keep_authored_style_and_identity_path(tmp_path):
    project, context, calls = setup(tmp_path)
    live = LiveParticleControls(project, [], context)
    assert not live.enabled and live.files == live.evidence == []
    original = {"size": 19, "softness": .4, "trail_width": 1.8, "trail_opacity": .23}
    paint, pose, report = live.sample(120, original)
    assert paint == {**original, "sprite_frame_offset": 0}
    assert pose == {"x": 0, "y": 0, "rotation": 0, "scale": 1}
    assert report == {} and not calls
    assert transform_position((.37, .64), (.5, .5), pose, .5625) == (.37, .64)


def test_path_coordinates_rotate_in_viewport_pixel_aspect():
    pose = {"x": .03, "y": -.04, "rotation": 90, "scale": .5}
    assert transform_position((.7, .5), (.5, .5), pose, .5) == pytest.approx((.53, .66))


@pytest.mark.parametrize("name", ["rate", "speed", "lifetime", "collision", "burst_count"])
def test_live_cannot_change_physics_or_event_timing(tmp_path, name):
    project, context, _ = setup(tmp_path)
    with pytest.raises(ValueError, match="Unsupported live particle"):
        LiveParticleControls(project, [beat_driver(name, [.1, .9])], context)


def test_invalid_live_value_is_rejected_after_native_combination(tmp_path):
    project, context, _ = setup(tmp_path)
    live = LiveParticleControls(project, [beat_driver("path_scale", [0, 9])], context)
    with pytest.raises(ValueError, match="live particle path_scale"):
        live.sample(30, {})
