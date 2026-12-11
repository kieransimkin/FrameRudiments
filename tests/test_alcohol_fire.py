"""Source-addressed blue flames, authored fuel surface and palette regression."""
import numpy as np
import pytest
from PIL import Image

from framerudiments import FireRenderer, NaturalMaterial
from framerudiments.effect_controls_catalogue import effect_controls_catalogue
from framerudiments.natural_materials import NaturalMaterialLayer
from test_water_modulation import context, project


@pytest.mark.parametrize("resolution", [.35, 1])
def test_flame_is_blue_sparse_and_strictly_above_curved_surface(resolution):
    curve = [[0, .95], [.3, .64], [.5, .58], [.7, .64], [1, .95]]
    renderer = FireRenderer((240, 160), "alcohol", resolution=resolution,
                            surface_curve=curve, glow=1)
    try:
        rgba = np.asarray(renderer.render(2.25))
        alpha = rgba[..., 3]
        surface = np.interp(np.linspace(0, 1, 240), *zip(*curve))
        below = np.linspace(0, 1, 160)[:, None] > surface[None, :]
        assert not alpha[below].any()
        visible = alpha > 10
        assert visible.any() and visible.mean() < .15
        assert (rgba[..., 2][visible] > rgba[..., 0][visible]).all()
        assert alpha.max() < 160  # No opaque white/body band.
        assert renderer.evidence["surface_curve"] == curve
        assert any(row["path"].endswith("alcohol_fire.py") for row in renderer.inputs)
    finally:
        renderer.close()


def test_native_60fps_motion_seek_speed_and_zero_amount():
    renderer = FireRenderer((160, 100), "alcohol")
    fast = FireRenderer((160, 100), "alcohol", speed=2)
    try:
        frames = [renderer.render(4 + n / 60).tobytes() for n in range(12)]
        assert len(set(frames)) == 12
        renderer.render(200)
        assert renderer.render(4).tobytes() == frames[0]
        assert fast.render(2).tobytes() == frames[0]
        assert renderer.render(5, amount=0).getbbox() is None
        assert renderer.render(5, controls={"flame_height": .2}).tobytes() != renderer.render(5).tobytes()
        assert renderer.render(5, controls={"turbulence": 0}).tobytes() != renderer.render(5).tobytes()
    finally:
        renderer.close()
        fast.close()


def test_roots_are_broad_and_taper_quickly_to_wisps():
    renderer = FireRenderer((400, 400), "alcohol", resolution=1,
                            turbulence=0, flame_height=1.2)
    try:
        alpha = np.asarray(renderer.render(.5))[..., 3]
        root_width = (alpha[365] > 15).sum()
        wisp_width = (alpha[340] > 15).sum()
        assert root_width > 200
        assert 0 < wisp_width < root_width / 3
    finally:
        renderer.close()


def test_visible_flicker_is_faster_than_a_slow_breathing_loop():
    renderer = FireRenderer((160, 100), "alcohol", resolution=1)
    try:
        signal = np.asarray([np.asarray(renderer.render(n / 60))[87:92, 8:34, 3].mean()
                             for n in range(120)])
        spectrum = np.abs(np.fft.rfft(signal - signal.mean()))
        frequencies = np.fft.rfftfreq(len(signal), 1 / 60)
        peak = frequencies[1 + np.argmax(spectrum[1:])]
        assert peak >= 3
        assert signal.max() - signal.min() > signal.mean() * .3
    finally:
        renderer.close()


def test_stylized_default_is_unchanged_and_explicit_palette_changes_rgb_only():
    settings = dict(seed=4, glow=.2, opacity=.7, resolution=.7)
    original = NaturalMaterial((96, 72), "fire", **settings)
    plain = FireRenderer((96, 72), "stylized", **settings)
    blue = FireRenderer((96, 72), "stylized", palette=["#051256", "#234bc1", "#a7bfff"],
                        **settings)
    try:
        for seconds in (0, 1 / 60, 2.3):
            a, b = plain.render(seconds), blue.render(seconds)
            assert a.tobytes() == original.render(seconds).tobytes()
            assert a.getchannel("A").tobytes() == b.getchannel("A").tobytes()
            assert a.convert("RGB").tobytes() != b.convert("RGB").tobytes()
    finally:
        plain.close()
        blue.close()


def test_fluid_explicit_palette_changes_rgb_without_changing_alpha():
    plain = FireRenderer((64, 64), "fluid_2d", glow=0, backend_settings={"resolution": 48})
    blue = FireRenderer((64, 64), "fluid_2d", glow=0, backend_settings={"resolution": 48},
                        palette=["#051256", "#234bc1", "#a7bfff"])
    try:
        a, b = plain.render(.2), blue.render(.2)
        assert a.getchannel("A").tobytes() == b.getchannel("A").tobytes()
        assert a.convert("RGB").tobytes() != b.convert("RGB").tobytes()
    finally:
        plain.close()
        blue.close()


@pytest.mark.parametrize("curve", [[], [[0, .8]], [[.1, .8], [1, .8]],
    [[0, .8], [.5, .7], [.5, .9], [1, .8]], [[0, True], [1, .8]],
    [[0, float("nan")], [1, .8]], [[0, -.1], [1, .8]], [[0, .8], [1, 1.1]],
    [[0, .8], [1, .8, .9]], [[n / 33, .8] for n in range(34)]])
def test_invalid_surface_fails_without_fallback(curve):
    with pytest.raises(ValueError, match="surface_curve"):
        FireRenderer((64, 64), "alcohol", surface_curve=curve)


@pytest.mark.parametrize("kwargs", [dict(method="stylized", surface_curve=[[0, .8], [1, .8]]),
    dict(method="alcohol", palette_vertical=.5), dict(method="alcohol", asset={}),
    dict(method="alcohol", backend_settings={"steps": 3})])
def test_unsupported_structural_options_fail(kwargs):
    with pytest.raises(ValueError):
        FireRenderer((64, 64), **kwargs)


def test_native_layer_uses_source_time_and_catalogue_exposes_actual_controls(tmp_path):
    p = project(tmp_path)
    p.inputs = []
    layer = NaturalMaterialLayer(p, dict(id="blue", type="material", kind="fire",
        method="alcohol", bounds=[0, 0, 64, 64], start_seconds=.25, end_seconds=1,
        style=dict(surface_curve=[[0, .8], [1, .8]])), context)
    try:
        before = Image.new("RGBA", (64, 64))
        layer.draw(before, context(0))
        assert before.getbbox() is None
        held = Image.new("RGBA", (64, 64))
        layer.draw(held, context(30))
        assert held.getbbox() is not None
        assert layer.material.frame_report["fire_source_seconds"] == .5
        props = effect_controls_catalogue("materials")["sections"]["materials"]["fire/alcohol"]
        assert "style.turbulence" in props["parameters"]
        assert "style.palette_vertical" not in props["parameters"]
        assert "style.surface_curve" in props["fixed"]
    finally:
        layer.close()
