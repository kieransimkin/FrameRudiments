from types import SimpleNamespace

import pytest
from PIL import Image
from framerudiments import optical_variants as variants
from framerudiments.effect_graph import EffectGraph
from test_optics import spec


def plate():
    im = Image.effect_mandelbrot((176, 137), (-2, -1, 1, 1), 32).convert("RGBA")
    im.putalpha(Image.linear_gradient("L").resize(im.size))
    return im


@pytest.mark.parametrize("mode", sorted(variants.MODES))
def test_overlay_seeking_and_keyed_amount(mode):
    im = plate()
    graph = EffectGraph(spec(mode, optic_keys={"optic_amount": [[0, 0], [1, 1]]}))

    def draw(t):
        return graph.render({"background": im}, context=SimpleNamespace(output_seconds=t))

    last = draw(1)
    assert draw(0) == im
    assert last.getchannel("A") == im.getchannel("A")
    assert draw(0.45) != last and last != im
    assert draw(1) == last


@pytest.mark.parametrize("style", sorted(variants.JOINS))
def test_transition_seek_and_alpha(style):
    a = plate()
    b = a.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    first = variants.join(a, b, style, 0.31)
    assert first != variants.join(a, b, style, 0.72)
    assert first == variants.join(a, b, style, 0.31)
    clear = Image.new("RGBA", a.size, (255, 0, 0, 0))
    assert variants.join(clear, clear, style, 0.4).getchannel("A").getbbox() is None


def test_distinct_looks():
    im = plate()
    other = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    assert len({variants.render(im, {"optic": m}, 0.34).tobytes() for m in variants.MODES}) == len(
        variants.MODES
    )
    assert len({variants.join(im, other, s, 0.42).tobytes() for s in variants.JOINS}) == len(variants.JOINS)
