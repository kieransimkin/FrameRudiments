"""Seed precision, deterministic cache behavior, renderer-side spatial streams."""

from contextlib import closing
from dataclasses import dataclass
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Project
from framerudiments.compositor import Compositor
from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import RasterMovesSession, lock_structure, spatial_seed
from framerudiments.raster_detail_controls import MAX_SEED, PREFIX, RasterDetailTimeline
from test_effect_graph_fields_project import project
from test_music_motion import record
from test_raster_detail_motion import graph

__all__ = ["project"]


def test_both_seed_keyframe_tracks_preserve_full_native_integer_precision():
    p = dict(upscale=dict(seed=MAX_SEED - 4), refinement=dict(refiner="sd15-tile", options=dict(seed=0)))
    p["timeline"] = dict(
        clock="output_seconds",
        keyframes=[
            dict(at=0, set={"upscale.seed": MAX_SEED - 4, "refinement.options.seed": MAX_SEED - 5}),
            dict(at=2, set={"upscale.seed": MAX_SEED, "refinement.options.seed": MAX_SEED - 1}),
        ],
    )
    t = RasterDetailTimeline(p)
    assert t.values(SimpleNamespace(output_seconds=1)) == {
        PREFIX + "upscale.seed": MAX_SEED - 2,
        PREFIX + "refinement.options.seed": MAX_SEED - 3,
    }
    g = EffectGraph(graph(p))
    out = g._resolved_configs(context=SimpleNamespace(output_seconds=2))["cam"]["rastermoves_zoom"]
    assert out["upscale"]["seed"] == MAX_SEED and out["refinement"]["options"]["seed"] == MAX_SEED - 1
    assert g.control_descriptors("cam")[PREFIX + "upscale.seed"]["range"] == [0, MAX_SEED]


def test_small_peak_seed_offset_is_not_lost_against_large_keyframe(project):
    opts = dict(
        upscale=dict(seed=MAX_SEED - 9),
        refinement=dict(refiner="sd15-tile", options=dict(seed=MAX_SEED - 30)),
        timeline=dict(
            clock="output_seconds",
            keyframes=[
                dict(at=0, set={"refinement.options.seed": MAX_SEED - 11}),
                dict(at=1, set={"refinement.options.seed": MAX_SEED - 9}),
            ],
        ),
    )
    peak = record(project.base)
    data = dict(project.data)
    data["effect_graph"] = graph(opts, zoom=1)
    data["effect_graph_controls"] = [
        dict(
            node="cam",
            property=PREFIX + "upscale.seed",
            axis="level",
            range=[0, 3],
            combine="add",
            motion=dict(kind="analysis", file=peak, axes=["peak"], interpolate=False),
        ),
        dict(
            node="cam",
            property=PREFIX + "refinement.options.seed",
            axis="x",
            range=[1, 2],
            combine="add",
            motion=dict(kind="named", pattern="sway"),
        ),
    ]
    with closing(Compositor(Project(data, project.base))) as c:
        context = c.context(30)
        values = c.effect_graph_controls.values(context, c.effect_graph)
        assert values[("cam", PREFIX + "upscale.seed")] == MAX_SEED - 6
        assert values[("cam", PREFIX + "refinement.options.seed")] in (MAX_SEED - 9, MAX_SEED - 8)
        c.frame(30, apply_quality=False)
        assert c.effect_graph.rastermoves_reports() == {}


def test_structure_lock_retains_source_colour_generated_high_frequency_and_alpha():
    baseline = Image.new("RGBA", (48, 48), (70, 85, 100, 220))
    grid = np.indices((48, 48)).sum(axis=0) % 2
    arr = np.zeros((48, 48, 4), dtype=np.uint8)
    arr[..., :3] = np.asarray([115, 120, 130]) + grid[..., None] * 40
    arr[..., 3] = 220
    generated = Image.fromarray(arr)
    locked = np.asarray(lock_structure(generated, baseline, 1, 5))
    mean = locked[8:40, 8:40, :3].mean(axis=(0, 1))
    assert tuple(mean) == pytest.approx((70, 85, 100), abs=2)
    assert locked[17, 17, 0] + 25 < locked[17, 18, 0]
    assert np.all(locked[..., 3] == 220)


def test_setting_structure_lock_does_not_invoke_model_at_native_size(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("called RasterMoves at the native cutoff")

    monkeypatch.setattr(RasterMovesSession, "tile", fail)
    src = Image.new("RGBA", (24, 24), "green")
    g = EffectGraph(graph(dict(structure_lock=1, structure_radius=7, upscale=dict(seed=5)), zoom=1))
    assert g.render({"frame": src}).tobytes() == src.tobytes()


def test_spatial_scope_namespaces_stages_and_crops_without_frame_order():
    a = spatial_seed(MAX_SEED, "upscale", 2, 5, 4)
    assert a == spatial_seed(MAX_SEED, "upscale", 2, 5, 4)
    assert (
        len(
            {
                a,
                spatial_seed(MAX_SEED, "upscale", 3, 5, 4),
                spatial_seed(MAX_SEED, "upscale", 2, 5, 5),
                spatial_seed(MAX_SEED, "refinement", 2, 5, 4),
            }
        )
        == 4
    )
    assert 0 <= a <= MAX_SEED


def test_spatial_seeding_passed_to_actual_model_slots_and_refiner_root_is_restored(monkeypatch):
    pytest.importorskip("rastermoves")
    import rastermoves.pipeline
    import rastermoves.refinement.api

    @dataclass(frozen=True)
    class Options:
        seed: int

    used = []

    class Upscaler:
        last_report = None

        def __init__(self, **kwargs):
            pass

        def load(self):
            return SimpleNamespace(scale=2)

        def upscale_image(self, img, *, seed=None, **kwargs):
            used.append(("up", seed))
            return img.resize((img.width * 2, img.height * 2))

        def close(self):
            pass

    class Refiner:
        last_report = None

        def __init__(self, opts):
            self.options = Options(**opts["options"])

        def refine_image(self, img, *, protect_mask=None):
            used.append(("refinement", self.options.seed))
            return img

        def close(self):
            pass

    monkeypatch.setattr(rastermoves.pipeline, "Upscaler", Upscaler)
    monkeypatch.setattr(rastermoves.refinement.api, "config_refiner", Refiner)
    rt = RasterMovesSession(
        dict(
            seed_scope="spatial",
            residency="resident",
            upscale=dict(seed=123),
            refinement=dict(refiner="sd15-tile", options=dict(seed=45)),
        ),
        None,
    )
    xy = (2, 3, 5)
    rt.tile(Image.new("RGBA", (8, 8)), coordinates=xy)
    assert used == [
        ("up", spatial_seed(123, "upscale", *xy)),
        ("refinement", spatial_seed(45, "refinement", *xy)),
    ]
    assert rt.refiner.options.seed == 45
    rt.close()


@pytest.mark.live_raster_weights
def test_real_deterministic_model_seed_modulation_does_not_rebuild_stack():
    model = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not model:
        pytest.skip("optional real-model smoke")
    import inspect
    from rastermoves.pipeline import Upscaler

    if "seed" not in inspect.signature(Upscaler.upscale_image).parameters:
        pytest.skip("requires the paired RasterMoves seed API")
    cfg = dict(
        tile_size=64,
        session=dict(
            model="4x-SPANkendata",
            model_file=str(Path(model).resolve()),
            backend="onnx",
            device="cpu",
            strict_checksums=True,
        ),
    )
    img = Image.new("RGBA", (64, 64), "#33668f")
    with closing(EffectGraph(graph(cfg))) as g:
        a = g.render({"frame": img}, parameter_values={("cam", PREFIX + "upscale.seed"): MAX_SEED})
        report = g.rastermoves_reports()["cam"]
        b = g.render({"frame": img}, parameter_values={("cam", PREFIX + "upscale.seed"): MAX_SEED - 1})
        out = g.rastermoves_reports()["cam"]
    assert a.tobytes() == b.tobytes()
    assert report["upscale"]["upscale_seed_behavior"] == "not-applicable"
    assert out["requested_upscale_seed"] == MAX_SEED - 1
    assert out["model_calls"] == 0 and out["reused_tiles"] > 0


def test_music_seed_can_address_the_entire_unsigned_63_bit_range(project):
    data = dict(project.data)
    data["effect_graph"] = graph({}, zoom=1)
    data["effect_graph_controls"] = [
        dict(
            node="cam",
            property=PREFIX + "upscale.seed",
            axis="level",
            range=[0, MAX_SEED],
            motion=dict(kind="analysis", file=record(project.base), axes=["peak"], interpolate=False),
        )
    ]
    with closing(Compositor(Project(data, project.base))) as c:
        before = c.effect_graph_controls.values(c.context(0), c.effect_graph)
        at_peak = c.effect_graph_controls.values(c.context(30), c.effect_graph)
        assert before[("cam", PREFIX + "upscale.seed")] == 0
        assert at_peak[("cam", PREFIX + "upscale.seed")] == MAX_SEED


def test_stochastic_profile_separates_seeds_and_reuses_on_reverse_seek(monkeypatch):
    def render(self, image, source_mask, *, coordinates=None):
        self.generated_tiles += 1
        root = self.config["upscale"]["seed"]
        seed = spatial_seed(root, "upscale", *coordinates)
        px = np.random.default_rng(seed).integers(
            0, 256, (image.height * 2, image.width * 2, 3), dtype=np.uint8
        )
        return Image.fromarray(px).convert("RGBA")

    monkeypatch.setattr(RasterMovesSession, "tile", render)
    spec = graph(
        dict(
            seed_scope="spatial",
            session=dict(external_plugins=True, backend="custom"),
            tile_size=64,
            upscale=dict(seed=7),
        )
    )
    src = {"frame": Image.new("RGBA", (48, 48), "#567890")}
    with closing(EffectGraph(spec)) as g:
        a = g.render(src)
        changed = {("cam", PREFIX + "upscale.seed"): 8}
        b = g.render(src, parameter_values=changed)
        assert a.tobytes() != b.tobytes()
        assert b.tobytes() == g.render(src, parameter_values=changed).tobytes()
        assert a.tobytes() == g.render(src).tobytes()
        assert g.rastermoves_reports()["cam"]["model_calls"] == 0
