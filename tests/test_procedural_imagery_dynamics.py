"""Third-batch topology, rule semantics, seek order and authored controls."""
import math

import numpy as np
from PIL import Image
import pytest

from framerudiments.cellular_automata import (
    RADIUS_TWO_PARITY, immigration_step, langton_grid, margolus_step, radius_two_step,
)
from framerudiments.drawn_fractals import h_segments, hilbert_vertices, levy_vertices, tree_squares
from framerudiments.effect_graph_fields import field_capabilities, render_procedural_field


def test_five_cell_parity_checks_all_neighbors_and_both_edges():
    seed = np.array([1, 0, 0, 0, 0], dtype=np.uint8)
    assert radius_two_step(seed, RADIUS_TWO_PARITY, False).tolist() == [1, 1, 1, 0, 0]
    assert radius_two_step(seed, RADIUS_TWO_PARITY, True).tolist() == [1, 1, 1, 1, 1]
    for neighborhood in range(32):
        row = np.array([(neighborhood >> bit) & 1 for bit in (4, 3, 2, 1, 0)], dtype=np.uint8)
        assert radius_two_step(row, 1 << neighborhood, False)[2] == 1
        assert radius_two_step(row, ((1 << 32) - 1) ^ (1 << neighborhood), False)[2] == 0


@pytest.mark.parametrize("wrap", [True, False])
def test_margolus_reversible_and_conservative_in_both_partitions(wrap):
    rng = np.random.default_rng(12)
    board = rng.integers(0, 2, (10, 12), dtype=np.uint8)
    a = board
    for tick in range(11):
        a = margolus_step(a, tick, wrap)
        assert a.sum() == board.sum()
    for tick in reversed(range(11)):
        a = margolus_step(a, tick, wrap, inverse=True)
    np.testing.assert_array_equal(a, board)


def test_langton_walk_turns_flips_and_keeps_marker_out_of_rule():
    a = langton_grid((7, 7), 2, 0, False)
    assert a[3, 3] == 1 and a[3, 4] == 1 and a[4, 4] == 2
    b = langton_grid((7, 7), 4, 0, False)
    assert b[3, 3] == 2
    c = langton_grid((7, 7), 5, 0, False)
    assert c[3, 3] == 0 and c[3, 2] == 2


def test_immigration_majority_birth_and_survival_preserves_species():
    board = np.zeros((7, 7), dtype=np.uint8)
    board[2:5, 3] = [2, 1, 2]
    horizontal = immigration_step(board, 8, 12, wrap=False, neighborhood="moore")
    assert horizontal[3, 2:5].tolist() == [2, 1, 2]
    assert horizontal.sum() == 5
    v = np.zeros((5, 5, 5), dtype=np.uint8)
    v[1, 2, 2] = v[3, 2, 2] = 2
    v[2, 1, 2] = 1
    assert immigration_step(v, 8, 0, wrap=False, neighborhood="orthogonal")[2, 2, 2] == 2


def test_curve_constructions_and_right_triangle_branch_lengths():
    hilbert = hilbert_vertices(4)
    assert len(hilbert) == len(set(hilbert)) == 256
    assert all(abs(a - b) == 1 for a, b in zip(hilbert, hilbert[1:]))
    levy = levy_vertices(6)
    assert len(levy) == 65 and levy[0] == 0 and levy[-1] == 1
    assert all(math.isclose(abs(a - b), .125) for a, b in zip(levy, levy[1:]))
    squares = tree_squares(1, 30)
    assert len(squares) == 3
    assert math.isclose(sum(abs(s[1] - s[0])**2 for s in squares[1:]), 1.)
    assert len(h_segments(4)) == 3 * (1 + 4 + 16 + 64)


@pytest.mark.parametrize("family", ["levy_c", "hilbert_curve", "pythagoras_tree", "h_tree"])
def test_paths_render_distinct_motion_and_stable_tiles(family):
    ref = Image.new("RGBA", (143, 113))
    cfg = {"field_type": family, "field_scale": [96, 96], "field_fractal_depth": 4}
    a = render_procedural_field(ref, cfg, tile_rows=1)
    b = render_procedural_field(ref, {**cfg, "field_fractal_rotation": .13}, tile_rows=17)
    c = render_procedural_field(ref, cfg)
    assert a.tobytes() == c.tobytes() != b.tobytes()
    assert a.getchannel("R").getextrema()[1] > 100


def test_tree_angle_is_a_real_modulation_and_margolus_rejects_odd_lattices():
    ref = Image.new("RGBA", (98, 78))
    config = {"field_type": "pythagoras_tree", "field_scale": [75, 75]}
    a = render_procedural_field(ref, {**config, "field_fractal_branch_angle": 23})
    b = render_procedural_field(ref, {**config, "field_fractal_branch_angle": 49})
    assert a.tobytes() != b.tobytes()
    assert field_capabilities(config)["controls"]["field_fractal_branch_angle"]["animatable"]
    with pytest.raises(ValueError, match="even width and height"):
        render_procedural_field(ref, {"field_type": "ca_margolus", "field_ca_width": 19})
