from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import _stack_identity
from test_raster_detail_motion import graph, project

__all__ = ["project"]


def conf():
    return dict(
        refinement=dict(refiner="sd15-tile", options=dict(prompt="fractal", prompt_to="knot", seed=10)),
        timeline=dict(clock="output_seconds", keyframes=[
            dict(at=0, set={"refinement.options.prompt_mix": 0, "refinement.options.prompt": "fractal"}),
            dict(at=2, set={"refinement.options.prompt_mix": 1}),
            dict(at=3, set={"refinement.options.prompt": "smoke", "refinement.options.prompt_to": "glass",
                            "refinement.options.prompt_mix": 0}),
        ]),
    )


def test_text_tracks_hold_and_prompt_mix_is_continuous_and_seekable():
    g = EffectGraph(graph(conf()))
    def at(t):
        c = SimpleNamespace(output_seconds=t)
        return g._resolved_configs(context=c)["cam"]["rastermoves_zoom"]["refinement"]["options"]
    assert at(1) == dict(prompt="fractal", prompt_to="knot", seed=10, prompt_mix=.5)
    assert at(2)["prompt"] == "fractal"
    assert at(3)["prompt"] == "smoke"
    assert at(3)["prompt_to"] == "glass"
    assert at(3)["prompt_mix"] == 0
    assert at(1)["prompt_mix"] == .5
    assert "rastermoves_zoom.refinement.options.prompt_mix" in g.control_descriptors("cam")


def test_stack_identity_depends_on_prompt_blend():
    a = conf()
    b = conf()
    a["refinement"]["options"]["prompt_mix"] = .25
    b["refinement"]["options"]["prompt_mix"] = .75
    assert _stack_identity(a) != _stack_identity(b)


def test_text_track_refuses_number():
    c = conf()
    c["timeline"]["keyframes"][0]["set"]["refinement.options.prompt"] = 12
    with pytest.raises(ValueError, match="must be text"):
        EffectGraph(graph(c))


def test_two_strengths_follow_independent_rudiment_and_peak_motion(project):
    from contextlib import closing

    from framerudiments import Compositor, Project
    from test_music_motion import record

    data = dict(project.data)
    opts = dict(refinement=dict(refiner="sd15-tile", options=dict(prompt="fractal", prompt_to="knot")),
                timeline=dict(clock="output_seconds", keyframes=[
                    dict(at=0, set={"refinement.options.prompt_mix": .2}),
                    dict(at=1, set={"refinement.options.prompt_mix": .6}),
                ]))
    data["effect_graph"] = graph(opts, zoom=1)
    prefix = "rastermoves_zoom.refinement.options."
    data["effect_graph_controls"] = [
        dict(node="cam", property=prefix + "prompt_strength", axis="x", range=[.04,.06],
             combine="add", motion=dict(kind="named", pattern="sway")),
        dict(node="cam", property=prefix + "prompt_to_strength", axis="level", range=[.1,.8],
             motion=dict(kind="analysis", file=record(project.base), axes=["peak"], interpolate=False)),
        dict(node="cam", property=prefix + "prompt_mix", axis="x", range=[.49,.51],
             combine="multiply", motion=dict(kind="named", pattern="sway")),
    ]
    with closing(Compositor(Project(data, project.base))) as c:
        g = c.effect_graph
        def get(n):
            ctx = c.context(n)
            values = c.effect_graph_controls.values(ctx, g)
            return g._resolved_configs(values, ctx)["cam"]["rastermoves_zoom"]["refinement"]["options"]
        before, during = get(0), get(30)
        assert before["prompt_mix"] == pytest.approx(.1, abs=.005)
        assert during["prompt_mix"] == pytest.approx(.2, abs=.005)
        assert before["prompt_strength"] == pytest.approx(.95, abs=.016)
        assert during["prompt_strength"] == pytest.approx(.85, abs=.016)
        assert before["prompt_to_strength"] == pytest.approx(.1, abs=.005)
        assert during["prompt_to_strength"] == pytest.approx(.8)
        assert get(0) == before
        source = {"frame": Image.new("RGBA", (32, 32), "plum")}
        def pixels(n):
            ctx = c.context(n)
            return g.render(source, context=ctx,
                            parameter_values=c.effect_graph_controls.values(ctx, g)).tobytes()
        assert pixels(0) == pixels(30)
        assert not g.rastermoves_reports()


def test_prompt_refinement_runs_on_every_generated_depth_and_feeds_children(monkeypatch):
    from contextlib import closing

    pytest.importorskip("rastermoves")
    import rastermoves.pipeline
    import rastermoves.refinement.api
    from rastermoves.refinement.specs import RefineOptions

    from framerudiments.raster_detail import RasterMovesSession

    trace = []
    current = []

    class Upscaler:
        last_report = None

        def __init__(self, **_):
            pass

        def load(self):
            return SimpleNamespace(scale=2)

        def upscale_image(self, img, **_):
            return img.resize((img.width * 2, img.height * 2))

        def close(self):
            pass

    class Refiner:
        def __init__(self, config):
            self.options = RefineOptions(**config["options"])
            self.last_report = None

        def refine_image(self, img, **_):
            c = img.getpixel((img.width // 2, img.height // 2))[0]
            trace.append((current[-1], c, self.options.prompt, self.options.prompt_to,
                          self.options.prompt_strength, self.options.prompt_to_strength))
            self.last_report = {"generative": True}
            return Image.new("RGBA", img.size, (c + 1, 29, 36, 255))

        def close(self):
            pass

    original_tile = RasterMovesSession.tile

    def witnessed(self, parent, source_mask=None, *, coordinates=None):
        current.append(coordinates[0])
        try:
            return original_tile(self, parent, source_mask, coordinates=coordinates)
        finally:
            current.pop()

    monkeypatch.setattr(rastermoves.pipeline, "Upscaler", Upscaler)
    monkeypatch.setattr(rastermoves.refinement.api, "config_refiner", Refiner)
    monkeypatch.setattr(RasterMovesSession, "tile", witnessed)
    opts = dict(tile_size=64, seed_scope="spatial", residency="resident",
                refinement=dict(refiner="sd15-tile", options=dict(prompt="fractal", prompt_to="knot",
                                prompt_strength=.5, prompt_to_strength=.25)))
    source = {"frame": Image.new("RGBA", (64, 64), (20, 29, 36, 255))}
    with closing(EffectGraph(graph(opts, zoom=8))) as g:
        g.render(source, parameter_values={("cam", "field_camera_zoom"): 1})
        assert not trace and not g.rastermoves_reports()
        g.render(source)
        counts = g.rastermoves_reports()["cam"]
        assert set(counts["new_refined_tiles_by_depth"]) == {1, 2, 3}
        assert counts["new_refined_tiles_by_depth"] == counts["new_tiles_by_depth"]
        assert counts["total_refined_tiles_by_depth"] == counts["new_refined_tiles_by_depth"]
        assert trace and all(row[1] == 19 + row[0] for row in trace)
        assert all(row[2:] == ("fractal", "knot", .5, .25) for row in trace)
        c = len(trace)
        g.render(source)
        assert len(trace) == c
        assert g.rastermoves_reports()["cam"]["new_refined_tiles_by_depth"] == {}
