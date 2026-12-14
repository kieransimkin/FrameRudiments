"""Continuous sub-voxel sampling and genuinely distinct 3D procedural fields."""
from contextlib import closing
import math

import numpy as np
import pytest
from PIL import Image

from framerudiments import Compositor
from framerudiments.effect_graph_fields import field_capabilities, field_control_apply, render_procedural_field
from framerudiments.voxel_fields import fractal_voxels, prepared_voxel_field, project_voxels, rotate_voxels
from framerudiments.voxel_lattices import LATTICE_VOLUMES, lattice_voxels, nodal_value
from framerudiments.voxel_sections import reslice_volume, section_work_units
from test_effect_graph_fields_project import configured, project

__all__ = ["project"]


def test_linear_planes_interpolate_inside_the_volume_without_axis_flips():
    grid = np.zeros((5, 3, 7))
    grid[2] = 1
    grid[1, 1, 3] = .5
    exact = reslice_volume(grid, section=.5, mode="linear")
    np.testing.assert_array_equal(exact, grid[2])
    half = reslice_volume(grid, section=.375, mode="linear")
    np.testing.assert_array_equal(half, (grid[1]+grid[2])/2)
    np.testing.assert_array_equal(reslice_volume(grid, section=0, mode="linear"), grid[0])
    np.testing.assert_array_equal(reslice_volume(grid, section=1, mode="linear"), grid[4])


@pytest.mark.parametrize("heading", [(90, 0, 0), (0, 90, 0), (0, 0, 90)])
def test_right_angle_plane_coordinates_agree_with_known_volume_axes(heading):
    grid = np.arange(5*3*7).reshape((5, 3, 7))/105
    azimuth, elevation, roll = heading
    new = reslice_volume(grid, section=.5, mode="linear", azimuth=azimuth, elevation=elevation, roll=roll)
    if roll:
        expected = np.rot90(grid[2], -1)
    else:
        expected = project_voxels(rotate_voxels(grid, azimuth, elevation), "slice", .5)
    np.testing.assert_allclose(new, expected, atol=1e-14, rtol=0)


def test_slab_mean_and_max_are_distinct_and_one_tap_behaves_as_plane():
    grid = np.zeros((5, 3, 3))
    grid[1, 1, 1], grid[2, 1, 1], grid[3, 1, 1] = .2, .4, 1
    opts = dict(section=.5, thickness=.5, samples=3)
    mean = reslice_volume(grid, mode="slab_mean", **opts)
    maximum = reslice_volume(grid, mode="slab_max", **opts)
    assert mean[1, 1] == pytest.approx(1.6/3)
    assert maximum[1, 1] == 1
    for mode in ("slab_mean", "slab_max"):
        np.testing.assert_array_equal(reslice_volume(grid, section=.5, mode=mode, samples=1), grid[2])


@pytest.mark.parametrize("family", sorted(LATTICE_VOLUMES))
def test_lattice_is_immutable_has_finite_detail_and_wraps_phase_exactly(family):
    a = lattice_voxels(family, 28, 1.5, .28, 2, .4, -1.)
    b = lattice_voxels(family, 28, 1.5, .28, 2, .4, 1.)
    np.testing.assert_array_equal(a, b)
    assert a.shape == (28,)*3 and not a.flags.writeable
    assert 0 <= a.min() < a.max() <= 1 and np.count_nonzero(a) < a.size
    assert not np.array_equal(a, lattice_voxels(family, 28, 1.5, .28, 1, .4, -1.))
    assert not np.array_equal(a, lattice_voxels(family, 28, 1.5, .28, 2, .4, -.4))


def test_nodal_formulas_and_thickness_are_not_cosmetic_aliases():
    assert nodal_value(0, 0, 0, "schwarz_p_lattice") == 1
    assert nodal_value(0, 0, 0, "gyroid_lattice") == 0
    assert nodal_value(np.pi/2, 0, 0, "schwarz_d_lattice") == pytest.approx(1/math.sqrt(2))
    grids = [lattice_voxels(f, 28, 1.5, .28, 2) for f in sorted(LATTICE_VOLUMES)]
    assert len({a.tobytes() for a in grids}) == 3
    assert np.count_nonzero(lattice_voxels("gyroid_lattice", 28, 2, .1)) < np.count_nonzero(
        lattice_voxels("gyroid_lattice", 28, 2, .5))


def test_quaternion_parameter_slice_varies_real_and_two_imaginary_axes():
    size, k = 20, .27
    q = fractal_voxels("quaternion_mandelbrot", size, 1, 2, 12, k, (0.,)*4)
    axis = (np.arange(size) + .5) * (2*1.45/size) - 1.45
    for x, y, z in [(1, 10, 10), (10, 10, 10), (14, 9, 8), (18, 18, 18)]:
        r, a, b, c = 0., 0., 0., 0.
        for _ in range(12):
            if r*r+a*a+b*b+c*c > 4:
                break
            r, a, b, c = r*r-a*a-b*b-c*c+axis[x], 2*r*a+axis[y], 2*r*b+axis[z], 2*r*c+k
        assert bool(q[z, y, x]) == (r*r+a*a+b*b+c*c <= 4)
    assert not np.array_equal(q, q[..., ::-1])
    assert not np.array_equal(q, fractal_voxels("quaternion_mandelbrot", size, 1, 2, 12, 0, (0.,)*4))


def test_folded_bulbs_use_distinct_states_and_burning_julia_has_a_useful_default():
    opts = (28, 1, 8, 16, 0., (-.68, .12, 0., 0.))
    new = [fractal_voxels(f, *opts) for f in ("burning_bulb", "burning_julia_bulb")]
    old = [fractal_voxels(f, *opts) for f in ("mandelbulb", "julia_bulb")]
    assert len({g.tobytes() for g in new + old}) == 4
    assert all(0 < g.sum() < g.size for g in new)
    base = {"field_type": "burning_julia_bulb"}
    a = prepared_voxel_field(base)
    b = prepared_voxel_field(dict(base, field_julia_c=[-.68, .12]))
    np.testing.assert_array_equal(a, b)
    assert field_control_apply(base, "field_julia_c.y", .2)["field_julia_c"] == [-.68, .2]


def test_sections_apply_to_automata_and_match_across_sampling_tiles():
    cfg = dict(field_type="ca_growth_3d", field_ca_initial=[[7, 5, 4, 1]],
               field_ca_generation=0, field_ca_width=16, field_ca_height=12, field_ca_depth=9,
               field_ca_view="slice", field_ca_slice=.53, field_volume_section_mode="slab_max",
               field_volume_section_roll=18, field_volume_azimuth=23)
    img = Image.new("RGBA", (88, 52))
    a = render_procedural_field(img, cfg, tile_rows=1)
    b = render_procedural_field(img, cfg, tile_rows=19)
    assert a.tobytes() == b.tobytes()
    assert np.asarray(a)[..., 0].max() > 0
    report = field_capabilities(cfg)
    assert report["voxel_section"]["projection"] == "orthographic"
    assert report["controls"]["field_volume_section_roll"]["active"]


def test_beat_track_and_native_motion_drive_the_same_voxel_section(project):
    data = dict(field_type="gyroid_lattice", field_volume_size=27, field_volume_view="slice",
                field_volume_section_mode="slab_mean", field_volume_azimuth=22,
                field_volume_slab_samples=5, field_scale=[120, 120], field_choreography=dict(tracks=[
                    dict(property="field_volume_slice", period_beats=2, keyframes=[[0, .23], [.5, .77], [1, .23]])
                ]))
    p = configured(project, data, [dict(node="f", property="field_volume_section_roll",
        axis="x", range=[-24, 24], motion=dict(kind="named", pattern="sway"))])
    with closing(Compositor(p)) as comp:
        contexts = [comp.context(f) for f in (0, 15, 30, 60)]
        values = [comp.effect_graph_controls.values(c, comp.effect_graph) for c in contexts]
        assert [v[("f", "field_volume_slice")] for v in values] == pytest.approx([.23, .5, .77, .23])
        assert len({v[("f", "field_volume_section_roll")] for v in values}) > 1
        images = {c.frame: comp.frame(c.frame, apply_quality=False)[0].tobytes() for c in contexts}
        assert len(set(images.values())) == 3 and images[0] == images[60]
        for n in reversed(images):
            assert comp.frame(n, apply_quality=False)[0].tobytes() == images[n]


def test_subvoxel_work_budget_preflights_without_volume_allocation():
    assert section_work_units((32, 32, 32), dict(field_volume_section_mode="nearest")) == 0
    with pytest.raises(ValueError, match="sample projection budget"):
        section_work_units((64, 512, 512), dict(field_volume_section_mode="slab_mean",
                                               field_volume_section_roll=45, field_volume_slab_samples=17))
