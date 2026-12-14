"""Authored cell coordinates, reversible ternary rules and additional fractals."""
from copy import deepcopy

import numpy as np
from PIL import Image
import pytest

from framerudiments.cellular_automata import ca_surface, reversible_ternary_step
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_fields import render_procedural_field
from framerudiments.fractals import newton_fractal_field
from framerudiments.voxel_fields import menger_voxels, octahedron_voxels


def test_authored_life_glider_moves_by_one_cell_in_four_steps():
    points = [(3, 2), (4, 3), (2, 4), (3, 4), (4, 4)]
    cfg = {"field_type": "ca_life", "field_ca_width": 12, "field_ca_height": 10,
           "field_ca_initial": [[x, y, 1] for x, y in points]}
    a = ca_surface({**cfg, "field_ca_generation": 0})
    b = ca_surface({**cfg, "field_ca_generation": 4})
    assert {(x, y) for y, x in np.argwhere(a == 1)} == set(points)
    assert {(x, y) for y, x in np.argwhere(b == 1)} == {(x + 1, y + 1) for x, y in points}
    np.testing.assert_array_equal(a, ca_surface({**cfg, "field_ca_generation": 0, "field_seed": 21}))


def test_authored_volume_uses_xyz_and_explicit_empty_does_not_randomize():
    cfg = {"field_type": "ca_life_3d", "field_ca_width": 8, "field_ca_height": 6, "field_ca_depth": 4,
           "field_ca_generation": 0, "field_ca_view": "slice", "field_ca_slice": 2 / 3}
    a = ca_surface({**cfg, "field_ca_initial": [[6, 1, 2, 1]]})
    assert a.shape == (6, 8) and a.sum() == 1 and a[1, 6] == 1
    assert not ca_surface({**cfg, "field_ca_initial": []}).any()


@pytest.mark.parametrize("cells,match", [
    ([[1, 2, 1], [1, 2, 0]], "duplicate"),
    ([[1, 9, 1]], "outside"),
    ([[1.0, 2, 1]], "integer"),
    ([[0, 0, 2]], "state"),
    ([[0, 0, 1]] * 4097, "4096"),
])
def test_authored_invalid_cells_fail_before_allocation(cells, match):
    with pytest.raises(ValueError, match=match):
        render_procedural_field(Image.new("RGBA", (24, 16)),
                                {"field_type": "ca_life", "field_ca_width": 9, "field_ca_height": 9,
                                 "field_ca_initial": cells})


def test_authored_initial_is_static_detached_and_seekable():
    entries = [[8, 1], [13, 2]]
    graph = EffectGraph({"nodes": [{"id": "source", "type": "source"},
                                   {"id": "ca", "type": "procedural_field", "inputs": ["source"],
                                    "field_type": "ca_reversible_ternary", "field_ca_initial": entries}],
                         "output": "ca"})
    before = deepcopy(graph.nodes["ca"].config)
    ref = Image.new("RGBA", (90, 80))
    samples = [graph.render({"source": ref}, parameter_values={("ca", "field_ca_generation"): g}).tobytes()
               for g in (11, 22, 11)]
    assert samples[0] == samples[2] != samples[1]
    assert graph.nodes["ca"].config == before
    with pytest.raises(ValueError):
        graph.validate_control_target("ca", "field_ca_initial")


def test_ternary_second_order_rule_reverses():
    rng = np.random.default_rng(17)
    p, c = rng.integers(0, 3, (2, 44), dtype=np.uint8)
    following = reversible_ternary_step(p, c, 857, True)
    np.testing.assert_array_equal(reversible_ternary_step(following, c, 857, True), p)


def test_halley_basin_is_finite_distinct_and_periodic():
    u, v = np.meshgrid(np.linspace(-1.4, 1.4, 43), np.linspace(-1, 1, 32))
    a = newton_fractal_field(u, v, degree=5, method="halley", phase=-1)
    b = newton_fractal_field(u, v, degree=5, method="halley", phase=1)
    c = newton_fractal_field(u, v, degree=5, method="newton", phase=-1)
    np.testing.assert_array_equal(a, b)
    assert np.isfinite(a).all() and not np.array_equal(a, c)


def test_octahedron_refines_and_cross_sponge_retains_seven_cubes():
    a = octahedron_voxels(48, 1)
    b = octahedron_voxels(48, 3)
    assert 0 < b.sum() < a.sum() and not (b & ~a).any()
    assert menger_voxels(27, 3, "cross_sponge").sum() == 7**3
