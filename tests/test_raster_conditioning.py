"""Source-guided refinement contracts without downloading or loading model weights."""

import builtins
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments.ai_redetail import Redetail
from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_conditioning import source_controlnets
from framerudiments.raster_depth_generation import depth_settings, make_zoom_depth
from framerudiments.raster_detail import RasterMovesSession, _stack_identity, validate_detail
from framerudiments.raster_detail_controls import detail_descriptors


CANNY = {"model": "sd15-canny", "preprocessor": "canny", "scale": .7, "end": .85}
TILE = {"model": "sd15-tile", "scale": .4}


def model(*controls):
    return dict(residency="resident", refinement=dict(
        refiner="sd15-tile", options=dict(controlnets=list(controls), prompt="carving", seed=47,
                                          tile=128, overlap=16, strength=.5, steps=12)))


@pytest.fixture
def guided_runtime():
    specs = pytest.importorskip("rastermoves.refinement.specs")
    if "controlnets" not in specs.RefineOptions.__dataclass_fields__:
        pytest.skip("Source-guided integration requires RasterMoves 0.9.1+")
    return specs


@pytest.fixture
def native(guided_runtime, monkeypatch):
    """Keep the real public Refiner, preparing guides before a synthetic prediction."""
    import rastermoves.pipeline
    import rastermoves.refinement.api as api

    calls = SimpleNamespace(upscales=[], refinements=[])

    class Up:
        last_report = None

        def __init__(self, **kwargs):
            pass

        def load(self):
            return SimpleNamespace(scale=4)

        def upscale_image(self, image, **kwargs):
            calls.upscales.append(image.copy())
            output = image.resize(tuple(2 * n for n in image.size), Image.Resampling.LANCZOS)
            return output.point(lambda value: min(255, value + 7))

        def close(self):
            pass

    def predict(image, callback, options, *, tile, protection, control_images=()):
        calls.refinements.append(dict(image=image.copy(), controls=[im.copy() for im in control_images],
                                      options=options.to_dict()))
        return image.point(lambda value: min(255, value + 13)), {"tiles": 1}

    monkeypatch.setattr(rastermoves.pipeline, "Upscaler", Up)
    monkeypatch.setattr(api, "refine_tiles", predict)
    monkeypatch.setattr(api, "publish_bitmap", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "runtime_versions", lambda: {})
    return calls


def image(size=(48, 32)):
    y, x = np.indices(size[::-1])
    pixels = np.stack(((x * 13) % 210, (y * 19) % 210, ((x + y) * 7) % 210), axis=-1)
    return Image.fromarray(pixels.astype(np.uint8))


def test_catalogue_validation_does_not_import_inference_libraries(guided_runtime, monkeypatch):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.split(".")[0] in {"torch", "diffusers", "transformers"}:
            raise AssertionError(f"Validation attempted inference import: {name}")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    cfg = model(TILE, CANNY)
    saved = deepcopy(cfg)
    validate_detail(cfg)
    rows = source_controlnets(cfg["refinement"])
    assert [row["model"] for row in rows] == ["sd15-tile", "sd15-canny"]
    assert rows[1]["start"] == 0 and rows[1]["canny_low"] == 100
    assert rows[0]["preprocessor"] == "none" and cfg == saved


@pytest.mark.parametrize("controls,message", [
    (None, "ordered list"),
    ({"model": "sd15-canny"}, "ordered list"),
    (["sd15-canny"], "must be an object"),
    ([{"model": "sd15-depth"}], "explicit control image"),
    ([{"model": "sd15-openpose"}], "explicit control image"),
    ([{"model": "sd15-canny"}], "preprocessor=canny"),
    ([{"model": "sdxl-canny", "preprocessor": "canny"}], "selected base is sd15"),
    ([{"model": "missing"}], "listed ControlNet"),
    ([dict(CANNY, scale=float("nan"))], "finite number"),
    ([dict(CANNY, start=.9)], "timing"),
    ([dict(CANNY, canny_low=200, canny_high=100)], "thresholds"),
    ([dict(CANNY, enabled=True)], "Unknown"),
])
def test_invalid_or_semantic_guides_fail_before_inference(guided_runtime, controls, message):
    cfg = model()
    cfg["refinement"]["options"]["controlnets"] = controls
    with pytest.raises(ValueError, match=message):
        validate_detail(cfg)


def test_matching_sdxl_and_explicit_anyline_are_source_derived(guided_runtime):
    cfg = model({"model": "sdxl-tile"}, {"model": "sdxl-canny", "preprocessor": "canny"},
                {"model": "sdxl-scribble", "preprocessor": "canny"})
    cfg["refinement"]["refiner"] = "sdxl-tile"
    validate_detail(cfg)
    cfg["refinement"]["refiner"] = "custom-plugin"
    with pytest.raises(ValueError, match="sd15-tile or sdxl-tile"):
        validate_detail(cfg)


def test_optional_feature_has_an_actionable_old_runtime_guard(monkeypatch):
    original = builtins.__import__

    def old_runtime(name, *args, **kwargs):
        if name == "rastermoves.conditioning":
            raise ImportError("older optional package")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", old_runtime)
    validate_detail(model())
    validate_detail({})
    with pytest.raises(ValueError, match=r"RasterMoves 0\.9\.1.*upgrade"):
        validate_detail(model(CANNY))


def test_diffusion_catalogue_alone_does_not_claim_refiner_support(guided_runtime, monkeypatch):
    monkeypatch.setattr(guided_runtime, "RefineOptions", SimpleNamespace(__dataclass_fields__={}))
    with pytest.raises(ValueError, match="RefineOptions.controlnets"):
        validate_detail(model(CANNY))


def test_empty_list_keeps_legacy_refiner_arguments_and_stack_identity(monkeypatch, tmp_path):
    api = pytest.importorskip("rastermoves.refinement.api")
    seen = []

    class Legacy:
        last_report = None

        def refine_image(self, frame, *, protect_mask=None):
            return frame

        def close(self):
            pass

    def factory(config):
        assert "controlnets" not in config["options"]
        seen.append(config)
        return Legacy()

    monkeypatch.setattr(api, "config_refiner", factory)
    cfg = model()
    saved = deepcopy(cfg)
    legacy = deepcopy(cfg)
    del legacy["refinement"]["options"]["controlnets"]
    assert _stack_identity(cfg) == _stack_identity(legacy)
    with closing(RasterMovesSession(cfg, tmp_path)) as engine:
        original = image()
        assert engine.refine_stage(original, None) is original
    assert len(seen) == 1 and cfg == saved


def test_refiner_reuses_strength_settings_but_rebuilds_ordered_models(native, tmp_path):
    cfg = model(TILE, CANNY)
    with closing(RasterMovesSession(cfg, tmp_path)) as engine:
        engine.refine_stage(image(), None)
        first = engine.refiner
        changed = deepcopy(cfg)
        changed["refinement"]["options"]["controlnets"][1].update(scale=.2, start=.15, end=.7, canny_low=40)
        engine.configure(changed)
        engine.refine_stage(image(), None)
        assert engine.refiner is first
        assert native.refinements[-1]["options"]["controlnets"][1]["scale"] == .2
        changed["refinement"]["options"]["controlnets"].reverse()
        engine.configure(changed)
        engine.refine_stage(image(), None)
        assert engine.refiner is not first
        assert [row["model"] for row in native.refinements[-1]["options"]["controlnets"]] == [
            "sd15-canny", "sd15-tile"]
        second = engine.refiner
        engine.configure(model(CANNY))
        engine.refine_stage(image(), None)
        assert engine.refiner is not second


def test_all_guidance_values_separate_generated_stacks_and_defaults_canonicalize(guided_runtime):
    cfg = model(CANNY, TILE)
    canonical = deepcopy(cfg)
    canonical["refinement"]["options"]["controlnets"] = list(source_controlnets(cfg["refinement"]))
    assert _stack_identity(cfg) == _stack_identity(canonical)
    for field, value in [("scale", .2), ("start", .2), ("end", .95), ("canny_low", 20), ("canny_high", 240)]:
        changed = deepcopy(cfg)
        changed["refinement"]["options"]["controlnets"][0][field] = value
        assert _stack_identity(changed) != _stack_identity(cfg)
    canonical["refinement"]["options"]["controlnets"].reverse()
    assert _stack_identity(cfg) != _stack_identity(canonical)
    controls = detail_descriptors(cfg)
    assert not controls["rastermoves_zoom.refinement.options.control_scale"]["active"]
    assert detail_descriptors(model())["rastermoves_zoom.refinement.options.control_scale"]["active"]


@pytest.mark.parametrize("reimagine", [False, True])
def test_guides_follow_actual_structure_thumbnail_and_generated_detail(native, tmp_path, reimagine):
    from rastermoves.conditioning import ControlNetSelection, preprocess_control

    cfg = model(TILE, CANNY)
    cfg.update(lod_structure_strength=.4, lod_detail_strength=.6)
    parent = image((600, 9))
    with closing(RasterMovesSession(cfg, tmp_path)) as engine:
        result = make_zoom_depth(engine, parent, cfg, depth_settings(cfg, 0), None, None,
                                 gain=1.35, reimagine=reimagine)
        structure, detail = native.refinements
        expected = parent.resize(result.size, Image.Resampling.LANCZOS).point(lambda v: min(255, v + 7))
        if not reimagine:
            expected = parent.copy()
            expected.thumbnail((512, 512), Image.Resampling.LANCZOS)
        assert structure["image"].tobytes() == expected.tobytes()
        assert structure["image"].size == expected.size and detail["image"].size == result.size
        assert detail["image"].tobytes() != parent.resize(result.size).tobytes()
        for sample in native.refinements:
            assert sample["controls"][0].tobytes() == sample["image"].tobytes()
            canny = preprocess_control(sample["image"], ControlNetSelection(**CANNY))
            assert sample["controls"][1].tobytes() == canny.tobytes()
            assert sample["controls"][1].size == sample["image"].size
        # A later panned child inherits the cropped generated parent, not the cover.
        child = result.crop((117, 0, 417, 9))
        make_zoom_depth(engine, child, cfg, depth_settings(cfg, 1), None, None, gain=1.35)
        assert native.refinements[2]["image"].tobytes() == child.convert("RGB").tobytes()


def ai_config(reference="plate"):
    cfg = model(TILE, CANNY)
    cfg.update(lod_structure_strength=.4, lod_detail_strength=.6)
    return dict(ai_mode="reimagine", ai_reference=reference, ai_passes=2, ai_stability=0,
                ai_structure=1, ai_promote=0, ai_detail_seed=1842, rastermoves=cfg)


def context(frame):
    return SimpleNamespace(frame=frame, source_seconds=frame / 60, output_seconds=frame / 60)


def test_held_plate_detail_seed_refresh_guides_from_cached_untextured_shape(native, tmp_path):
    cfg = ai_config()
    source = image().convert("RGBA")
    with closing(Redetail(cfg, tmp_path)) as effect:
        first = effect.render(source, cfg, context(0))
        assert len(native.refinements) == 4
        changed = dict(cfg, ai_detail_seed=1842.5)
        current = Image.new("RGBA", source.size, "blue")
        later = effect.render(current, changed, context(1))
        assert len(native.refinements) == 5
        assert native.refinements[-1]["options"]["seed"] == 1842.5
        for a, b in zip(native.refinements[-2]["controls"], native.refinements[-1]["controls"], strict=True):
            assert a.tobytes() == b.tobytes()
        assert effect.report()["detail_refresh"] and effect.report()["reused_structure"]
        assert first.size == later.size == source.size
        assert later.getchannel("A").tobytes() == current.getchannel("A").tobytes()


@pytest.mark.parametrize("reference", ["frame", "plate"])
def test_changed_guidance_invalidates_cached_generation_even_across_bypass(native, tmp_path, reference):
    cfg = ai_config(reference)
    source = image().convert("RGBA")
    with closing(Redetail(cfg, tmp_path)) as effect:
        effect.render(source, cfg, context(0))
        effect.render(source, cfg, context(1))
        assert len(native.refinements) == 4
        changed = deepcopy(cfg)
        changed["rastermoves"]["refinement"]["options"]["controlnets"][1]["scale"] = .25
        effect.render(source, dict(changed, ai_mix=0), context(2))
        assert len(native.refinements) == 4
        current = source if reference == "frame" else Image.new("RGBA", source.size, "blue")
        effect.render(current, changed, context(3))
        assert len(native.refinements) == 8 and not effect.report().get("reused_structure", False)
        assert native.refinements[4]["controls"][0].tobytes() == native.refinements[0]["controls"][0].tobytes()
        assert all(row["options"]["controlnets"][1]["scale"] == .25 for row in native.refinements[4:])
        assert effect.report()["history"] == ("reconfigured" if reference == "plate" else "fresh")


def test_control_only_depth_branch_keeps_parent_and_restarts_strength_ramp(guided_runtime, monkeypatch):
    from test_raster_depth_tree import frame, scene

    spec = scene("exact")
    cfg = spec["nodes"][1]["rastermoves_zoom"]
    cfg["refinement"] = model(CANNY)["refinement"]
    cfg.update(lod_structure_strength=.75, lod_depth_settings={"1": {"structure_strength": .05},
                                                             "2": {"structure_strength": .15}})
    cfg["depth_tree"]["keyframes"][0]["set"] = {"refinement": {"options": {"controlnets": [TILE, CANNY]}}}
    calls = []

    def generate(engine, parent, config, settings, mask, coordinates, *, gain):
        selected = config["refinement"]["options"]["controlnets"]
        calls.append((len(selected), settings["structure_strength"]))
        return parent.resize(tuple(n * 2 for n in parent.size))

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", generate)
    with closing(EffectGraph(spec)) as graph:
        before = frame(graph, 1.25)
        assert before.tobytes() == frame(graph, 1.5).tobytes()
        frame(graph, 4)
        assert [strength for count, strength in calls if count == 2] == [.05, .15]
        count = len(calls)
        assert before.tobytes() == frame(graph, 1.25).tobytes()
        frame(graph, 4)
        assert len(calls) == count
