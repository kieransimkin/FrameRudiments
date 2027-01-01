from contextlib import closing
from types import SimpleNamespace
import pytest
from PIL import Image
from framerudiments import Project, Compositor, optics
from framerudiments.effect_graph import EffectGraph
from test_effect_graph_fields_project import project
from test_music_motion import record
from test_temporal_fx_m11 import fx

__all__ = ["project"]


def spec(mode, **kwargs):
    if mode == "cube_strip":
        kwargs.setdefault("optic_size", 0)
    if mode in ("path_trim_stroke", "path_texture_stamps"):
        kwargs.setdefault("optic_path_spec",{"points":[[.1,.5],[.9,.5]],"closed":False})
    if mode=="path_fill_polygon":
        kwargs.setdefault("optic_path_spec",{"points":[[.1,.2],[.9,.2],[.5,.8]],"closed":True})
    if mode=="point_lattice":
        kwargs.setdefault("optic_lattice_spec",{"counts":[3,3,2],"extents":[3,3,3],"camera":{},"color":"cyan"})
    if mode=="depth_path_stroke":
        kwargs.setdefault("optic_world_path_spec",{"points":[[-2,0,0],[2,0,0]],"camera":{},"near":1,"far":40})
    return dict(
        nodes=[
            dict(id="background", type="source"),
            dict(
                id="lens",
                type="optical",
                inputs=["background"] * (3 if mode=="masked_mix" else 2 if mode in ("cube_strip","history_shutter","stereo_anaglyph","stereo_side_by_side","depth_path_stroke") else 1),
                optic=mode,
                **kwargs,
            ),
        ],
        output="lens",
    )


@pytest.mark.parametrize("mode", sorted(optics.MODES))
def test_optic(mode):
    g = EffectGraph(spec(mode))
    im = Image.effect_mandelbrot((96, 64), (-2, -1, 1, 1), 32).convert("RGBA")
    src = {"background": im}
    assert g.render(src, parameter_values={("lens", "optic_mix"): 0}) == im
    assert g.render(src).size == im.size
    assert set(g.control_descriptors("lens")) == optics.targets(mode)
    for name in optics.targets(mode):
        g.render(src, parameter_values={("lens", name): g.base_control_value("lens", name)})


@pytest.mark.parametrize("style", sorted(optics.JOINS))
def test_join(style):
    g = EffectGraph(
        dict(
            nodes=[dict(id=i, type="source") for i in "ab"]
            + [dict(id="join", type="transition", inputs=["a", "b"], transition_style=style)],
            output="join",
        )
    )
    src = {i: Image.new("RGBA", (32, 24), colour) for i, colour in zip("ab", ["red", "blue"])}

    def frame(p):
        return g.render(src, parameter_values={("join", "progress"): p})

    assert frame(0) == src["a"] and frame(1) == src["b"]
    assert frame(0.4) not in src.values()


def test_motion(project):
    data = dict(project.data)
    data["effect_graph"] = spec("directional", optic_keys={"optic_angle": [[0, 0], [1, 820]]})
    data["effect_graph_controls"] = [
        dict(
            node="lens",
            property="optic_amount",
            axis="level",
            range=[0, 1],
            motion=dict(kind="analysis", file=record(project.base), axes=["peak"], interpolate=False),
        ),
        dict(
            node="lens",
            property="optic_mix",
            axis="x",
            range=[0, 1],
            motion=dict(kind="named", pattern="sway"),
        ),
    ]
    with closing(Compositor(Project(data, project.base))) as comp:
        samples = [comp.effect_graph_controls.values(comp.context(i), comp.effect_graph) for i in (0, 15, 30)]
        for name in ("optic_mix", "optic_amount", "optic_angle"):
            assert len({s["lens", name] for s in samples}) > 1
        comp.frame(15, apply_quality=False)
    g = EffectGraph(data["effect_graph"])
    assert g._resolved_configs(context=SimpleNamespace(output_seconds=0.5))["lens"]["optic_angle"] == 410


def test_speed():
    owner = fx(dict(time_remap=dict(output_end=10, rate_keys=[[0, 2], [10, 0]])))
    assert owner._position(5) == 7.5
    assert owner._position(10) == 10
    with pytest.raises(ValueError):
        fx(dict(time_remap=dict(output_end=10, rate_keys=[[0, 2], [0, 0]])))


def test_colour_distance_reveals_similar_regions_first():
    from framerudiments.optical_studio import join

    left = Image.new("RGBA", (2, 1), "black")
    right = Image.new("RGBA", (2, 1), "white")
    right.putpixel((0, 0), (100, 100, 100, 255))
    frame = join(left, right, "colour_distance", 0.5)
    assert frame.getpixel((0, 0))[0] / 100 > frame.getpixel((1, 0))[0] / 255


@pytest.mark.parametrize("mode", sorted(optics.optical_studio.MODES))
def test_extended_seek_and_amount(mode):
    graph = EffectGraph(spec(mode, optic_keys={"optic_amount": [[0, 0], [1, 1]]}))
    im = Image.effect_mandelbrot((93, 63), (-2, -1, 1, 1), 32).convert("RGBA")

    def frame(t):
        return graph.render({"background": im}, context=SimpleNamespace(output_seconds=t))

    assert frame(0) == im
    middle = frame(0.37)
    frame(0.8)
    assert middle == frame(0.37)


def test_depth_plate_and_outline():
    im = Image.new("RGBA", (41, 31), "red")
    spec2 = spec("depth_haze", optic_amount=1, optic_size=1)
    spec2["nodes"].insert(1, dict(id="depth", type="source"))
    spec2["nodes"][-1]["inputs"].append("depth")
    graph = EffectGraph(spec2)

    def frame(d):
        return graph.render({"background": im, "depth": Image.new("RGBA", im.size, d)})

    assert frame("white") == im and frame("black") != im
    plate = Image.new("RGBA", im.size)
    plate.paste(im.crop((0, 0, 10, 10)), (12, 12))
    result = EffectGraph(spec("neon_outline")).render({"background": plate})
    assert result.getpixel((11, 15))[3] > 0
    assert result.getpixel((0, 0))[3] == 0


def test_cube_strip_interpolates_rgb_and_preserves_alpha():
    spec2 = spec("cube_strip", optic_amount=1)
    spec2["nodes"].insert(1, dict(id="cube", type="source"))
    spec2["nodes"][-1]["inputs"] = ["background", "cube"]
    graph = EffectGraph(spec2)
    im = Image.new("RGBA", (4, 2), (40, 70, 175, 255))
    cube = Image.new("RGBA", im.size)
    cube.putdata([(b, g, r, 255) for g in (0, 255) for b in (0, 255) for r in (0, 255)])
    pixel = graph.render({"background": im, "cube": cube}).getpixel((0, 0))
    assert pixel == pytest.approx((175, 70, 40, 255), abs=1)


def test_plane_rotation_and_edge_on_view():
    plate = Image.new("RGBA", (64, 48), "white")
    graph = EffectGraph(spec("plane", optic_amount=1))

    def at(yaw):
        return graph.render({"background": plate}, parameter_values={("lens", "optic_yaw"): yaw})

    assert at(0) == plate
    assert at(90).getbbox() is None
    assert at(45).getbbox() != plate.getbbox()
