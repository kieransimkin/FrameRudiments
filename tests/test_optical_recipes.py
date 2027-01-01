from types import SimpleNamespace

import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.optical_presets import recipe, recipe_names, colour_node, LOOKS, title_graph, TITLES


def test_fresh_graphs_and_stable_edits():
    graph = recipe("heart_tunnel")
    graph["nodes"].clear()
    assert recipe("heart_tunnel")["nodes"]
    for name in LOOKS:
        assert recipe("grade_" + name)["nodes"][-1] == colour_node(name, "plate", "fx0")
    for name in TITLES:
        assert recipe("title_" + name) == title_graph(name)
    with pytest.raises(ValueError):
        recipe("mask_heart", start_beat=0)
    with pytest.raises(ValueError):
        recipe("heart_tunnel", start_beat=0, duration_beats=0)


def test_catalogue_and_one_way_source_clock():
    names = recipe_names()
    assert len(names) == 452
    assert "radial_zoom_blur" in names
    assert "path_fill_polygon" in names
    assert "edge_antialias" in names
    assert "path_texture_stamps" in names
    assert "depth_path_stroke" in names
    assert "point_lattice" in names
    assert "masked_mix" in names
    transitions = set()
    for name in names:
        spec = recipe(name)
        if spec["nodes"][-1]["type"] != "transition":
            EffectGraph(spec)
            continue
        transitions.add(spec["nodes"][-1]["transition_style"])
        graph = EffectGraph(recipe(name, start_beat=3, duration_beats=2))
        plates = {
            key: Image.new("RGBA", (40, 30), colour)
            for key, colour in zip(("plate", "next", "mask"), ("red", "blue", "white"))
        }
        plates = {k: v for k, v in plates.items() if k in graph.source_ids}
        for beat, endpoint in [(2, "plate"), (5, "next"), (10, "next")]:
            ctx = SimpleNamespace(source_beat=beat, beat=90, output_seconds=2)
            assert graph.render(plates, context=ctx) == plates[endpoint], name
    assert len(transitions) == 71
