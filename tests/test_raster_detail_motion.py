"""Music/timeline-driven RasterMoves settings and content-addressed stacks."""

from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments import Compositor, Project
from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import RasterMovesSession, _stack_identity
from framerudiments.raster_detail_controls import PREFIX, PROFILE, RasterDetailTimeline
from test_effect_graph_fields_project import project
from test_music_motion import record

__all__ = ["project"]


def graph(detail, *, zoom=3):
    return dict(
        nodes=[
            dict(id="frame", type="source"),
            dict(
                id="cam",
                type="viewport_camera",
                inputs=["frame"],
                field_camera_zoom=zoom,
                rastermoves_zoom={"strategy": "tiled", **detail},
            ),
        ],
        output="cam",
    )


@pytest.fixture
def engine(monkeypatch):
    calls = []

    def go(self, image, source_mask):
        config = deepcopy(self.config)
        calls.append(config)
        self.generated_tiles += 1
        color = (
            150 if config.get("session", {}).get("model") == "special" else 50,
            round(config.get("upscale", {}).get("scale", 2) * 25),
            20,
            215,
        )
        return Image.new("RGBA", (image.width * 2, image.height * 2), color)

    monkeypatch.setattr(RasterMovesSession, "tile", go)
    return calls


def sample(out, beat):
    return out.render(
        {"frame": Image.new("RGBA", (64, 64), (10, 22, 30, 255))},
        context=SimpleNamespace(beat=beat, output_seconds=beat),
    )


def test_native_no_model_any_profile_or_timeline(engine):
    opts = dict(
        profiles=dict(alt=dict(session=dict(model="special"))),
        timeline=dict(
            keyframes=[
                dict(at=0, set={"upscale.scale": 2}),
                dict(at=1, set={"profile": "alt", "upscale.scale": 4}),
            ]
        ),
    )
    g = EffectGraph(graph(opts, zoom=1))
    a, b = sample(g, 0), sample(g, 1)
    assert a.tobytes() == b.tobytes()
    assert not engine and not g.rastermoves_reports()


def test_seek_restores_stack_without_regenerating_other_roots(engine):
    authored = dict(
        tile_size=64,
        timeline=dict(
            clock="output_seconds",
            keyframes=[
                dict(at=0, set={"upscale.scale": 2}),
                dict(at=1, set={"upscale.scale": 3}),
                dict(at=2, set={"upscale.scale": 2}),
            ],
        ),
    )
    spec = graph(authored)
    original = deepcopy(spec)
    g = EffectGraph(spec)
    a = sample(g, 0)
    report_a = g.rastermoves_reports()["cam"]
    b = sample(g, 1)
    report_b = g.rastermoves_reports()["cam"]
    count = len(engine)
    again = sample(g, 2)
    report_again = g.rastermoves_reports()["cam"]
    assert a.tobytes() != b.tobytes()
    assert a.tobytes() == again.tobytes() and len(engine) == count
    assert report_a["stack_sha256"] == report_again["stack_sha256"] != report_b["stack_sha256"]
    assert report_again["reused_tiles"] > 0 and report_again["model_calls"] == 0
    assert g.nodes["cam"].config == original["nodes"][1]
    with closing(EffectGraph(spec)) as cold:
        assert sample(cold, 2).tobytes() == a.tobytes()
        assert sample(cold, 1).tobytes() == b.tobytes()


def test_empty_and_explicit_native_defaults_share_stack():
    assert _stack_identity({}) == _stack_identity(
        dict(upscale=dict(scale=2.0, tile=256, record_report=True), mix=1, cache_tiles=128, lod_blend=0.3)
    )
    assert _stack_identity({}) != _stack_identity(dict(upscale=dict(scale=2.000001)))
    assert _stack_identity({}) != _stack_identity(dict(refinement=dict(refiner="sd15-tile")))


def test_timeline_sparse_sample_rotation_discrete_and_quantization():
    c = dict(
        profiles={"hard": {}},
        quantize={"mix": 0.25},
        timeline=dict(
            clock="source_beat",
            mode="ping_pong",
            keyframes=[
                dict(at=0, set={"mix": 0}),
                dict(at=1, set={"profile": "hard"}),
                dict(at=2, set={"mix": 1}),
            ],
        ),
    )
    timeline = RasterDetailTimeline(c)
    x = timeline.values(SimpleNamespace(source_beat=0.9))
    assert x[PREFIX + "mix"] == pytest.approx(0.45) and PROFILE not in x
    assert timeline.values(SimpleNamespace(source_beat=2.5))[PROFILE] == "hard"
    g = EffectGraph(graph(c))
    effective = g._resolved_configs(context=SimpleNamespace(source_beat=0.9))["cam"]["rastermoves_zoom"]
    assert effective["mix"] == 0.5


def test_profile_and_parameter_controls_use_selected_model_before_combining(project, engine):
    p = dict(project.data)
    p["effect_graph"] = graph(
        dict(
            profiles={"special": dict(session=dict(model="special"), upscale=dict(scale=3))},
            upscale=dict(scale=2.2),
            timeline=dict(
                clock="output_seconds", keyframes=[dict(at=0, set={"mix": 0.2}), dict(at=1, set={"mix": 0.6})]
            ),
        )
    )
    peak = record(project.base)
    p["effect_graph_controls"] = [
        dict(
            node="cam",
            property=PREFIX + "upscale.scale",
            axis="x",
            range=[0.09, 0.11],
            combine="add",
            motion=dict(kind="named", pattern="sway"),
        ),
        dict(
            node="cam",
            property=PROFILE,
            axis="level",
            choices=["base", "special"],
            motion=dict(kind="analysis", file=peak, axes=["peak"], interpolate=False),
        ),
        dict(
            node="cam",
            property=PREFIX + "mix",
            axis="level",
            range=[0.5, 1],
            combine="multiply",
            motion=dict(kind="analysis", file=peak, axes=["peak"], interpolate=False),
        ),
    ]
    with closing(Compositor(Project(p, project.base))) as c:
        g = c.effect_graph
        vals0 = c.effect_graph_controls.values(c.context(0), g)
        vals1 = c.effect_graph_controls.values(c.context(30), g)
        assert vals0[detail_pair("upscale.scale")] == pytest.approx(2.3, abs=0.011)
        assert vals1[detail_pair("upscale.scale")] == pytest.approx(3.1, abs=0.011)
        assert vals1[detail_pair("mix")] == pytest.approx(0.4)
        f0 = c.frame(0, apply_quality=False)[0].tobytes()
        n = len(engine)
        f1 = c.frame(30, apply_quality=False)[0].tobytes()
        assert f0 != f1 and engine[n:][-1]["session"]["model"] == "special"
        n = len(engine)
        assert f0 == c.frame(0, apply_quality=False)[0].tobytes() and len(engine) == n


def detail_pair(path):
    return "cam", PREFIX + path


def test_static_edit_preserves_profiles_timeline_and_native_choices():
    opts = dict(
        profiles={"warm": dict(refinement=dict(refiner="sdxl-tile", options=dict(steps=40)))},
        timeline=dict(keyframes=[dict(at=0, set={"mix": 1}), dict(at=2, set={"mix": 0.3})]),
    )
    g = EffectGraph(graph(opts))
    descriptors = g.control_descriptors("cam")
    assert descriptors[PROFILE]["choices"] == ["base", "warm"]
    assert not descriptors[PREFIX + "refinement.options.steps"]["active"]
    edited = g.apply_control_values(
        {detail_pair("refinement.options.steps"): 21.8, detail_pair("profile"): "warm"}
    )
    resulting = edited.nodes["cam"].config["rastermoves_zoom"]
    assert resulting["timeline"] == opts["timeline"]
    assert resulting["profiles"]["warm"]["refinement"]["options"]["steps"] == 22
    assert g.nodes["cam"].config["rastermoves_zoom"] == {"strategy": "tiled", **opts}


def test_profile_identity_does_not_leak_stacks_on_native_seek(engine):
    g = EffectGraph(graph(dict(cache_tiles=9)))
    source = {"frame": Image.new("RGBA", (60, 60), "teal")}
    for mix in (0.1, 0.2, 0.3):
        g.render(source, parameter_values={detail_pair("mix"): mix})
    assert g.rastermoves_reports()["cam"]["cached_tiles"] <= 9
    calls = len(engine)
    g.render(source, parameter_values={("cam", "field_camera_zoom"): 1, detail_pair("mix"): 0.8})
    assert len(engine) == calls
    assert g.rastermoves_reports()["cam"]["native"]


@pytest.mark.parametrize(
    "keys",
    [
        [{"at": 0, "set": {"session.device": "cuda"}}, {"at": 1, "set": {"mix": 1}}],
        [{"at": 0, "set": {"mix": 2}}, {"at": 1, "set": {"mix": 1}}],
        [{"at": 0, "set": {"mix": 0}}, {"at": 0, "set": {"mix": 1}}],
    ],
)
def test_invalid_rastermoves_timeline_rejected_before_render(keys):
    with pytest.raises(ValueError):
        EffectGraph(graph({"timeline": {"keyframes": keys}}))


def test_runtime_reuses_native_sessions_when_only_options_change(monkeypatch, tmp_path):
    pytest.importorskip("rastermoves")
    import rastermoves.pipeline
    import rastermoves.refinement.api
    from rastermoves.refinement.specs import BUILTINS, RefineOptions

    built = []

    class Up:
        last_report = None

        def __init__(self, **kwargs):
            built.append("up")

        def load(self):
            return SimpleNamespace(scale=4)

        def upscale_image(self, im, **kwargs):
            return im.resize((im.width * 2, im.height * 2))

        def close(self):
            pass

    class Refine:
        spec = BUILTINS["sd15-tile"]
        last_report = None

        def __init__(self, config):
            self.options = RefineOptions(**config["options"])
            built.append("refiner")

        def refine_image(self, image, **kwargs):
            assert self.options.steps > 0
            return image

        def close(self):
            pass

    monkeypatch.setattr(rastermoves.pipeline, "Upscaler", Up)
    monkeypatch.setattr(rastermoves.refinement.api, "config_refiner", Refine)
    config = dict(
        residency="resident", refinement=dict(refiner="sd15-tile", options=dict(strength=0.3, steps=10))
    )
    rt = RasterMovesSession(config, tmp_path)
    img = Image.new("RGBA", (12, 12))
    rt.tile(img)
    rt.configure(
        dict(
            config,
            upscale=dict(scale=3),
            refinement=dict(refiner="sd15-tile", options=dict(strength=0.5, steps=20)),
        )
    )
    rt.tile(img)
    assert rt.refiner.options.strength == 0.5 and rt.refiner.options.steps == 20
    assert built == ["refiner", "up"]
    rt.close()
