"""Voxel-camera, fold geometry and new reversible/discrete-history tests."""
import numpy as np
from PIL import Image
import pytest

from framerudiments.cellular_automata import margolus_volume_step
from framerudiments.effect_graph_fields import field_capabilities, render_procedural_field
from framerudiments.voxel_fields import fractal_voxels, menger_voxels, project_voxels, rotate_voxels


def test_camera_right_angle_rotates_the_volume_not_its_projection():
    grid = np.arange(4 * 7 * 9, dtype=np.uint16).reshape(4, 7, 9)
    assert rotate_voxels(grid, 0, 0) is grid
    rotated = rotate_voxels(grid, 90, 0)
    np.testing.assert_array_equal(rotated, np.rot90(grid, axes=(0, 2)))
    assert rotate_voxels(grid, 23, -17).shape != grid.shape


def test_surface_mode_conserves_projection_mask():
    grid = np.zeros((8, 12, 11))
    grid[3, 2:7, 3:8] = .6
    grid[5, 5:10, 5:9] = 1.
    result = project_voxels(grid, "surface", .5)
    np.testing.assert_array_equal(result > 0, grid.any(axis=0))
    assert 0 < result.max() <= 1


def test_corner_sponge_exact_small_ternary_counts():
    assert menger_voxels(27, 2, "cantor_dust_3d").sum() == 8**2 * 3**3
    assert menger_voxels(27, 2, "vicsek_sponge").sum() == 9**2 * 3**3
    assert menger_voxels(27, 3, "cantor_dust_3d").sum() == 8**3
    assert menger_voxels(27, 3, "vicsek_sponge").sum() == 9**3


@pytest.mark.parametrize("wrap", [False, True])
def test_six_phase_margolus_cube_reverses_and_conserves_population(wrap):
    rng = np.random.default_rng(30)
    seed = rng.integers(0, 2, (6, 8, 10), dtype=np.uint8)
    box = seed
    for t in range(18):
        box = margolus_volume_step(box, t, wrap)
        assert box.sum() == seed.sum()
    for t in reversed(range(18)):
        box = margolus_volume_step(box, t, wrap, inverse=True)
    np.testing.assert_array_equal(seed, box)


def test_escape_volumes_differ_and_are_immutable():
    box = fractal_voxels("mandelbox", 28, 1, 2, 16, 0, (0., 0., 0., 0.), -1.82)
    bulb = fractal_voxels("julia_bulb", 28, 1, 8, 16, 0, (-.54, .35, .28, 0.))
    assert 0 < box.sum() < box.size and 0 < bulb.sum() < bulb.size
    assert not np.array_equal(box, bulb) and not box.flags.writeable


@pytest.mark.parametrize("kind", ["mandelbox", "ca_margolus_3d", "ca_cyclic_3d"])
def test_camera_controls_render_and_seek_exactly(kind):
    ref = Image.new("RGBA", (118, 94))
    config = {"field_type": kind, "field_volume_size": 28, "field_ca_generation": 7}
    a = render_procedural_field(ref, config, tile_rows=1)
    b = render_procedural_field(ref, {**config, "field_volume_azimuth": 40,
                                      "field_volume_elevation": 25}, tile_rows=17)
    c = render_procedural_field(ref, config)
    assert a.tobytes() == c.tobytes() != b.tobytes()
    assert field_capabilities(config)["controls"]["field_volume_azimuth"]["units"] == "degrees"


def test_new_constraints_reject_invalid_box_scale_or_odd_voxel_blocks():
    ref = Image.new("RGBA", (96, 72))
    with pytest.raises(ValueError, match="box_scale"):
        render_procedural_field(ref, {"field_type": "mandelbox", "field_volume_box_scale": .5})
    with pytest.raises(ValueError, match="even depth"):
        render_procedural_field(ref, {"field_type": "ca_margolus_3d", "field_ca_depth": 17})
