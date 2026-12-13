"""Reference rules, seeking, graph binding, and compatibility for procedural fields."""
from copy import deepcopy

import numpy as np
from PIL import Image
import pytest

from framerudiments import CELLULAR_AUTOMATA, GEOMETRIC_FRACTAL_FAMILIES, geometric_fractal_field
from framerudiments.cellular_automata import elementary_step, life_step
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_fields import field_capabilities, render_procedural_field


def test_elementary_reference_rows_and_boundary():
    seed = np.array([0, 0, 0, 1, 0, 0, 0], dtype=np.uint8)
    first = elementary_step(seed, 30, False)
    assert first.tolist() == [0, 0, 1, 1, 1, 0, 0]
    assert elementary_step(first, 30, False).tolist() == [0, 1, 1, 0, 0, 1, 0]
    at_edge = np.array([1, 0, 0, 0], dtype=np.uint8)
    assert elementary_step(at_edge, 90, False).tolist() == [0, 1, 0, 0]
    assert elementary_step(at_edge, 90, True).tolist() == [0, 1, 0, 1]
    for rule in range(256):
        for neighborhood in range(8):
            row = np.array([(neighborhood >> bit) & 1 for bit in (2, 1, 0)], dtype=np.uint8)
            assert elementary_step(row, rule, False)[1] == (rule >> neighborhood) & 1


def test_life_blinker_and_real_cross_plane_birth():
    board = np.zeros((7, 7), np.uint8)
    board[2:5, 3] = 1
    horizontal = life_step(board, 1 << 3, (1 << 2) | (1 << 3), wrap=False)
    assert horizontal[3, 2:5].all() and horizontal.sum() == 3
    assert np.array_equal(life_step(horizontal, 8, 12, wrap=False), board)
    volume = np.zeros((5, 5, 5), np.uint8)
    volume[1, 2, 2] = volume[3, 2, 2] = 1
    stepped = life_step(volume, 1 << 2, 0, wrap=False, neighborhood="orthogonal")
    assert stepped[2, 2, 2] == 1
    assert volume[2].sum() == 0
    assert stepped[2, 1, 2] == 0


@pytest.mark.parametrize("family", sorted(GEOMETRIC_FRACTAL_FAMILIES))
def test_geometric_masks_known_cells(family):
    values = geometric_fractal_field(np.array([0., -.43, .62]), np.array([.12, .43, 0.]),
                                     family=family, depth=1)
    assert values.tolist() == [0., 1., 0.]


@pytest.mark.parametrize("kind", CELLULAR_AUTOMATA)
def test_automata_seek_and_tile_bytes_do_not_depend_on_render_order(kind):
    source = Image.new("RGBA", (101, 79), (8, 17, 28, 184))
    settings = {"field_type": kind, "field_seed": 11, "field_ca_width": 24,
                "field_ca_height": 20, "field_ca_depth": 12,
                "field_ca_generation": 16 if kind == "ca_elementary" else 0,
                "field_output": "alpha", "field_alpha_source": "current"}
    previous = deepcopy(settings)
    a = render_procedural_field(source, settings, tile_rows=1)
    b = render_procedural_field(source, {**settings, "field_ca_generation": 28}, tile_rows=17)
    c = render_procedural_field(source, settings, tile_rows=39)
    assert a.tobytes() == c.tobytes() != b.tobytes()
    assert 0 < a.getchannel("A").getextrema()[1] <= 184
    assert settings == previous
    cap = field_capabilities(settings)
    assert cap["cellular_automaton"]["dimension"] == CELLULAR_AUTOMATA[kind]
    assert cap["controls"]["field_ca_generation"]["animatable"]
    assert cap["controls"]["field_ca_depth"]["active"] == (CELLULAR_AUTOMATA[kind] == 3)


def test_volume_exposes_three_distinct_render_views():
    ref = Image.new("RGBA", (80, 64))
    config = {"field_type": "ca_life_3d", "field_ca_generation": 3, "field_seed": 7}
    variants = [render_procedural_field(ref, {**config, "field_ca_view": view}).tobytes()
                for view in ("slice", "density", "oblique")]
    assert len(set(variants)) == 3


def test_lattice_generation_control_reaches_effect_graph():
    graph = EffectGraph({"nodes": [
        {"id": "frame", "type": "source"},
        {"id": "ca", "type": "procedural_field", "inputs": ["frame"],
         "field_type": "ca_elementary", "field_ca_elementary_rule": 90},
    ], "output": "ca"})
    ref = Image.new("RGBA", (96, 72))
    outputs = [graph.render({"frame": ref}, parameter_values={("ca", "field_ca_generation"): g}).tobytes()
               for g in (2, 15, 2)]
    assert outputs[0] == outputs[2] != outputs[1]
    assert "field_ca_generation" not in graph.nodes["ca"].config


@pytest.mark.parametrize("config,pattern", [
    ({"field_type": "ca_life_3d", "field_ca_width": 512, "field_ca_height": 512}, "cell budget"),
    ({"field_type": "ca_life_3d", "field_ca_width": 64, "field_ca_height": 64,
      "field_ca_depth": 64, "field_ca_generation": 512}, "work budget"),
    ({"field_type": "ca_life", "field_ca_birth_mask": 1 << 9}, "impossible neighbor"),
    ({"field_type": "ca_cyclic", "field_ca_neighborhood": "orthogonal",
      "field_ca_threshold": 5}, "threshold"),
    ({"field_type": "ca_elementary", "field_ca_elementary_rule": 256}, "field_ca_elementary_rule"),
])
def test_invalid_and_expensive_lattices_are_rejected(config, pattern):
    with pytest.raises(ValueError, match=pattern):
        render_procedural_field(Image.new("RGBA", (80, 64)), config)
