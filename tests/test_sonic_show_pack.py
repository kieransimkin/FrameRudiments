"""Run each show effect through the normal compositor and pinned analyzer inputs."""
from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_show_pack import MODES
import test_sonic_visualisers as shared

fixture, build = shared.fixture, shared.build


@pytest.mark.parametrize("mode", MODES)
def test_show_effect_uses_native_layers_and_replays_deterministically(fixture, mode):
    def config(cfg):
        cfg["show_effect"] = {"beat_clock": "source", "peak_lanes": ["Snare"],
                              "modulations": [{
                                  "target": "style.phase", "range": [.1, .9], "axis": "x",
                                  "motion": {"kind": "named", "pattern": "circle", "repeat_clock": "source"},
                              }]}
    on = build(fixture, mode, changes=config, repeats=2)

    def off_settings(cfg):
        config(cfg)
        cfg["show_effect"]["reactive"] = False

    off = build(fixture, mode, changes=off_settings, repeats=2)
    with (closing(Compositor(on, layer_cache=False)) as wet,
          closing(Compositor(off, layer_cache=False)) as dry):
        initial = wet.frame(21)[0].tobytes()
        row = wet.frame_reports()["sonic"]["show_effect"]
        assert row["peak_count"] == 1
        assert row["modulation"]["style.phase"]["target"] == "style.phase"
        assert row["bands"][0] == pytest.approx(.8)
        assert initial != dry.frame(21)[0].tobytes()
        assert dry.frame_reports()["sonic"]["show_effect"]["bands"] == (0., 0., 0.)
        assert wet.frame(141)[0].tobytes() == initial
        wet.frame(15)
        assert wet.frame(21)[0].tobytes() == initial


@pytest.mark.parametrize("patch,error", [
    ({"band_gains": [1]}, "low, mid and high"),
    ({"peak_lanes": ["Ghost"]}, "unique configured"),
    ({"beat_clock": "wall"}, "beat_clock"),
    ({"reactive": 1}, "boolean"),
])
def test_show_effect_rejects_bad_source_controls(fixture, patch, error):
    with pytest.raises(ValueError, match=error):
        Compositor(build(fixture, "moire-gate", changes=lambda cfg: cfg.update(show_effect=patch)))
