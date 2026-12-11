"""Actual native drivers, per-method admission and detached fire parameters."""
from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments.fire_renderer import FireRenderer
from framerudiments.material_controls import (
    LAYER_CONTROL_RANGES, material_control_ranges, validate_material_controls,
)
from framerudiments.material_modulation import MaterialModulations
from framerudiments.natural_materials import NaturalMaterialLayer
from test_water_modulation import context, project, recording


@pytest.mark.parametrize("kind,method,target", [
    ("rain", None, "wind"), ("fog", None, "density"), ("snow", None, "particle_size"),
    ("fire", "footage", "flame_height"), ("fire", "stylized", "turbulence"),
    ("fire", "volume", "glow"), ("fire", "fluid_2d", "flame_height"),
])
def test_fft_peak_and_motion_drive_each_material_on_original_clock(tmp_path, kind, method, target):
    motion = recording(tmp_path)
    ranges = material_control_ranges(kind, method)
    base = {key: (low + high) / 2 for key, (low, high) in ranges.items()}
    base.update(drive=1, opacity=1, progress=1)
    mods = MaterialModulations(project(tmp_path), [
        dict(id="fft", motion=motion, axis="band_000", target="style." + target,
             range=list(ranges[target]), curve="linear", smoothing_frames=2),
        dict(id="peak", motion=motion, axis="peak", target="style.drive", range=[0, 1]),
        dict(id="motion", motion=dict(kind="named", pattern="circle", rate=.25), axis="x",
             target="style.opacity", range=[.25, 1]),
    ], context, kind=kind, method=method)
    first, _ = mods.apply(context(0), base)
    current = mods.apply(context(30), base)
    assert first[target] != current[0][target] and first["drive"] == 0 and current[0]["drive"] == 1
    assert set(current[1]) == {"fft", "peak", "motion"}
    mods.apply(context(90), base)
    assert mods.apply(context(30), base) == current
    def repeat_context(n):
        return SimpleNamespace(frame=n, source_seconds=(n % 60) / 60,
                               output_seconds=n / 60, beat=n / 30)
    repeated = MaterialModulations(project(tmp_path), [dict(
        motion=motion, axis="band_000", target="style." + target, range=list(ranges[target]))],
        repeat_context, kind=kind, method=method)
    assert repeated.apply(repeat_context(30), base) == repeated.apply(repeat_context(90), base)


@pytest.mark.parametrize("kind,method,target,palette", [
    ("rain", None, "count", False), ("snow", None, "count", False),
    ("fog", None, "particle_size", False), ("snow", None, "time_offset_seconds", False),
    ("fire", "volume", "speed", False), ("fire", "fluid_2d", "turbulence", False),
    ("fire", "volume", "warmth", False), ("fire", "footage", "palette_vertical", False),
    ("fire", "alcohol", "palette_vertical", True), ("fire", "footage", "resolution", False),
])
def test_unsupported_controls_fail_before_opening_recordings(tmp_path, kind, method, target, palette):
    with pytest.raises(ValueError, match="modulation target"):
        MaterialModulations(project(tmp_path), [dict(target="style." + target,
                                                    motion={"file": "missing"})],
                            context, kind=kind, method=method, palette=palette)


@pytest.mark.parametrize("kind,method", [("rain", None), ("fog", None), ("snow", None),
                                        ("fire", "footage"), ("fire", "stylized")])
def test_all_continuous_bounds_and_nonfinite_values(kind, method):
    ranges = {**material_control_ranges(kind, method), **LAYER_CONTROL_RANGES}
    for name, (low, high) in ranges.items():
        for value in (low, high):
            assert validate_material_controls({name: value}, ranges, kind) == {name: value}
        for value in (low - 1, high + 1, True, float("nan"), float("inf")):
            with pytest.raises(ValueError):
                validate_material_controls({name: value}, ranges, kind)


@pytest.mark.parametrize("method", ["footage", "mantaflow", "sprites", "stylized", "fluid_2d"])
def test_fire_each_method_controls_change_pixels_without_mutating_base(method):
    material = FireRenderer((96, 96), method, resolution=.5)
    try:
        baseline = material.render(.25)
        assert baseline.tobytes() == material._render(.25).tobytes()
        examples = dict(flame_height=.25, glow=1.9, warmth=1, scale=3, turbulence=.2)
        for name in material.control_defaults:
            assert material.render(.25, controls={name: examples[name]}).tobytes() != baseline.tobytes(), name
        material.render(.5, controls={"flame_height": 1.4})
        assert material.render(.25).tobytes() == baseline.tobytes()
        assert material.flame_height == .65 and material.glow == .65
        assert material.render(.25, amount=0).getbbox() is None
    finally:
        material.close()
    with pytest.raises(RuntimeError, match="closed"):
        material.render(.25)


@pytest.mark.parametrize("kind", ["fog", "snow", "fire"])
def test_layer_peak_drive_and_progress_multiply_before_renderer(tmp_path, monkeypatch, kind):
    calls = []
    ranges = material_control_ranges(kind)

    class Material:
        method = "footage"
        inputs = []
        control_defaults = {key: (low + high) / 2 for key, (low, high) in ranges.items()}

        def __init__(self, *args, **kwargs):
            self.kind, self.evidence, self.frame_report = kind, {}, {}

        def render(self, seconds, **kwargs):
            calls.append((seconds, kwargs))
            return Image.new("RGBA", (64, 64), "white")

    target = "fire_renderer.FireRenderer" if kind == "fire" else "weather_renderer.WeatherRenderer"
    monkeypatch.setattr("framerudiments." + target, Material)
    p = project(tmp_path)
    p.inputs = []
    motion = recording(tmp_path)
    layer = NaturalMaterialLayer(p, dict(id=kind, type="material", kind=kind,
        bounds=[0, 0, 64, 64], opacity=.7, modulations=[
            dict(motion=motion, axis="peak", target="style.drive", range=[0, .5]),
            dict(motion=motion, axis="peak", target="style.progress", range=[.2, .4]),
        ]), context)
    layer.draw(Image.new("RGBA", (64, 64)), context(30))
    assert calls[0][0] == .5 and calls[0][1]["amount"] == pytest.approx(.2)
    assert "drive" not in calls[0][1] and calls[0][1]["controls"] == Material.control_defaults
    assert layer.frame_report["intensity_drive"] == .5


@pytest.mark.parametrize("method", ["footage", "sprites", "fluid_2d", "stylized"])
def test_palette_vertical_modulation_requires_and_changes_real_palette(method):
    material = FireRenderer((96, 96), method, palette=["#0022ff", "#ee6200", "#fff2ab"], resolution=.5)
    try:
        first = material.render(.25)
        assert material.render(.25, controls={"palette_vertical": 1}).tobytes() != first.tobytes()
        assert material.render(.25).tobytes() == first.tobytes()
    finally:
        material.close()
