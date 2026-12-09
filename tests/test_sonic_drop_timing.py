"""Beat alignment, signal-sensitive sizes, and causal choices for new droplet layers."""

from contextlib import closing
from hashlib import sha256
import json

import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_drop_timing import DropTiming
from framerudiments.sonic_visualisers import DROPLET_MODES
from framerudiments.timeline import BeatClock
import test_sonic_visualisers as shared

fixture = shared.fixture


def events(config, *, peaks=(), start=0, end=3):
    clock = BeatClock(beats=[0, 0.44, 1.04, 1.82, 2.22, 2.92, 3.5])
    timing = DropTiming(config)
    return tuple(timing.events(clock, start, end, 0.2, peaks, lambda t: (0.4, 0.8, 0.2)))


def test_beat_impact_replays_grid_not_a_target_bpm_and_accents_control_size():
    configured = dict(
        mode="beat-impact",
        grid=dict(accents=[1, 0, 0.6], subdivision=2, swing=0.2),
        lanes=["Low", "Middle", "High"],
        spectrum_mix=0.5,
    )
    rows = events(configured)
    assert rows[0].launch == -0.2 and rows[0].impact == 0
    assert rows[0].strength == pytest.approx(0.7)
    assert [r.beat for r in rows[:5]] == pytest.approx([0, 1, 1.6, 2.6, 3])
    assert [r.impact for r in rows[:5]] == pytest.approx([0, 0.44, 0.8, 1.508, 1.82])
    assert rows[1].axis == 2 and rows[1].strength == pytest.approx(0.36)
    assert all(r.impact - r.launch == pytest.approx(0.2) for r in rows)
    assert all(r.peak is None for r in rows)


def test_beat_launch_starts_on_grid_while_peak_launch_keeps_real_time():
    rows = events(dict(mode="beat-launch"))
    assert rows[1].launch == pytest.approx(0.44)
    assert rows[1].impact == pytest.approx(0.64)
    peaks = ((0.49, 0, 0.8),)
    (row,) = events(dict(mode="peak-launch"), peaks=peaks)
    assert row.launch == row.peak == 0.49 and row.impact == pytest.approx(0.69)


def test_peak_to_beat_preserves_raw_peak_evidence_and_merges_per_lane():
    rows = events(
        dict(mode="peak-to-beat", snap="nearest", window_beats=0.22),
        peaks=((0.40, 0, 0.4), (0.41, 0, 0.9), (0.47, 1, 0.7), (0.73, 1, 0.8)),
    )
    assert [(r.axis, r.peak, r.strength) for r in rows] == [(0, 0.41, 0.9), (1, 0.47, 0.7)]
    assert [r.impact for r in rows] == pytest.approx([0.44, 0.44])
    assert all(r.beat == 1 for r in rows)


@pytest.mark.parametrize(("snap", "expected"), [("previous", 0.44), ("next", 1.04), ("nearest", 0.44)])
def test_snap_direction_and_earlier_tie(snap, expected):
    (row,) = events(dict(mode="peak-to-beat", snap=snap, window_beats=0.51), peaks=((0.74, 0, 0.9),))
    assert row.impact == pytest.approx(expected)


def source_grid_project(fixture, mode, options, repeats=1):
    def config(cfg):
        cfg.pop("peaks")
        cfg.update(fluid={"drop_seconds": 0.2}, drop_timing=options)

    initial = shared.build(fixture, mode, changes=config, repeats=repeats)
    path = fixture[3] / "drop-grid.json"
    grid = [0, 0.46, 1.035, 1.6, 2.3, 2.99, 3.55, 4.1]
    path.write_text(json.dumps(dict(beats=grid, source_sha256=initial.audio_ref["sha256"])))
    clock = dict(
        authority="authored",
        status="estimated",
        beat_grid=dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest()),
    )
    return Project(dict(initial.data, clock=clock), fixture[3])


@pytest.mark.parametrize("mode", DROPLET_MODES)
def test_compositor_lands_on_first_encoded_frame_at_or_after_exact_beat(fixture, mode):
    conf = dict(mode="beat-impact", lanes=["Left", "Right"], spectrum_mix=0.65)
    project = source_grid_project(fixture, mode, conf, repeats=2)
    with closing(Compositor(project, layer_cache=False)) as c:

        def state(frame):
            image, _ = c.frame(frame)
            return image.tobytes(), c.frame_reports()["sonic"]["fluid"]

        before = state(31)  # 1.0333s is before the 1.035s target.
        assert any(row["target_beat"] == 2 for row in before[1]["falling"])
        assert not any(row["target_beat"] == 2 for row in before[1]["landed"])
        after = state(32)
        landed = next(row for row in after[1]["landed"] if row["target_beat"] == 2)
        assert landed["impact_source_seconds"] == pytest.approx(1.035)
        assert landed["launch_source_seconds"] == pytest.approx(0.835)
        assert landed["trigger"] == "beat-impact"
        assert landed["peak_source_seconds"] is None
        assert before[0] != after[0]
        assert state(152) == after == state(32)


def test_reject_unrelated_controls_and_ambiguous_sources(fixture):
    with pytest.raises(ValueError, match="only to droplet modes"):
        Compositor(shared.build(fixture, "ink-eddies", changes=lambda c: c.update(drop_timing={})))
    with pytest.raises(ValueError, match="Use peak-to-beat"):
        Compositor(
            shared.build(
                fixture, "droplet-crowns", changes=lambda c: c.update(drop_timing={"mode": "beat-impact"})
            )
        )
    with pytest.raises(ValueError, match="Drop lane names"):
        DropTiming(dict(mode="beat-impact", lanes=["same", "same"]))
    with pytest.raises(ValueError, match="spectrum_mix"):

        def no_spectrum(c):
            c.pop("spectrum")
            c.update(drop_timing={"spectrum_mix": 0.7})

        Compositor(shared.build(fixture, "droplet-fountain", changes=no_spectrum))


def test_beat_locked_art_modes_are_visually_distinct(fixture):
    pixels = []
    for mode in DROPLET_MODES:
        project = source_grid_project(fixture, mode, dict(mode="beat-impact"))
        with closing(Compositor(project, layer_cache=False)) as c:
            pixels.append(c.frame(34)[0].tobytes())
    assert len(set(pixels)) == len(DROPLET_MODES)
