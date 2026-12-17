import pytest
from PIL import Image
from framerudiments import optics, optical_mattes
from framerudiments.effect_graph import EffectGraph
from framerudiments.optical_presets import LOOKS, TITLES, colour_node, title_graph
from types import SimpleNamespace
from test_optics import spec


@pytest.mark.parametrize("shape", sorted(optical_mattes.SHAPES))
def test_mask_alpha(shape):
    im = Image.new("RGBA", (147, 113), (50, 80, 90, 122))
    m = "mask_" + shape
    masked = optics.render(im, dict(optic=m, optic_amount=1, optic_softness=0))
    assert masked.getchannel("A").getextrema() == (0, 122)
    assert optics.render(im, dict(optic=m, optic_mix=0)) == im
    assert masked != optics.render(im, dict(optic=m, optic_x=0.2, optic_y=0.2, optic_amount=1))


def test_easing_per_segment():
    config = spec(
        "directional",
        optic_keys={"optic_angle": [[0, 0], [1, 800], [2, 900], [3, 1000], [4, 1200], [5, 1400]]},
        optic_easing={"optic_angle": ["hold", "ease_in", "ease_out", "smooth", "linear"]},
    )
    EffectGraph(config)
    node = config["nodes"][1]
    assert [optics.sample(node, t)["optic_angle"] for t in [0.9, 1, 1.5, 2.5, 3.25, 4.5, 6]] == [
        0,
        800,
        825,
        975,
        1031.25,
        1300,
        1400,
    ]


@pytest.mark.parametrize(
    "curves", [{}, {"optic_amount": ["hold"]}, {"optic_angle": ["bad"]}, {"optic_angle": []}, None]
)
def test_bad_curves(curves):
    config = spec("directional", optic_keys={"optic_angle": [[0, 0], [1, 1]]}, optic_easing=curves)
    if curves == {}:
        EffectGraph(config)
    else:
        with pytest.raises(ValueError):
            EffectGraph(config)


def test_colour_recipes_are_distinct_and_editable():
    im = Image.effect_mandelbrot((90, 49), (-2, -1, 1, 1), 32).convert("RGBA")
    results = set()
    for name in LOOKS:
        g = EffectGraph(dict(nodes=[dict(id="background", type="source"), colour_node(name)], output="look"))
        results.add(g.render({"background": im}).tobytes())
    assert len(results) == len(LOOKS) == 50


@pytest.mark.parametrize("name", TITLES)
def test_title_entrance_and_exit(name):
    graph = EffectGraph(title_graph(name))
    im = Image.new("RGBA", (80, 60), "white")
    for t in (0, 0.5, 1):
        frame = graph.render({"plate": im}, context=SimpleNamespace(output_seconds=t))
        assert bool(frame.getbbox()) == (t == 0.5)
