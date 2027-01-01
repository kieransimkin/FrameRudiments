import pytest
from PIL import Image
from framerudiments.sharpen import sharpen, validate_sharpen
from framerudiments.effect_graph import EffectGraph


@pytest.mark.parametrize("strength,expected", [(-1, 85), (0, 100), (1, 115)])
def test_signed_detail(strength, expected):
    with Image.new("RGBA", (3, 3), (80, 80, 80, 255)) as image:
        image.putpixel((1, 1), (100, 100, 100, 255))
        with sharpen(image, {"strength": strength}) as result:
            assert result.getpixel((1, 1)) == (expected, expected, expected, 255)
            if not strength:
                assert result.tobytes() == image.tobytes()


@pytest.mark.parametrize("strength", [-1, 1])
def test_no_hidden_rgb_bleed_and_row_block_boundary(strength):
    with Image.new("RGBA", (5, 260), (255, 0, 255, 0)) as image:
        for y in range(260):
            image.putpixel((2, y), (36, 138, 217, 1 + y % 255))
        with sharpen(image, {"strength": strength}) as result:
            assert result.tobytes() == image.tobytes()


@pytest.mark.parametrize("value", [True, float("nan"), 1.01, -1.01, "1"])
def test_invalid_strength(value):
    with pytest.raises(ValueError):
        validate_sharpen({"strength": value})


def test_effect_graph_uses_same_signed_operator():
    graph = EffectGraph({"nodes": [{"id": "s", "type": "source"},
        {"id": "f", "type": "optical", "inputs": ["s"], "optic": "sharpen",
         "optic_amount": 1, "optic_sharpness": -1}], "output": "f"})
    with Image.new("RGBA", (32, 32), (60, 60, 60, 255)) as source:
        source.putpixel((15, 15), (180, 180, 180, 255))
        with graph.render({"s": source}) as result, sharpen(source, {"strength": -1}) as expected:
            assert result.tobytes() == expected.tobytes()
