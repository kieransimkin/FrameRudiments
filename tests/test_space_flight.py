"""Survey flight geometry, asset pins and native control clocks."""

from contextlib import closing
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from framerudiments import Compositor, Project
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_gpu import GPUUnsupported
from framerudiments.io import write_json
from framerudiments.space_flight import SpaceSurvey, SpaceTimeline, comoving_pc, perspective, sky_directions
from test_effect_graph_fields_project import project
from test_music_motion import record

__all__ = ["project"]


def ref(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def fixture(base, **overrides):
    Image.new("RGBA", (32, 16), (222, 99, 21, 255)).save(base / "atlas.png")
    Image.new("RGBA", (128, 128), (32, 23, 78, 255)).save(base / "plate.png")
    rows = [
        dict(
            id="near",
            source="stars",
            ra=0,
            dec=0,
            kind="parallax",
            distance_pc=20,
            colour="#aacfff",
            diameter_arcsec=20,
        ),
        dict(
            id="galaxy",
            source="spec",
            ra=0.15,
            dec=0.00,
            kind="specz",
            redshift=1.0,
            rect=[0, 0, 20, 15],
            diameter_arcsec=50,
        ),
        dict(
            id="photo",
            source="spec",
            ra=359.80,
            dec=0.0,
            kind="photoz",
            redshift=1.4,
            colour="#ffffff",
            diameter_arcsec=40,
        ),
    ]
    p = base / "survey.json"
    data = dict(
        schema="framerudiments.space-survey.v1",
        center=[0, 0],
        sources={"stars": "synthetic stellar", "spec": "synthetic galaxy"},
        plate=dict(asset=ref(base / "plate.png"), fov=1),
        atlas=ref(base / "atlas.png"),
        objects=rows,
    )
    data.update(overrides)
    write_json(p, data)
    return ref(p)


def graph(ref_, **args):
    return dict(
        nodes=[
            dict(id="frame", type="source"),
            dict(id="space", type="space_flight", inputs=["frame"], space_survey=ref_, **args),
        ],
        output="space",
    )


def test_cosmological_distance_is_near_hubble_at_low_z_and_monotone():
    z = np.asarray([0.0001, 0.1, 0.5, 1, 3, 7, 14, 20])
    d = comoving_pc(z)
    assert d[0] == pytest.approx(299792.458e6 * 0.0001 / 67.4, rel=4e-5)
    assert d[3] == pytest.approx(3.401e9, rel=0.001)
    assert np.all(np.diff(d) > 0)
    with pytest.raises(ValueError, match="redshift"):
        comoving_pc([0])


def test_icrs_ra_wrap_direction_poles_and_tangent_projection():
    vectors = sky_directions([0.1, 359.9, 0], [0, 0, 0.1], (0, 0))
    x, y, z, _ = perspective(vectors, (100, 100), {})
    assert x[0] < 50 < x[1]
    assert y[2] < 50
    assert np.all(z > 0)
    assert np.allclose(sky_directions([13.0], [90.0], (13, 90)), [[0, 0, 1]])


def test_translation_displaces_near_objects_more_and_yaw_rotates_camera(tmp_path):
    survey = SpaceSurvey(fixture(tmp_path), base=tmp_path)
    assert survey.distances_pc[0] == 20
    assert survey.distances_pc[1] > 3e9
    x, _, _, _ = perspective(survey.points, (300, 300), {})
    moved, _, _, _ = perspective(survey.points, (300, 300), {"space_x": 0.0001})
    assert 0 < x[1] - moved[1] < x[0] - moved[0]
    rolled_x, rolled_y, _, _ = perspective(survey.points, (300, 300), {"space_roll": 90})
    assert rolled_x[1] == pytest.approx(150)
    assert rolled_y[1] == pytest.approx(x[1])


def test_photo_redshifts_are_opt_in_and_opaque_photo_has_no_duplicates(tmp_path):
    s = SpaceSurvey(fixture(tmp_path), base=tmp_path)
    assert s.render((128, 128), {"space_plate": 1}).getpixel((64, 64)) == (32, 23, 78, 255)
    normal = s.render((128, 128), {})
    photo = s.render((128, 128), {"space_photo_redshifts": True})
    assert photo.tobytes() != normal.tobytes()
    assert normal.getpixel((89, 64))[3] == 0 < photo.getpixel((89, 64))[3]
    assert s.render((128, 128), {"space_z": 1e4, "space_photo_redshifts": True}).getbbox() is None


def test_pinned_atlas_is_verified(tmp_path):
    pins = fixture(tmp_path)
    (tmp_path / "atlas.png").write_bytes(b"wrong")
    with pytest.raises(ValueError, match="SHA-256"):
        SpaceSurvey(pins, base=tmp_path)


def test_space_timeline_decouples_playback_clock_and_geometric_fov():
    tl = SpaceTimeline(
        {
            "space_timeline": dict(
                clock="source_beat",
                mode="ping_pong",
                easing="linear",
                keyframes=[dict(at=0, space_x=0, space_fov=1), dict(at=2, space_x=10, space_fov=4)],
            )
        }
    )
    expected = {"space_x": 5, "space_fov": 2}
    for t in (1, 3):
        assert tl.values(SimpleNamespace(source_beat=t, output_seconds=0)) == expected


def test_graph_plan_native_controls_and_seek(tmp_path):
    s = fixture(tmp_path)
    g = EffectGraph(
        graph(
            s,
            space_timeline=dict(
                keyframes=[dict(at=0, space_plate=1), dict(at=1, space_plate=0, space_z=0.004)]
            ),
        ),
        asset_base=tmp_path,
    )
    frame = {"frame": Image.new("RGBA", (128, 128))}

    def render(t):
        return g.render(frame, context=SimpleNamespace(output_seconds=t))

    a, b = render(0), render(0.75)
    assert a.tobytes() != b.tobytes() and a.tobytes() == render(0).tobytes()
    mod = g.render(
        frame, context=SimpleNamespace(output_seconds=1), parameter_values={("space", "space_x"): 0.002}
    )
    assert mod.tobytes() != render(1).tobytes()
    assert g.control_descriptors("space")["space_z"]["units"] == "render_units"
    assert g.backend_plan({"frame": (128, 128)})["nodes"]["space"]["alpha_owner"] == "space"
    with pytest.raises(GPUUnsupported, match="space_flight"):
        g.render(frame, gpu_strict=True)


def test_compositor_reads_pins_and_overlays_analysis_and_named_motion(project):
    s = fixture(project.base)
    peak = record(project.base)
    data = dict(project.data)
    data["effect_graph"] = graph(
        s,
        space_timeline=dict(
            clock="output_seconds",
            easing="linear",
            keyframes=[dict(at=0, space_fov=1), dict(at=1, space_fov=4)],
        ),
    )
    data["effect_graph_controls"] = [
        dict(
            node="space",
            property="space_fov",
            axis="level",
            range=[1, 1.2],
            combine="multiply",
            motion=dict(kind="analysis", file=peak, axes=["peak"], interpolate=False),
        ),
        dict(
            node="space",
            property="space_x",
            axis="x",
            range=[-0.001, 0.001],
            motion=dict(kind="named", pattern="sway"),
        ),
    ]
    p = Project(data, project.base)
    assert {"atlas.png", "plate.png", "survey.json"} <= {
        r["path"].rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for r in p.inputs
    }
    with closing(Compositor(p)) as comp:
        samples = [comp.effect_graph_controls.values(comp.context(f), comp.effect_graph) for f in (0, 15, 30)]
        assert samples[2][("space", "space_fov")] == pytest.approx(2.4)
        assert len({k[("space", "space_x")] for k in samples}) > 1
        images = [comp.frame(f, apply_quality=False)[0].tobytes() for f in (0, 15, 30)]
        assert len(set(images)) == 3
        assert comp.frame(0, apply_quality=False)[0].tobytes() == images[0]


def test_unresolved_points_move_subpixel_without_losing_total_light():
    from framerudiments.space_flight import _unresolved

    colour = np.array([[250, 125, 60]], dtype=np.uint8)
    outputs = []
    for x in (4.55, 4.85, 5.15):
        canvas = Image.new("RGBA", (8, 8))
        _unresolved(canvas, np.array([x]), np.array([4.72]), colour, np.array([0.9]))
        mat = np.asarray(canvas).astype(float)
        outputs.append(mat)
        assert mat[..., 3].sum() == pytest.approx(0.9 * 255, abs=2)
    assert not np.array_equal(outputs[0], outputs[1])
    assert outputs[0][..., 3][:, 5].sum() < outputs[2][..., 3][:, 5].sum()


def test_close_catalog_galaxy_uses_the_real_atlas_colour(tmp_path):
    s = SpaceSurvey(fixture(tmp_path), base=tmp_path)
    target = s.points[1]
    frame = s.render(
        (128, 128),
        {
            "space_x": float(target[0]),
            "space_y": float(target[1]),
            "space_z": float(target[2] - 0.5),
            "space_fov": 1.5,
        },
    )
    r, g, b, a = frame.getpixel((64, 64))
    assert r > g > b and a > 0
