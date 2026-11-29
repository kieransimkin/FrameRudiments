import json
from pathlib import Path
import random

import numpy as np
import pytest

from framerudiments.weather_simulation import WeatherSimulation
from framerudiments import weather_shaders


REFERENCE = json.loads((Path(__file__).parent / "fixtures/weather-reference.json").read_text())


@pytest.mark.parametrize("case", REFERENCE["cases"], ids=["autonomous", "pointer-take"])
def test_original_javascript_wind_particle_and_static_buffer_parity(case):
    settings = dict(case["settings"])
    viewport = settings.pop("viewport")
    simulation = WeatherSimulation(viewport, **settings)
    assert np.array_equal(simulation.static, np.asarray(case["static"], dtype="f4"))
    for expected in case["samples"]:
        positions, attributes, wind, drive = simulation.sample(expected["time"])
        assert simulation.tick == expected["frame"]
        assert simulation.random_state == expected["random_state"]
        assert drive == expected["drive"]
        for key, value in expected["wind"].items():
            if value is None:
                assert wind[key] is None
            else:
                assert wind[key] == pytest.approx(value, abs=2e-10), (expected["frame"], key)
        assert np.array_equal(attributes, simulation.static)
        for particle in expected["particles"]:
            i = particle["index"]
            np.testing.assert_allclose(positions[i], particle["position"], rtol=0, atol=2e-6)
            np.testing.assert_allclose(
                [simulation.p["vx"][i], simulation.p["vy"][i]], particle["velocity"], rtol=0, atol=2e-10
            )


def test_random_access_checkpoint_replay_and_seed_isolation():
    original_random = random.getstate()
    sim = WeatherSimulation((320, 180), count=32, seed=91, drive_windows=[[1, 4, 0.7, 0.3]])
    first = sim.sample(45.75)
    sim.sample(0.25)
    again = sim.sample(45.75)
    assert np.array_equal(first[0], again[0])
    assert np.array_equal(first[1], again[1])
    assert first[2:] == again[2:]
    assert len(sim.checkpoints) <= 8 and 0 in sim.checkpoints
    assert random.getstate() == original_random
    other = WeatherSimulation((320, 180), count=32, seed=92).sample(45.75)
    assert not np.array_equal(first[0], other[0])


@pytest.mark.parametrize(
    "settings",
    [
        {"count": 0},
        {"count": 821},
        {"seed": -1},
        {"seed": True},
        {"drive_windows": [[2, 1, 0.5, 0.5]]},
        {"drive_windows": [[1, 3, 0, 0.5]]},
        {"drive_windows": [[1, 3, 0.5, 0.5], [2, 4, 0.5, 0.5]]},
        {"inputs": [[1, 2, 0]]},
        {"inputs": [[1, 0, 0], [1, 0.5, 0.5]]},
    ],
)
def test_invalid_state_is_rejected(settings):
    with pytest.raises(ValueError):
        WeatherSimulation((320, 180), **settings)


def test_shader_equations_survive_interface_translation():
    for name in ("FOG_VERTEX_WEBGL", "FOG_FRAGMENT_WEBGL", "SNOW_VERTEX_WEBGL", "SNOW_FRAGMENT_WEBGL"):
        source = getattr(weather_shaders, name)
        import hashlib

        assert hashlib.sha256(source.encode()).hexdigest() == weather_shaders.SOURCE_SHA256[name]
        translated = weather_shaders.desktop(source, vertex="VERTEX" in name)
        assert translated.startswith("#version 330\n")
        assert "attribute " not in translated and "varying " not in translated
        assert "precision mediump float;" not in translated
    assert "for(int i=0;i<5;i++)" in weather_shaders.FOG_FRAGMENT_WEBGL
    assert "midBand*.46" in weather_shaders.FOG_FRAGMENT_WEBGL
    assert "fineBand*.52" in weather_shaders.FOG_FRAGMENT_WEBGL
    assert "if(vShape<.38)" in weather_shaders.SNOW_FRAGMENT_WEBGL
    assert "else if(vShape<.76)" in weather_shaders.SNOW_FRAGMENT_WEBGL
