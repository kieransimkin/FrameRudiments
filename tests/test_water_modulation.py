"""Real native drivers and material admission without requiring a GPU."""
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest
from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording

from framerudiments.hydro_weather import WATER_CONTROL_RANGES, validate_water_controls
from framerudiments.io import sha256
from framerudiments.natural_materials import NaturalMaterialLayer
from framerudiments.water_modulation import WaterModulations


def context(frame):
    return SimpleNamespace(frame=frame, source_seconds=frame / 60,
                           output_seconds=frame / 60, beat=frame / 30)


def project(directory):
    return SimpleNamespace(base=directory, clock=SimpleNamespace(beat_at=lambda t: t * 2),
                           width=64, height=64, ref=lambda ref: ref)


def recording(directory):
    path = directory / "bands-and-peaks.json"
    clock = RecordingClock(120, "synthetic control fixture", "confirmed", 0, "supplied", 0)
    samples = tuple((2 * (i % 128) / 127 - 1, 1.0 if 64 <= i < 128 else -1.0) for i in range(256))
    write_recording(path, Recording("controls", ("band_000", "peak"), samples, clock))
    return dict(kind="recording", file=dict(path=str(path), sha256=sha256(path)))


def base():
    return {"amplitude": .65, "wind_speed": 12, "wind_direction": 20, "choppiness": .65,
            "camera_height": 3, "horizon": .42, "roughness": .24, "fog_density": .006,
            "transmission": .55, "reference_detail": .85, "refraction": .006,
            "drive": 1, "progress": 1, "opacity": 1}


def test_fft_dimension_peak_and_named_motion_are_independent_native_drivers(tmp_path):
    motion = recording(tmp_path)
    mods = WaterModulations(project(tmp_path), [
        dict(id="bass", motion=motion, axis="band_000", target="style.amplitude",
             curve="linear", range=[.1, 2]),
        dict(id="peak", motion=motion, axis="peak", target="style.drive",
             curve="linear", range=[0, 1]),
        dict(id="sway", motion=dict(kind="named", pattern="circle", rate=.25), axis="x",
             target="style.wind_direction", range=[-80, 80]),
    ], context)
    quiet, _ = mods.apply(context(0), base())
    loud, report = mods.apply(context(30), base())
    assert quiet["amplitude"] == .1 and quiet["drive"] == 0
    assert loud["amplitude"] == pytest.approx(.1 + 1.9 * 64 / 127)
    assert loud["drive"] == 1  # StemLab envelopes map silence to -1 and their reference to +1.
    assert loud["wind_direction"] != quiet["wind_direction"]
    assert report["bass"]["source_value"] == pytest.approx(2 * 64 / 127 - 1)
    assert report["peak"]["source_value"] == 1
    assert {row["axis"] for row in mods.evidence} == {"band_000", "peak", "x"}
    assert all(ref["sha256"] == motion["file"]["sha256"] for ref in mods.files)
    mods.apply(context(90), base())
    assert mods.apply(context(30), base()) == (loud, report)


def test_recording_uses_original_source_time_across_repeats(tmp_path):
    motion = recording(tmp_path)
    def repeat_context(n):
        return SimpleNamespace(frame=n, source_seconds=(n % 60) / 60,
                               output_seconds=n / 60, beat=n / 30)
    mods = WaterModulations(project(tmp_path), [dict(
        motion=motion, axis="band_000", target="style.amplitude", curve="linear", range=[0, 1])],
        repeat_context)
    assert mods.apply(repeat_context(30), base()) == mods.apply(repeat_context(90), base())
    original = WaterModulations(project(tmp_path), [dict(
        motion=motion, axis="band_000", target="style.amplitude", range=[0, 1])], context)
    with pytest.raises(ValueError, match="outside non-looping recording"):
        original.apply(context(120), base())


@pytest.mark.parametrize("target", ["style.grid", "style.seed", "style.patch_size", "style.method",
                                    "style.nonexistent", "visual.glow", "amplitude"])
def test_unsupported_targets_fail_before_loading_recordings(tmp_path, target):
    with pytest.raises(ValueError, match="water modulation target"):
        WaterModulations(project(tmp_path), [dict(target=target, motion={"file": "missing"})], context)


def test_hash_axis_limits_and_relative_combinations(tmp_path):
    motion = recording(tmp_path)
    row = dict(motion=motion, axis="band_000", target="style.amplitude", curve="linear", range=[0, 1])
    with pytest.raises(ValueError, match="source axis"):
        WaterModulations(project(tmp_path), [{**row, "axis": "band_999"}], context)
    with pytest.raises(ValueError, match="<=32"):
        WaterModulations(project(tmp_path), [row] * 33, context)
    relative = WaterModulations(project(tmp_path), [{**row, "combine": "add"}], context)
    result, _ = relative.apply(context(30), base())
    assert result["amplitude"] == pytest.approx(.65 + 64 / 127)
    excessive = WaterModulations(project(tmp_path), [{**row, "range": [0, 10]}], context)
    with pytest.raises(ValueError):
        excessive.apply(context(30), base())
    Path(motion["file"]["path"]).write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError):
        WaterModulations(project(tmp_path), [row], context)


@pytest.mark.parametrize("name", sorted(WATER_CONTROL_RANGES))
def test_each_continuous_control_has_finite_bounds(name):
    low, high = WATER_CONTROL_RANGES[name]
    assert validate_water_controls({name: low})[name] == low
    assert validate_water_controls({name: high})[name] == high
    for value in (low - 1, high + 1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            validate_water_controls({name: value})


def test_material_passes_effective_values_and_retains_driver_evidence(tmp_path, monkeypatch):
    calls = []

    class Material:
        kind = "water"
        inputs = []
        control_defaults = {k: v for k, v in base().items() if k in WATER_CONTROL_RANGES}

        def __init__(self, *args, **kwargs):
            self.evidence, self.frame_report = {}, {}

        def render(self, seconds, **kwargs):
            calls.append((seconds, kwargs))
            return Image.new("RGBA", (64, 64), "white")

    monkeypatch.setattr("framerudiments.hydro_weather.HydroWeatherRenderer", Material)
    layer = NaturalMaterialLayer(project(tmp_path), dict(
        id="ocean", type="material", kind="water", bounds=[0, 0, 64, 64],
        modulations=[dict(id="hit", motion=recording(tmp_path), axis="peak", target="style.drive",
                          curve="linear", range=[0, 1])]), context)
    layer.draw(Image.new("RGBA", (64, 64)), context(30))
    assert calls[0][0] == .5 and calls[0][1]["drive"] == 1
    assert calls[0][1]["controls"]["amplitude"] == .65
    assert layer.frame_report["modulations"]["hit"]["source_value"] == 1
    assert layer.evidence["modulations"][0]["motion"]["file"]["sha256"]


@pytest.mark.parametrize("kind", ["steam", "lava"])
def test_material_modulations_do_not_silently_enable_unimplemented_backends(tmp_path, kind):
    with pytest.raises(ValueError, match="Material kind must"):
        NaturalMaterialLayer(project(tmp_path), dict(
            id="other", type="material", kind=kind, bounds=[0, 0, 64, 64], modulations=[]), context)


def test_supported_ice_accepts_empty_bindings_and_renders_native_pixels(tmp_path):
    layer = NaturalMaterialLayer(project(tmp_path), dict(
        id="ice", type="material", kind="ice", bounds=[0, 0, 64, 64], modulations=[]), context)
    image = Image.new("RGBA", (64, 64))
    assert layer.draw(image, context(30)) is not None
    assert image.getchannel("A").getbbox() is not None
    assert layer.frame_report["kind"] == "ice"


@pytest.mark.parametrize("target", ["style.speed", "style.flame_height", "style.resolution"])
def test_ice_still_rejects_clock_allocation_and_unused_fields_before_recording_io(tmp_path, target):
    with pytest.raises(ValueError, match="modulation target"):
        NaturalMaterialLayer(project(tmp_path), dict(
            id="ice", type="material", kind="ice", bounds=[0, 0, 64, 64],
            modulations=[dict(target=target, motion={"file": "missing"})]), context)
