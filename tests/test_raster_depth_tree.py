"""Prompt/model keyframes fork from the existing depth, not from the cover."""

from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import RasterMovesSession, _stack_identity
from framerudiments.raster_depth_tree import DepthLineage
from test_raster_detail_motion import graph


KEYS = [
    {"at": 0, "zoom": 1},
    {"at": 1, "zoom": 2},
    {"at": 2, "zoom": 2},
    {"at": 3, "zoom": 4},
    {"at": 4, "zoom": 8},
    {"at": 5, "zoom": 4},
]
SOURCE = {"frame": Image.new("RGBA", (32, 32), (10, 15, 30, 255))}


def scene(strategy, *, tree=True):
    detail = {
        "strategy": strategy,
        "session": {"model": "first"},
        "refinement": {"refiner": "example", "options": {"prompt": "flame", "seed": 17}},
    }
    if tree:
        detail["depth_tree"] = {
            "clock": "output_seconds",
            "keyframes": [{"at": 1.5, "set": {
                "session": {"model": "second"},
                "refinement": {"options": {"prompt": "Celtic knot", "seed": 39, "steps": 12}},
            }}],
        }
    spec = graph(detail, zoom=1)
    spec["nodes"][1]["field_camera_timeline"] = {
        "clock": "output_seconds", "keyframes": deepcopy(KEYS),
    }
    return spec


def frame(graph, t):
    return graph.render(SOURCE, context=SimpleNamespace(output_seconds=t))


def test_fixed_key_preserves_showing_depth_and_feeds_unblended_child(monkeypatch):
    calls = []

    def generate(engine, parent, cfg, settings, mask, coordinates, *, gain):
        original = parent.getpixel((0, 0))[0]
        opts = cfg["refinement"]["options"]
        model = cfg["session"]["model"]
        assert model == engine.config["session"]["model"]
        calls.append((model, settings["detail_prompt"], opts["seed"], opts.get("steps"), original))
        return Image.new("RGBA", (parent.width * 2, parent.height * 2),
                         (original + (10 if model == "first" else 40), 15, 30, 255))

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", generate)
    with closing(EffectGraph(scene("exact"))) as g:
        before = frame(g, 1.25)
        assert before.tobytes() == frame(g, 1.5).tobytes() == frame(g, 2).tobytes()
        assert calls == [
            ("first", "flame", 17, None, 10),
            ("first", "flame", 17, None, 20),
            ("first", "flame", 17, None, 30),
            ("first", "flame", 17, None, 40),
            ("second", "Celtic knot", 39, 12, 30),
            ("second", "Celtic knot", 39, 12, 70),
        ]
        halfway = frame(g, 2.5)
        with closing(EffectGraph(scene("exact", tree=False))) as old:
            assert halfway.tobytes() != frame(old, 2.5).tobytes()
        deep = frame(g, 4)
        assert deep.getpixel((16, 16))[0] == 110
        # Pullback completes the same transition and a seek does not mutate the root.
        assert frame(g, 5).tobytes() == frame(g, 3).tobytes()
        assert frame(g, 1.25).tobytes() == before.tobytes()
        assert frame(g, 2.5).tobytes() == halfway.tobytes()
        with closing(EffectGraph(scene("exact"))) as fresh:
            assert frame(fresh, 4).tobytes() == deep.tobytes()
            assert frame(fresh, 1.5).tobytes() == before.tobytes()


@pytest.mark.parametrize("strategy", ["tiled", "timeline"])
def test_tiled_and_swept_pan_use_same_ancestor_after_key(monkeypatch, strategy):
    calls = []

    def generate(engine, parent, source_mask):
        value = parent.getpixel((0, 0))[0]
        model = engine.config["session"]["model"]
        opts = engine.config["refinement"]["options"]
        calls.append((model, opts["prompt"], opts["seed"], value))
        engine.generated_tiles += 1
        return Image.new("RGBA", (parent.width*2, parent.height*2),
                         (value + (10 if model == "first" else 40), 15, 30, 255))

    monkeypatch.setattr(RasterMovesSession, "tile", generate)
    spec = scene(strategy)
    if strategy == "timeline":
        spec["nodes"][1]["field_camera_timeline"]["keyframes"][-2]["center"] = [.6, .55]
    with closing(EffectGraph(spec)) as g:
        first = frame(g, 1.25)
        assert first.tobytes() == frame(g, 1.5).tobytes()
        assert calls == [("first", "flame", 17, 10)]
        after = frame(g, 4)
        assert after.getpixel((16, 16))[0] == 100
        assert calls == [
            ("first", "flame", 17, 10),
            ("second", "Celtic knot", 39, 20),
            ("second", "Celtic knot", 39, 60),
        ]
        assert frame(g, 1.25).tobytes() == first.tobytes()
        assert frame(g, 4).tobytes() == after.tobytes()
        assert len(calls) == 3
        with closing(EffectGraph(spec)) as fresh:
            assert frame(fresh, 4).tobytes() == after.tobytes()


def test_equal_settings_do_not_alias_across_different_ancestry():
    base = {"session": {"model": "base"}}
    first = {"session": {"model": "first"}}
    later = {"session": {"model": "later"}}
    chain = DepthLineage(base, [(2, 2, first), (4, 4, later)], lambda z: {2:1, 4:2}[z],
                         _stack_identity, start=1)
    shallow = DepthLineage(base, [(4, 4, later)], lambda z: 2, _stack_identity, start=1)
    assert chain.config(3) == shallow.config(3) == later
    assert chain.key(1) == shallow.key(1)
    assert chain.key(3) != shallow.key(3)


@pytest.mark.parametrize("strategy", ["exact", "tiled", "timeline"])
def test_key_replays_strength_rows_in_real_generation(monkeypatch, strategy):
    calls = []

    def generate(engine, parent, cfg, settings, mask, coordinates, *, gain):
        calls.append((settings["detail_prompt"], settings["structure_strength"], settings["detail_strength"]))
        return parent.resize((parent.width * 2, parent.height * 2))

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", generate)
    spec = scene(strategy)
    cfg = spec["nodes"][1]["rastermoves_zoom"]
    cfg.update(lod_generation="structure_detail", lod_structure_strength=.75,
               lod_depth_settings={"1": {"structure_strength": .05, "detail_strength": .2},
                                   "2": {"structure_strength": .15, "detail_strength": .4}})
    with closing(EffectGraph(spec)) as g:
        frame(g, 4)
        changed = [c[1:] for c in calls if c[0] == "Celtic knot"]
        assert changed == [(.05, .2), (.15, .4)]
        frame(g, 1.25)
        frame(g, 4)
        assert [c[1:] for c in calls if c[0] == "Celtic knot"] == changed


def test_nested_strength_restarts_preserve_absolute_overrides_and_versions():
    base = {"lod_depth_settings": {"1": {"seed": 42, "structure_prompt": "opening"},
                                   "9": {"detail_prompt": "ninth", "seed": 80}}}
    first = dict(base, refinement={"options": {"prompt": "new"}})
    second = dict(base, refinement={"options": {"prompt": "new", "steps": 8}})
    tree = DepthLineage(base, [(6, 9, first), (7, 9, deepcopy(first)), (8, 9, second)],
                        int, _stack_identity, start=0)
    assert len(tree.rows) == 2
    assert tree.settings(6) == tree.settings(6, 0)
    assert tree.key(6) == tree.key(6, 0)
    assert tree.settings(7)["seed"] == 2035
    assert tree.settings(7)["structure_prompt"] == "new"
    assert tree.settings(8)["detail_prompt"] == "ninth"
    assert tree.settings(8)["seed"] == 80
    assert [tree.settings(i)["structure_strength"] for i in (7, 8, 9, 10)] == [.05, .175, .05, .175]
    assert tree.settings(9, 1)["structure_strength"] == .30
    assert tree.settings(9, 0)["structure_strength"] == .55


def test_return_to_initial_model_at_same_root_does_not_reuse_full_strength_cache():
    tree = DepthLineage({}, [(6, 7, {"session": {"model": "other"}}), (6, 7, {})],
                        int, _stack_identity, start=0)
    assert tree.key(6) == tree.key(6, 0)
    assert tree.key(7) != tree.key(7, 0)
    assert tree.settings(7)["structure_strength"] == .05


@pytest.mark.parametrize("invalid,match", [
    ("clock", "same clock"),
    ("scale", "geometry"),
    ("duplicate", "strictly increase"),
    ("wrong_type", "must be text"),
    ("invalid_profile", "unknown RasterMoves detail profile"),
    ("no_camera", "needs field_camera_timeline"),
])
def test_reject_ambiguous_or_invalid_branches_at_graph_validation(invalid, match):
    spec = scene("exact")
    cam = spec["nodes"][1]
    detail = cam["rastermoves_zoom"]
    tree = detail["depth_tree"]
    values = tree["keyframes"][0]["set"]
    if invalid == "clock":
        tree["clock"] = "beat"
    elif invalid == "scale":
        values["upscale"] = {"scale": 4}
    elif invalid == "duplicate":
        tree["keyframes"].append(deepcopy(tree["keyframes"][0]))
    elif invalid == "wrong_type":
        values["refinement"]["options"]["prompt"] = 5
    elif invalid == "invalid_profile":
        detail["profile"] = "bogus"
    else:
        del cam["field_camera_timeline"]
    with pytest.raises(ValueError, match=match):
        EffectGraph(spec)


def test_prompt_strength_shorthand_targets_structure_only():
    from framerudiments.raster_depth_generation import depth_settings

    spec = scene("exact")
    detail = spec["nodes"][1]["rastermoves_zoom"]
    detail["lod_detail_strength"] = .5
    detail["lod_depth_settings"] = {"1": {"structure_strength": .05}}
    values = detail["depth_tree"]["keyframes"][0]["set"]
    values["prompt_strength"] = .9
    detail["refinement"]["options"]["prompt_strength"] = .4
    with closing(EffectGraph(spec)) as graph:
        active = graph.raster_depth_trees["cam"].at(SimpleNamespace(output_seconds=2))[0][2]
    assert detail["depth_tree"]["keyframes"][0]["set"]["prompt_strength"] == .9
    assert active["refinement"]["options"]["prompt_strength"] == .4
    assert depth_settings(active, 0)["structure_strength"] == .05
    assert depth_settings(active, 3)["structure_strength"] == .9
    assert depth_settings(active, 3)["detail_strength"] == .5
    values["lod_structure_strength"] = .7
    with pytest.raises(ValueError, match="Use either prompt_strength or lod_structure_strength"):
        EffectGraph(spec)
