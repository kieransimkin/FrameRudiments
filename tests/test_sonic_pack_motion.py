"""Native graphic motion effects are seekable and can separate audio drivers."""
import pytest

from framerudiments.sonic_pack_motion import MOTION_MODES, render_motion


PALETTE = ((94, 237, 214), (234, 153, 124), (153, 150, 244), (249, 218, 168))
STYLE = dict(amount=.9, speed=.55, density=.65, phase=.22)


def _render(mode, size=(240, 135), time=12.25, beat=23.75,
            bands=(.42, .53, .64), hits=((.13, .83),), style=STYLE, seed=291):
    return render_motion(mode, size, time, beat, bands, hits, PALETTE, seed, style)


@pytest.mark.parametrize("size", [(240, 135), (135, 240)])
def test_motion_modes_are_distinct_with_native_size_and_transparency(size):
    images = [_render(mode, size) for mode in MOTION_MODES]
    assert len({image.tobytes() for image in images}) == len(MOTION_MODES)
    for image in images:
        assert image.mode == "RGBA"
        assert image.size == size
        alpha = image.getchannel("A")
        assert alpha.getextrema()[0] == 0
        assert alpha.getextrema()[1] > 170
        x0, y0, x1, y1 = alpha.getbbox()
        assert x1 - x0 > min(size) // 2 and y1 - y0 > min(size) // 2


@pytest.mark.parametrize("mode", MOTION_MODES)
def test_motion_is_pure_reactive_and_seeded(mode):
    initial = _render(mode).tobytes()
    assert initial != _render(mode, time=19.22, beat=42.6).tobytes()
    assert initial != _render(mode, hits=()).tobytes()
    assert initial != _render(mode, bands=(0, 0, 0)).tobytes()
    assert initial != _render(mode, seed=16).tobytes()
    assert initial == _render(mode).tobytes()
    assert _render(mode, style=dict(STYLE, amount=0), hits=()).tobytes() == (
        _render(mode, style=dict(STYLE, amount=0)).tobytes()
    )


def test_unknown_motion_rejected():
    with pytest.raises(ValueError, match="Unknown graphic motion effect"):
        _render("not-an-effect")
