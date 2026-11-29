import pytest
from PIL import Image

from framerudiments.visual_style import VisualStyle


@pytest.mark.parametrize("opacity", [0, 0.1, 0.5, 0.82, 1])
@pytest.mark.parametrize("extras", [{}, {"scale": 1.06, "offset_x": 0.01}, {"glow": 2, "blur": 1}])
def test_alpha_lut_matches_scalar_rounding_and_preserves_rgb(opacity, extras):
    source = Image.new("RGBA", (256, 4))
    source.putdata([(a, (a * 17) % 256, (a * 83) % 256, a) for _ in range(4) for a in range(256)])
    base = VisualStyle(extras).apply(source.copy())
    expected = Image.new("RGBA", base.size)
    expected.putdata([(r, g, b, round(a * opacity)) for r, g, b, a in base.getdata()])
    actual = VisualStyle({**extras, "opacity": opacity}).apply(source.copy())
    assert actual.tobytes() == expected.tobytes()


def test_opaque_background_sentinel_still_bypasses_opacity():
    background = (20, 40, 60, 180)
    source = Image.new("RGBA", (2, 1), background)
    source.putpixel((1, 0), (10, 30, 50, 180))
    actual = VisualStyle({"opacity": 0.5}).apply(source, background=background)
    assert actual.getpixel((0, 0)) == background
    assert actual.getpixel((1, 0)) == (10, 30, 50, 90)


def test_colour_grading_and_opacity_still_compose():
    source = Image.new("RGBA", (1, 1), (20, 40, 60, 180))
    actual = VisualStyle({"brightness": 2, "opacity": 0.5}).apply(source)
    assert actual.getpixel((0, 0)) == (40, 80, 120, 90)
