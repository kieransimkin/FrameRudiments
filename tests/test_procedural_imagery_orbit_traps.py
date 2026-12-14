"""Actual recurrence samples, tile invariance, musical controls and work bounds."""
from contextlib import closing
import math

import numpy as np
import pytest
from PIL import Image

from framerudiments import Compositor, OrbitTrap, escape_time_field, julia_escape_field, newton_fractal_field
from framerudiments.effect_graph_fields import field_capabilities, field_work_units, render_procedural_field
from framerudiments.orbit_traps import OrbitMeasure, SHAPES
from test_effect_graph_fields_project import configured, project

__all__ = ["project"]


@pytest.mark.parametrize("shape,samples,expected", [
    ("point", [0j, 1+2j], [0, math.sqrt(5)]),
    ("line", [1+2j, 3+0j], [2, 0]),
    ("cross", [1+2j, 0+3j], [1, 0]),
    ("circle", [0j, .5j, .9j], [.5, 0, .4]),
    ("box", [.25+.25j, .5+.5j, 1+1j], [.25, 0, math.sqrt(.5)]),
    ("diamond", [.5+0j, 0j], [0, math.sqrt(.125)]),
    ("segment", [.5+0j, .5+.3j, 1+0j], [0, .3, .5]),
    ("spiral", [.5+0j, .25+0j], [0, .25]),
])
def test_trap_geometry(shape, samples, expected):
    measure = OrbitMeasure(OrbitTrap(shape=shape), (len(samples),))
    np.testing.assert_allclose(measure.distance(np.array(samples)), expected, atol=1e-14, rtol=0)


def test_uses_updated_orbit_samples_not_the_shared_mandelbrot_seed():
    samples = np.array([0., 1., 3.])
    values = escape_time_field(samples, np.zeros_like(samples), center=(.5, 0), iterations=4,
                               trap=OrbitTrap(shape="point", width=.1))
    assert values[0] == 1.
    assert values[1] == pytest.approx(math.exp(-10))
    assert values[2] == pytest.approx(math.exp(-30))


def test_terminal_selection_uses_escape_not_smooth_colour():
    x = np.array([0., 60.])
    y = np.zeros_like(x)
    settings = dict(center=(.5, 0), iterations=2)
    ordinary = escape_time_field(x, y, **settings)
    assert ordinary[1] == 0  # immediate escape is clamped to the usual zero baseline
    # The trap need not be centred on the exterior point: max width still
    # produces a small but nonzero scalar for an observed terminal sample.
    resolved = escape_time_field(x, y, **settings, trap=OrbitTrap(shape="point", width=2, region="resolved"))
    assert resolved[0] == 0 and resolved[1] > 0
    unresolved = escape_time_field(x, y, **settings, trap=OrbitTrap(shape="point", region="unresolved"))
    np.testing.assert_array_equal(unresolved, [1, 0])


@pytest.mark.parametrize("method", ["newton", "halley"])
def test_root_basins_ink_converged_orbits_and_skip_singular_points(method):
    x = np.array([0., 1.])
    y = np.zeros_like(x)
    normal = newton_fractal_field(x, y, method=method)
    covered = newton_fractal_field(x, y, method=method, trap=OrbitTrap(shape="line", region="resolved"))
    assert normal[0] == 0
    np.testing.assert_array_equal(covered, [0, 1])
    unresolved = newton_fractal_field(x, y, method=method, trap=OrbitTrap(shape="point", region="unresolved"))
    np.testing.assert_array_equal(unresolved, normal)


def test_hit_time_ties_keep_earliest_iteration_and_dead_samples_have_no_effect():
    trap = OrbitTrap(shape="point", detail="hit_time", mix=.5)
    measure = OrbitMeasure(trap, (3,))
    mask = np.array([True, True, True])
    measure.observe(mask, np.array([0j, 1+0j, complex(float('nan'), 0)]), 0)
    measure.observe(mask, np.array([0j, 0j, complex(float('inf'), 0)]), 3)
    np.testing.assert_allclose(measure.apply(np.array([0., 0., .4]), iterations=4), [.5, .1, .4])


@pytest.mark.parametrize("output", ["color", "alpha", "grayscale", "vector"])
def test_tiling_is_pixel_stable_and_mix_zero_is_exact_legacy(output):
    img = Image.new("RGBA", (84, 60), "#6821ec9f")
    cfg = dict(field_type="julia", field_output=output, field_scale=[37, 37],
               field_trap_shape="spiral", field_trap_radius=.37, field_trap_detail="bands",
               field_alpha_source="current", field_julia_iterations=35)
    a = render_procedural_field(img, cfg, tile_rows=1)
    b = render_procedural_field(img, cfg, tile_rows=23)
    assert a.tobytes() == b.tobytes()
    default = render_procedural_field(img, {k: v for k, v in cfg.items() if not k.startswith("field_trap")})
    off = render_procedural_field(img, dict(cfg, field_trap_mix=0))
    assert default.tobytes() == off.tobytes() != a.tobytes()


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_all_shapes_render_finite_and_rotation_closes(shape):
    x = np.linspace(-1.5, 1.5, 38)
    u, v = np.meshgrid(x, x)
    opts = dict(shape=shape, radius=.35, center=(.3, -.18), detail="bands")
    a = julia_escape_field(u, v, trap=OrbitTrap(**opts, rotation=-1))
    b = julia_escape_field(u, v, trap=OrbitTrap(**opts, rotation=1))
    assert np.isfinite(a).all() and 0 <= a.min() < a.max() <= 1
    np.testing.assert_array_equal(a, b)


def test_native_motion_and_beat_track_independently_drive_trap(project):
    p = configured(project, dict(field_type="julia", field_output="color", field_scale=[70, 70],
        field_trap_shape="circle", field_julia_iterations=38, field_choreography=dict(tracks=[
            dict(property="field_trap_radius", period_beats=2, keyframes=[[0, .2], [.5, .61], [1, .2]])])),
        [dict(node="f", property="field_trap_center.x", axis="x", range=[-.65, .65],
              motion=dict(kind="named", pattern="sway"))])
    with closing(Compositor(p)) as comp:
        contexts = [comp.context(f) for f in (0, 15, 30, 60)]
        values = [comp.effect_graph_controls.values(c, comp.effect_graph) for c in contexts]
        assert [v[("f", "field_trap_radius")] for v in values] == pytest.approx([.2, .405, .61, .2])
        assert len({v[("f", "field_trap_center.x")] for v in values}) > 1
        images = {c.frame: comp.frame(c.frame, apply_quality=False)[0].tobytes() for c in contexts}
        for n in reversed(images):
            assert comp.frame(n, apply_quality=False)[0].tobytes() == images[n]


def test_work_budget_counts_orbit_samples_before_render_and_keeps_default_path():
    base = dict(field_type="julia", field_julia_iterations=512)
    trap = dict(base, field_trap_shape="spiral")
    assert field_work_units((1000, 1000), base) < 1_000_000_000 < field_work_units((1000, 1000), trap)
    assert field_work_units((1000, 1000), dict(trap, field_trap_mix=0)) == field_work_units((1000, 1000), base)
    with pytest.raises(ValueError, match="work budget"):
        render_procedural_field(Image.new("RGBA", (1000, 1000)), trap)


def test_unsupported_geometry_and_bad_controls_fail_before_render():
    with pytest.raises(ValueError, match="planar"):
        field_capabilities(dict(field_type="menger_sponge", field_trap_shape="circle"))
    with pytest.raises(ValueError, match="rotation"):
        OrbitTrap(rotation=3)
    with pytest.raises(ValueError, match="shape"):
        OrbitTrap(shape="unknown")
    manifest = field_capabilities(dict(field_type="halley", field_trap_shape="cross"))
    assert manifest["fractal"]["orbit_traps"] and manifest["controls"]["field_trap_rotation"]["animatable"]
