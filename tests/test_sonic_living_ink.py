"""Source-timed growth, visible causality, and deterministic simulation seeks."""

from contextlib import closing
import math

import numpy as np
import pytest

from framerudiments import Compositor
from framerudiments.sonic_living_ink import CHECKPOINTS, STEP_HZ, LivingInk, evolve
import test_sonic_visualisers as shared

fixture = shared.fixture


def engine(settings=None, events=None, *, source_end=104, bands_at=None):
    return LivingInk(
        settings or {},
        start=100,
        end=source_end,
        size=(160, 160),
        names=["Kick", "Snare"],
        events=events if events is not None else [(100.12, 0, 0.9)],
        seed=3,
        bands_at=bands_at,
    )


def test_equilibrium_without_plant_and_bounded_reaction():
    u = np.ones((24, 40), dtype=np.float32)
    v = np.zeros_like(u)
    a, b = evolve(u, v, 0.055, 0.062)
    np.testing.assert_array_equal(a, u)
    np.testing.assert_array_equal(b, v)
    model = engine({"seed_gain": 0})
    assert model.state(103.5)[2].max() == 0


def test_source_event_never_applied_early_and_growth_continues():
    model = engine(
        {"peak_lanes": ["Kick"]}, [(99.9, 0, 1.0), (100.06, 1, 1.0), (100.12, 0, 0.9), (104.0, 0, 1.0)]
    )
    tick = math.ceil(0.12 * STEP_HZ)
    assert len(model.seeds) == 1 and model.seeds[0].tick == tick
    assert model.state(100 + (tick - 0.01) / STEP_HZ)[2].max() == 0
    planted = model.state(100 + tick / STEP_HZ)[2]
    assert planted.max() > 0.2
    grown = model.state(103)[2]
    assert grown.sum() > 2 * planted.sum()
    assert np.isfinite(grown).all() and 0 <= grown.min() < grown.max() <= 1
    assert len(model.checkpoints) <= CHECKPOINTS + 1


def test_presets_keep_common_seed_positions_and_different_growth():
    coral, marble = (engine({"preset": name}) for name in ("coral", "marble"))
    assert coral.seeds == marble.seeds
    first, second = (model.state(103)[2] for model in (coral, marble))
    assert np.mean((first > 0.1) != (second > 0.1)) > 0.04


def test_exact_state_after_reverse_seek_and_checkpoint_reuse():
    model = engine()
    after = model.state(103.8)[2]
    before = model.state(100.2)[2]
    np.testing.assert_array_equal(model.state(103.8)[2], after)
    np.testing.assert_array_equal(engine().state(103.8)[2], after)
    np.testing.assert_array_equal(model.state(100.2)[2], before)
    assert not np.array_equal(before, after)


def test_spectrum_applies_each_tick_at_consistent_source_time():
    observed = []

    def bands(now):
        observed.append(now)
        return (0.8 if now >= 100.2 else 0.1, 0, 0)

    model = engine({"band_drive": {"feed": [0.01, 0, 0]}}, bands_at=bands)
    assert model.rates(0)[0] == pytest.approx(model.feed + 0.001)
    observed.clear()
    driven = model.state(100.8)[2]
    assert observed[0] == pytest.approx(100 + 1 / STEP_HZ)
    assert np.all(np.diff(observed) > 0)
    assert not np.array_equal(driven, engine().state(100.8)[2])


@pytest.mark.parametrize(
    ("conf", "error"),
    [
        ({"preset": "air"}, "preset"),
        ({"resolution": 257}, "resolution"),
        ({"radius": 0}, "radius"),
        ({"peak_lanes": ["Missing"]}, "peak_lanes"),
        ({"peak_lanes": ["Kick", "Kick"]}, "peak_lanes"),
        ({"band_drive": {"kill": [0.1, 0, 0]}}, "weight"),
        ({"band_drive": {"kill": [0.01, 0, 0]}}, "pinned spectrum"),
    ],
)
def test_invalid_settings(conf, error):
    with pytest.raises(ValueError, match=error):
        engine(conf)


def test_length_and_same_tick_budgets():
    with pytest.raises(ValueError, match="ten-minute"):
        engine(source_end=701)
    model = engine(events=[(100 + i / 10000, 0, 0.9) for i in range(1, 18)])
    assert len(model.seeds) == 8


def test_native_compositor_grows_after_peak_and_resets_at_repeat(fixture):
    def settings(cfg):
        cfg["living_ink"] = dict(preset="marble", peak_lanes=["Kick"], resolution=90)

    p = shared.build(fixture, "living-ink", changes=settings, repeats=2)
    with closing(Compositor(p)) as comp:
        black = comp.frame(14)[0].tobytes()
        assert comp.frame_reports()["sonic"]["living_ink"]["seeds_planted"] == 0
        started = comp.frame(15)[0].tobytes()
        assert started != black
        row = comp.frame_reports()["sonic"]["living_ink"]
        assert row["seeded_this_tick"][0]["source_seconds"] == 0.5
        grown = comp.frame(56)[0].tobytes()
        assert grown != started
        assert comp.frame(120 + 56)[0].tobytes() == grown
        assert comp.frame(120 + 14)[0].tobytes() == black
        assert comp.frame(56)[0].tobytes() == grown
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert cold.frame(56)[0].tobytes() == grown
