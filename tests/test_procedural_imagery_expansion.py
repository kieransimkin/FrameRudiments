"""Reference transitions and deterministic composition for the second imagery batch."""
import numpy as np
from PIL import Image
import pytest

from framerudiments import geometric_fractal_field
from framerudiments.cellular_automata import (
    excitable_step, generations_step, reversible_step, totalistic_step, wireworld_step,
)
from framerudiments.drawn_fractals import dragon_vertices, koch_vertices
from framerudiments.effect_graph_fields import field_capabilities, render_procedural_field


def test_totalistic_base_three_rule_and_boundary():
    row = np.array([2, 1, 0, 2], dtype=np.uint8)
    # Sum 3 -> state 2; sum 5 -> state 1; every other sum -> state 0.
    rule = 2 * 3**3 + 3**5
    assert totalistic_step(row, rule, False).tolist() == [2, 2, 2, 0]
    assert totalistic_step(row, rule, True).tolist() == [1, 2, 2, 0]


@pytest.mark.parametrize("wrap", [False, True])
def test_second_order_automaton_inverts_one_and_many_steps(wrap):
    rng = np.random.default_rng(9)
    previous, current = rng.integers(0, 2, (2, 63), dtype=np.uint8)
    a, b = previous, current
    for _ in range(27):
        a, b = b, reversible_step(a, b, 90, wrap)
    for _ in range(27):
        a, b = reversible_step(b, a, 90, wrap), a
    np.testing.assert_array_equal(a, previous)
    np.testing.assert_array_equal(b, current)


def test_wireworld_head_tail_and_excess_heads():
    grid = np.zeros((7, 9), dtype=np.uint8)
    grid[3, 1:8] = [2, 1, 3, 3, 3, 3, 3]
    grid[2, 5:8] = 1
    result = wireworld_step(grid, False)
    assert result[3, 1:8].tolist() == [3, 2, 1, 1, 1, 3, 1]
    assert result[1, 5] == 0  # Empty cells are not wires.


def test_excitable_volume_and_generations_refractory_states():
    grid = np.zeros((5, 5, 5), dtype=np.uint8)
    grid[1, 2, 2] = 1
    grid[2, 1, 2] = 3
    kwargs = {"wrap": False, "neighborhood": "orthogonal"}
    result = excitable_step(grid, 4, 1, **kwargs)
    assert result[2, 2, 2] == 1  # Cross-plane excitation.
    assert result[1, 2, 2] == 2 and result[2, 1, 2] == 0
    result = generations_step(grid, 4, 1 << 1, 0, **kwargs)
    assert result[2, 2, 2] == 1
    assert result[1, 2, 2] == 2 and result[2, 1, 2] == 0
    assert generations_step(result, 4, 0, 0, **kwargs)[1, 2, 2] == 3


def test_construction_geometry():
    dragon = dragon_vertices(7)
    assert len(dragon) == 2**7 + 1 and all(abs(a - b) == 1 for a, b in zip(dragon, dragon[1:]))
    koch = koch_vertices(4)
    assert len(koch) == 3 * 4**4
    np.testing.assert_allclose([abs(a - b) for a, b in zip(koch, koch[1:] + koch[:1])], 3**-4)
    values = geometric_fractal_field(np.array([0., -.4, 0.]), np.array([0., -.4, -.4]),
                                     family="vicsek", depth=1)
    assert values.tolist() == [1., 0., 1.]


@pytest.mark.parametrize("family", ["barnsley_fern", "dragon_curve", "koch_snowflake", "vicsek"])
def test_fractal_panels_are_seekable_and_tiled(family):
    ref = Image.new("RGBA", (137, 111))
    config = {"field_type": family, "field_scale": [95, 95], "field_fractal_depth": 4}
    a = render_procedural_field(ref, config, tile_rows=1)
    b = render_procedural_field(ref, {**config, "field_fractal_rotation": .23}, tile_rows=21)
    c = render_procedural_field(ref, config, tile_rows=32)
    assert a.tobytes() == c.tobytes() != b.tobytes()
    assert a.getchannel("R").getextrema()[1] > 120
    cap = field_capabilities(config)
    assert cap["fractal"]["sampled_mask"] is (family != "vicsek")
    assert cap["controls"]["field_fractal_raster_size"]["active"] is (family != "vicsek")


def test_fern_seed_and_family_work_budgets():
    plane = np.linspace(-.5, .5, 64)
    u, v = np.meshgrid(plane, plane)
    kwargs = {"family": "barnsley_fern", "depth": 5, "raster_size": 128}
    a = geometric_fractal_field(u, v, **kwargs, seed=704)
    b = geometric_fractal_field(u, v, **kwargs, seed=705)
    assert not np.array_equal(a, b)
    with pytest.raises(ValueError, match="koch_snowflake limit"):
        render_procedural_field(Image.new("RGBA", (10, 10)),
                                {"field_type": "koch_snowflake", "field_fractal_depth": 8})
