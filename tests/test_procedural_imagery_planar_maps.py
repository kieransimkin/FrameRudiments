"""Reference recurrences, singularity handling, field integration and timing."""
from contextlib import closing
import math

import numpy as np
import pytest
from PIL import Image

from framerudiments import (
    ADVANCED_PLANAR_FAMILIES, Compositor, OrbitTrap, advanced_planar_field, julia_escape_field,
)
from framerudiments.effect_graph_fields import field_capabilities, field_work_units, render_procedural_field
from framerudiments.planar_maps import magnet_step
from test_effect_graph_fields_project import configured, project

__all__ = ["project"]


@pytest.mark.parametrize("second", [False, True])
def test_magnet_matches_reference_rational_formula(second):
    z = np.array([.12+.3j, -.7-.1j, 1.22+.3j, .4+1.4j])
    c = np.array([-.5+.3j, 1.77+.2j, 2.2-.61j, 3.5-.4j])
    if second:
        a = (c-1)*(c-2)
        expected = ((z**3 + 3*(c-1)*z + a) / (3*z**2 + 3*(c-2)*z + a + 1))**2
    else:
        expected = ((z*z+c-1)/(2*z+c-2))**2
    values, poles = magnet_step(z, c, second=second)
    np.testing.assert_allclose(values, expected, rtol=1e-12)
    assert not poles.any()


@pytest.mark.parametrize("second,n", [(False, 2), (True, 3)])
def test_removable_magnet_singularity_is_not_a_true_pole(second, n):
    z = np.array([1+0j, -.11+.32j, 0+0j])
    values, poles = magnet_step(z, 0j, second=second)
    np.testing.assert_allclose(values, ((z + n - 1) / n)**2, rtol=1e-12)
    assert not poles.any()
    if not second:
        c = 2.
    else:
        # At z=0 the Type II denominator is c²−3c+3.
        c = (3 + math.sqrt(3)*1j)/2
    _, poles = magnet_step(np.array([0j]), c, second=second)
    assert poles[0]


def test_magnet_separates_outcome_bands_and_honours_the_trap_region():
    x = np.array([0., 1.])
    cfg = dict(family="magnet_i_julia", constant=(2, 0), iterations=10)
    zero = np.zeros_like(x)
    split = advanced_planar_field(x, zero, **cfg)
    assert 0 < split[0] < .5 < split[1] <= 1
    convergence = advanced_planar_field(x, zero, **cfg, magnet_color="convergence")
    escape = advanced_planar_field(x, zero, **cfg, magnet_color="escape")
    assert convergence[0] == escape[1] == 0
    assert convergence[1] > 0 and escape[0] > 0
    trapped = advanced_planar_field(x, zero, **cfg, trap=OrbitTrap(shape="line", region="resolved"))
    assert trapped[0] == split[0] and trapped[1] == 1  # no finite sample at the true pole


def test_zero_phoenix_feedback_is_the_classic_julia_recurrence():
    x, y = np.meshgrid(np.linspace(-1.2, 1.2, 30), np.linspace(-.6, .6, 20))
    kwargs = dict(constant=(-.77, .156), iterations=37, phase=.21, orbit_radius=.09, rotation=.34)
    legacy = julia_escape_field(x, y, **kwargs)
    new = advanced_planar_field(x, y, **kwargs, family="phoenix_julia", phoenix_feedback=(0, 0))
    np.testing.assert_array_equal(new, legacy)
    assert not np.array_equal(new, advanced_planar_field(x, y, **kwargs,
                                                        family="phoenix_julia", phoenix_feedback=(-.5, .1)))


@pytest.mark.parametrize("family", ["spider_julia", "phoenix_julia"])
def test_memory_map_orbit_matches_independent_scalar_recurrence(family):
    # Select a tight trap exactly on the third update: it must hit 1 because
    # previous z (Phoenix) or evolving c (Spider) was kept per pixel.
    z, c0, previous = .17+.22j, -.18+.15j, 0j
    c = c0
    for _ in range(3):
        new = z*z+c
        if family == "phoenix_julia":
            new += (-.45+.13j)*previous
            previous = z
        else:
            c = .27*c + new
        z = new
    trap = OrbitTrap(shape="point", width=.005, center=(z.real, z.imag))
    image = advanced_planar_field(np.array([.17, .25]), np.array([.22, -.55]), family=family, iterations=3,
                                  constant=(c0.real, c0.imag), phoenix_feedback=(-.45, .13), spider_memory=.27,
                                  trap=trap)
    assert image[0] == pytest.approx(1, abs=1e-13)
    assert image[1] < 1


@pytest.mark.parametrize("family", sorted(ADVANCED_PLANAR_FAMILIES))
@pytest.mark.parametrize("output", ["color", "alpha", "vector"])
def test_new_family_tiles_and_periodic_camera_endpoints_are_identical(family, output):
    img = Image.new("RGBA", (56, 40), "#4d6898ba")
    cfg = dict(field_type=family, field_output=output, field_scale=[26, 26],
               field_fractal_iterations=25, field_fractal_orbit_radius=.1, field_alpha_source="current",
               field_trap_shape="cross", field_trap_center=[.25, -.15], field_trap_mix=.7)
    a = render_procedural_field(img, dict(cfg, field_fractal_phase=-1), tile_rows=1)
    b = render_procedural_field(img, dict(cfg, field_fractal_phase=1), tile_rows=19)
    assert a.tobytes() == b.tobytes()
    assert np.unique(np.asarray(a).reshape(-1, 4), axis=0).shape[0] > 1
    meta = field_capabilities(cfg)
    assert meta["fractal"]["orbit_traps"]
    assert meta["fractal"]["plane"] == ("seed" if family.endswith("_julia") else "parameter")


def test_phoenix_feedback_and_constant_are_beat_and_native_motion_targets(project):
    p = configured(project, dict(field_type="phoenix_julia", field_scale=[70, 70], field_fractal_iterations=36,
        field_choreography=dict(tracks=[dict(property="field_map_constant.x", period_beats=2,
                                             keyframes=[[0, .52], [.5, .6], [1, .52]])])), [
        dict(node="f", property="field_phoenix_feedback.y", axis="x", range=[-.18, .18],
             motion=dict(kind="named", pattern="sway"))
    ])
    with closing(Compositor(p)) as comp:
        contexts = [comp.context(f) for f in (0, 15, 30, 60)]
        values = [comp.effect_graph_controls.values(c, comp.effect_graph) for c in contexts]
        assert [v[("f", "field_map_constant.x")] for v in values] == pytest.approx([.52, .56, .6, .52])
        assert len({v[("f", "field_phoenix_feedback.y")] for v in values}) > 1
        frames = {c.frame: comp.frame(c.frame, apply_quality=False)[0].tobytes() for c in contexts}
        assert len(set(frames.values())) > 1
        for n in reversed(frames):
            assert comp.frame(n, apply_quality=False)[0].tobytes() == frames[n]


def test_map_work_budget_and_invalid_parameters():
    size = (1000, 1000)
    new = dict(field_type="magnet_ii", field_fractal_iterations=512)
    assert field_work_units(size, new) > field_work_units(size, dict(new, field_type="mandelbrot"))
    with pytest.raises(ValueError, match="work budget"):
        render_procedural_field(Image.new("RGBA", size), new)
    for cfg in (
        dict(field_type="phoenix", field_phoenix_feedback=[3, 0]),
        dict(field_type="spider", field_spider_memory=1.1),
        dict(field_type="magnet_i", field_magnet_tolerance=0),
        dict(field_type="magnet_ii", field_magnet_color="unknown"),
    ):
        with pytest.raises(ValueError):
            field_capabilities(cfg)
