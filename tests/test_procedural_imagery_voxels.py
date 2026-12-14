"""Volume topology, reaction/diffusion dynamics and compositor controls."""
import numpy as np
from PIL import Image
import pytest

from framerudiments.cellular_automata import larger_life_step, reaction_spots, reaction_step
from framerudiments.effect_graph_fields import field_capabilities, render_procedural_field
from framerudiments.voxel_fields import (
    VOLUME_FRACTALS, fractal_voxels, menger_voxels, project_voxels, tetrahedron_voxels,
)


def test_menger_exact_occupancy_in_a_ternary_lattice():
    assert menger_voxels(27, 1).sum() == 20 * 9**3
    assert menger_voxels(27, 2).sum() == 20**2 * 3**3
    assert menger_voxels(27, 3).sum() == 20**3
    vox = menger_voxels(27, 3)
    assert vox[0, 0, 0] and not vox[13, 13, 13]
    assert len({project_voxels(vox, v, .5).tobytes() for v in ("oblique", "slice", "density")}) == 3


def test_tetrahedral_refinement_removes_material_only():
    coarse = tetrahedron_voxels(48, 1)
    fine = tetrahedron_voxels(48, 3)
    assert 0 < fine.sum() < coarse.sum()
    assert not (fine & ~coarse).any()


def test_zero_constant_quaternion_matches_unit_ball_section():
    c = (0., 0., 0., 0.)
    grid = fractal_voxels("quaternion_julia", 27, 1, 2, 24, 0., c)
    assert grid[13, 13, 13] and not grid[0, 0, 0]
    assert np.array_equal(grid, grid[::-1, :, :])
    narrower = fractal_voxels("quaternion_julia", 27, 1, 2, 24, .6, c)
    assert 0 < narrower.sum() < grid.sum()
    assert not grid.flags.writeable


@pytest.mark.parametrize("family", sorted(VOLUME_FRACTALS))
def test_volume_render_and_planar_camera_are_tile_independent(family):
    ref = Image.new("RGBA", (121, 101))
    config = {"field_type": family, "field_volume_detail": 2, "field_volume_size": 28, "field_volume_iterations": 12}
    a = render_procedural_field(ref, config, tile_rows=4)
    b = render_procedural_field(ref, {**config, "field_fractal_rotation": .19}, tile_rows=19)
    c = render_procedural_field(ref, config, tile_rows=32)
    assert a.tobytes() == c.tobytes() != b.tobytes()
    cap = field_capabilities(config)
    assert cap["fractal"]["volume"]
    assert cap["controls"]["field_volume_size"]["active"]


def test_larger_than_life_excludes_center_for_both_boundaries():
    board = np.zeros((7, 7), dtype=np.uint8)
    board[0, 0] = board[6, 6] = 1
    bounded = larger_life_step(board, 2, (2, 2), (1, 1), False)
    wrapped = larger_life_step(board, 2, (2, 2), (1, 1), True)
    assert not bounded[0, 0] and wrapped[0, 0]
    assert wrapped[0, 6] and not bounded[0, 6]


@pytest.mark.parametrize("dimension", [2, 3])
def test_reaction_reservoir_stays_fixed_and_diffuses_between_cells(dimension):
    shape = (7,) * dimension
    u, v = np.ones(shape), np.zeros(shape)
    kwargs = dict(feed=.035, kill=.059, diffusion_u=.16, diffusion_v=.08, wrap=False)
    a, b = reaction_step(u, v, **kwargs)
    np.testing.assert_array_equal(a, u)
    np.testing.assert_array_equal(b, v)
    center = (3,) * dimension
    v[center], u[center] = .25, .5
    a, b = reaction_step(u, v, **kwargs)
    adjacent = (2,) + center[1:]
    assert a[adjacent] < 1 and b[adjacent] > 0
    assert a.min() >= 0 and b.max() <= 1


def test_structured_reaction_seed_is_repeatable_in_three_dimensions():
    shape = (17, 27, 31)
    a = reaction_spots(shape, 4, 32)
    assert 0 < a.sum() < a.size
    assert np.count_nonzero(a.any(axis=(1, 2))) > 1
    np.testing.assert_array_equal(a, reaction_spots(shape, 4, 32))
    assert not np.array_equal(a, reaction_spots(shape, 4, 33))


def test_new_bounds_fail_before_resource_use():
    ref = Image.new("RGBA", (20, 16))
    with pytest.raises(ValueError, match="field_volume_size"):
        render_procedural_field(ref, {"field_type": "mandelbulb", "field_volume_size": 97})
    with pytest.raises(ValueError, match="Larger-than-Life intervals"):
        render_procedural_field(ref, {"field_type": "ca_larger_than_life", "field_ca_birth_max": 25})
