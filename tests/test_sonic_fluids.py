"""Fluid art obeys the pinned signal clock, including exact analytical splash contact."""

from contextlib import closing

import numpy as np
import pytest

from framerudiments import Compositor
from framerudiments.sonic_fluid_impacts import ripple_field
from framerudiments.sonic_visualisers import FLUID_MODES
from test_sonic_visualisers import build
import test_sonic_visualisers as shared

fixture = shared.fixture


def test_signed_pool_interferes_before_shading_and_respects_silence():
    size = (168, 94)
    spectrum = (0.5, 0.4, 0.7)
    controls = dict(speed=1.8, damping=1.0, spread=1.2)
    a = (0, 0.52, 0.9)
    b = (1, 0.55, 0.8)

    def amplitude(*hits):
        return ripple_field(*size, spectrum, hits, 1.2, controls)[0]

    one, two = amplitude(a), amplitude(b)
    mixed = amplitude(a, b)
    assert np.count_nonzero(amplitude()) == 0
    assert np.any(one > 0) and np.any(one < 0)
    np.testing.assert_allclose(mixed, one + two, atol=1e-7)
    cancels = (one * two < 0) & (np.abs(one) > 0.003) & (np.abs(two) > 0.003)
    assert np.count_nonzero(cancels) > 10
    assert np.all(np.abs(mixed[cancels]) < np.abs(one[cancels]) + np.abs(two[cancels]))


def test_drop_launch_and_exact_contact_before_after_seek(fixture):
    def config(cfg):
        cfg["fluid"] = dict(drop_seconds=0.2)

    with closing(
        Compositor(build(fixture, "droplet-crowns", changes=config, repeats=2), layer_cache=False)
    ) as c:

        def state(frame):
            image, _ = c.frame(frame)
            return image.tobytes(), c.frame_reports()["sonic"]["fluid"]

        assert state(14)[1] == dict(landed=[], falling=[])
        launch = state(15)
        assert launch[1]["falling"][0]["source_seconds"] == 0.5
        assert launch[1]["falling"][0]["impact_source_seconds"] == 0.7
        assert state(20)[1]["landed"] == []
        contact = state(21)
        assert contact[1]["landed"][0]["impact_source_seconds"] == 0.7
        assert contact[1]["landed"][0]["source_seconds"] == 0.5
        assert len(contact[1]["falling"]) == 2
        assert contact[0] != state(22)[0]
        assert state(141) == contact == state(21)


@pytest.mark.parametrize("mode", FLUID_MODES)
def test_controls_drive_fluid_pixels_at_same_source_second_and_replay(fixture, mode):
    def different(cfg):
        cfg["fluid"] = dict(speed=2.15, damping=2.2, spread=0.6, drop_seconds=0.26)

    a = build(fixture, mode, repeats=2)
    b = build(fixture, mode, changes=different)
    with (
        closing(Compositor(a, layer_cache=False)) as original,
        closing(Compositor(b, layer_cache=False)) as other,
    ):
        start = original.frame(24)[0].tobytes()
        assert original.frame_reports()["sonic"]["source_seconds"] == other.context(24).source_seconds
        assert start != other.frame(24)[0].tobytes()
        original.frame(40)
        assert start == original.frame(144)[0].tobytes()
        assert start == original.frame(24)[0].tobytes()


def test_fluid_modes_require_their_own_inputs(fixture):
    with pytest.raises(ValueError, match="requires a spectrum"):
        Compositor(build(fixture, "laminar-currents", changes=lambda cfg: cfg.pop("spectrum")))
    with pytest.raises(ValueError, match="requires at least one peak"):
        Compositor(build(fixture, "ripple-pool", changes=lambda cfg: cfg.pop("peaks")))
    with pytest.raises(ValueError, match="apply only to fluid modes"):
        Compositor(build(fixture, "stem-relay", changes=lambda cfg: cfg.update(fluid={})))
    with pytest.raises(ValueError, match="shorter than the hit lifetime"):
        Compositor(
            build(fixture, "droplet-crowns", changes=lambda cfg: cfg.update(fluid={"drop_seconds": 0.6}))
        )
    with pytest.raises(ValueError, match="Sonic fluid spread"):
        Compositor(build(fixture, "ink-eddies", changes=lambda cfg: cfg.update(fluid={"spread": 8})))


def test_laminar_can_run_on_spectrum_alone(fixture):
    project = build(fixture, "laminar-currents", changes=lambda cfg: cfg.pop("peaks"))
    with closing(Compositor(project, layer_cache=False)) as c:
        image, _ = c.frame(22)
        report = c.frame_reports()["sonic"]
        assert report["bands"][0] > 0.5
        assert report["fluid"]["pulses"] == 0
        assert image.getpixel((0, 0)) == (0, 0, 0)
        assert any(image.crop((12, 8, 228, 142)).tobytes())
