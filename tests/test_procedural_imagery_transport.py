"""Reference steps and rendered output for sampled orbits and transport rules."""
import numpy as np
from PIL import Image
import pytest

from framerudiments.cellular_automata import forest_step, toom_step, traffic_step
from framerudiments.drawn_fractals import orbit_density, polygon_ifs
from framerudiments.effect_graph_fields import render_procedural_field


def test_traffic_updates_all_cars_at_once_and_preserves_cars_on_ring():
    rng = np.random.default_rng(12)
    row = np.array([1, 0, 3, 0, 0, 0, 0, 0], dtype=np.uint8)
    advanced = traffic_step(row, 4, 0., rng, True)
    assert advanced.tolist() == [0, 2, 0, 0, 0, 4, 0, 0]
    end = np.array([0, 0, 0, 0, 3], dtype=np.uint8)
    assert traffic_step(end, 4, 0., rng, True).tolist() == [0, 0, 4, 0, 0]
    assert not traffic_step(end, 4, 0., rng, False).any()
    stopped = traffic_step(row, 4, 1., rng, True)
    assert np.count_nonzero(stopped) == 2 and stopped[0] == 1


def test_toom_chooses_north_east_majority_without_mutating_input():
    grid = np.zeros((5, 5), np.uint8)
    grid[1, 2] = grid[2, 3] = 1
    out = toom_step(grid, False)
    assert out[2, 2] == 1 and grid[2, 2] == 0
    assert out[0, 0] == 0


def test_forest_fire_crosses_depth_and_probabilities_have_exact_endpoints():
    grid = np.zeros((5, 5, 5), np.uint8)
    grid[1, 2, 2], grid[2, 2, 2], grid[3, 2, 2] = 2, 1, 1
    rng = np.random.default_rng(3)
    kwargs = {"wrap": False, "neighborhood": "orthogonal"}
    a = forest_step(grid, 0., 0., rng, **kwargs)
    assert a[1, 2, 2] == 0 and a[2, 2, 2] == 2 and a[3, 2, 2] == 1
    b = forest_step(grid, 1., 1., rng, **kwargs)
    assert b[0, 0, 0] == 1 and b[3, 2, 2] == 2


def test_orbits_and_polygon_ifs_are_distinct_and_deterministic():
    a = orbit_density(96, 4, 17)
    b = orbit_density(96, 4, 17, bounded=True)
    assert a.sum() > 0 and b.sum() > 0 and not np.array_equal(a, b)
    np.testing.assert_array_equal(a, orbit_density(96, 4, 17))
    assert not np.array_equal(a, orbit_density(96, 4, 18))
    pentagons, radius, _ = polygon_ifs(5, 3, center_copy=False)
    centers, hex_radius, _ = polygon_ifs(6, 3, center_copy=True)
    assert len(pentagons) == 125 and len(centers) == 343
    assert 0j in centers and 0j not in pentagons
    assert radius > hex_radius > 0


@pytest.mark.parametrize("family", ["buddhabrot", "anti_buddhabrot", "sierpinski_pentagon", "hexaflake"])
def test_fractal_camera_is_seekable_and_tile_independent(family):
    ref = Image.new("RGBA", (123, 93))
    config = {"field_type": family, "field_fractal_depth": 4, "field_fractal_raster_size": 256,
              "field_scale": [83, 83], "field_seed": 11}
    a = render_procedural_field(ref, config, tile_rows=3)
    b = render_procedural_field(ref, {**config, "field_fractal_rotation": .2}, tile_rows=17)
    c = render_procedural_field(ref, config, tile_rows=21)
    assert a.tobytes() == c.tobytes() != b.tobytes()
