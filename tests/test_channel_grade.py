"""Byte-for-byte compatibility with the established scalar grading path."""
from unittest.mock import patch

from PIL import Image
import pytest

from framerudiments.visual_style import VisualStyle, _channel_grade


@pytest.fixture
def rgba_bytes():
    image = Image.new("RGBA", (256, 256))
    image.putdata([(value, value * 37 % 256, value * 97 % 256, alpha)
                   for alpha in range(256) for value in range(256)])
    return image


@pytest.mark.parametrize("settings", [
    {"brightness": .45},
    {"contrast": 1.3},
    {"gamma": .7},
    {"posterize": 9},
    {"brightness": 1.7, "contrast": 1.3, "gamma": .7, "posterize": 9, "opacity": .5},
    {"brightness": 0, "gamma": 2.2, "opacity": 0},
    {"brightness": .45, "opacity": .37, "blur": .5, "glow": .7},
    {"brightness": .45, "scale": 1.03, "offset_x": .004, "transform_sampling": "subpixel"},
])
@pytest.mark.parametrize("background", [(0, 0, 0, 0), (65, 29, 161, 89)])
def test_channel_grade_matches_scalar_for_all_channel_and_alpha_values(rgba_bytes, settings, background):
    style = VisualStyle(settings)
    with patch("framerudiments.visual_style._channel_grade", return_value=None):
        expected = style.apply(rgba_bytes.copy(), background)
    actual = style.apply(rgba_bytes.copy(), background)
    assert actual.tobytes() == expected.tobytes()


def test_channel_grade_preserves_hidden_rgb_and_in_place_identity():
    image = Image.new("RGBA", (3, 1))
    image.putdata([(233, 107, 71, 0), (177, 72, 49, 1), (84, 144, 213, 255)])
    result = VisualStyle({"brightness": .45, "opacity": 0}).apply(image)
    assert result is image
    assert result.getpixel((0, 0)) == (233, 107, 71, 0)
    assert result.getpixel((1, 0)) == (80, 32, 22, 0)
    assert result.getpixel((2, 0)) == (38, 65, 96, 0)


@pytest.mark.parametrize("settings", [
    {"brightness": .45, "threshold": .3},
    {"brightness": .45, "hue_shift": 25},
    {"brightness": .45, "saturation": .7},
    {"gradient": {"mode": "horizontal", "stops": ["#000000", "#ffffff"]}},
])
def test_coupled_and_spatial_grades_keep_scalar_dispatch(settings):
    image = Image.new("RGBA", (3, 2), (50, 100, 200, 200))
    assert _channel_grade(image, VisualStyle(settings), (0, 0, 0, 0)) is None


def test_solid_background_keeps_scalar_dispatch_and_exact_background_bytes():
    background = (50, 100, 200, 255)
    image = Image.new("RGBA", (2, 1), background)
    image.putpixel((1, 0), (100, 200, 50, 127))
    style = VisualStyle({"brightness": .45, "opacity": .4})
    assert _channel_grade(image, style, background) is None
    result = style.apply(image, background)
    assert result.getpixel((0, 0)) == background
    assert result.getpixel((1, 0)) == (45, 90, 22, 51)
