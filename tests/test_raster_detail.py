"""Native cutoff, generated virtual detail and the RasterMoves API boundary."""

from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.effect_graph import EffectGraph
from framerudiments.fractal_camera import render_viewport_camera
from framerudiments.raster_detail import RasterMovesSession, validate_detail
from test_bitmap_camera import make_pyramid
from test_effect_graph_fields_project import project

__all__ = ["project"]


def spec(kind="viewport_camera", **extra):
    return dict(
        nodes=[
            dict(id="frame", type="source"),
            dict(id="cam", type=kind, inputs=["frame"], rastermoves_zoom=dict(tile_size=64), **extra),
        ],
        output="cam",
    )


@pytest.fixture
def pixels():
    rng = np.random.default_rng(42)
    return Image.fromarray(rng.integers(60, 255, (96, 128, 4), dtype=np.uint8))


def change(image):
    # Fixture only: proves inheritance and distinct output, not neural quality.
    px = np.array(image.resize((image.width * 2, image.height * 2), Image.Resampling.NEAREST))
    px[..., 0] = px[..., 0] // 2 + 120
    return Image.fromarray(px)


@pytest.fixture
def fake(monkeypatch):
    calls = []

    def run(self, image, source_mask):
        calls.append(image.size)
        self.generated_tiles += 1
        return change(image)

    monkeypatch.setattr(RasterMovesSession, "tile", run)
    return calls


@pytest.mark.parametrize("zoom", [0.8, 1])
def test_no_model_call_and_exact_ordinary_output_at_or_below_native(pixels, monkeypatch, zoom):
    def fail(*a, **kw):
        pytest.fail("RasterMoves initialized before its cutoff")

    monkeypatch.setattr(RasterMovesSession, "_initialize", fail)
    graph = EffectGraph(spec(field_camera_zoom=zoom))
    out = graph.render({"frame": pixels})
    expected = render_viewport_camera(pixels, {"field_camera_zoom": zoom})[0]
    assert out.tobytes() == expected.tobytes()
    assert not graph.rastermoves_reports()


def test_recursive_tiles_seek_and_exact_source_changes(pixels, fake):
    g = EffectGraph(spec())

    def at(z):
        return g.render({"frame": pixels}, parameter_values={("cam", "field_camera_zoom"): z})

    first = at(1.25)
    after_first = len(fake)
    deep = at(16)
    deep_count = len(fake)
    assert 0 < after_first < deep_count
    assert deep.tobytes() != first.tobytes()
    assert at(16).tobytes() == deep.tobytes() and len(fake) == deep_count
    assert at(1.25).tobytes() == first.tobytes()
    changed = Image.new("RGBA", pixels.size, (12, 200, 33, 255))
    other = g.render({"frame": changed}, parameter_values={("cam", "field_camera_zoom"): 16})
    assert other.tobytes() != deep.tobytes() and len(fake) > deep_count
    assert g.rastermoves_reports()["cam"]["generated_tiles"] == len(fake)
    g.close()
    assert g.rastermoves_reports() == {}


def test_native_to_generated_is_continuous_over_cutoff_and_level_boundary(pixels, fake):
    g = EffectGraph(spec())

    def out(z):
        return g.render({"frame": pixels}, parameter_values={("cam", "field_camera_zoom"): z})

    a = np.asarray(out(1).convert("RGBa"), dtype=np.int16)
    b = np.asarray(out(1.000001).convert("RGBa"), dtype=np.int16)
    assert np.max(np.abs(a - b)) <= 2
    a = np.asarray(out(2).convert("RGBa"), dtype=np.int16)
    b = np.asarray(out(2.00000001).convert("RGBa"), dtype=np.int16)
    assert np.max(np.abs(a - b)) <= 4


def test_bitmap_waits_for_real_highest_tiles(tmp_path, fake):
    asset, source, _ = make_pyramid(tmp_path, size=(257, 193))
    g = EffectGraph(spec("bitmap_camera", bitmap_manifest=asset.name), asset_base=tmp_path)
    im = Image.new("RGBA", (64, 64))
    threshold = source.native_zoom(im.size)
    for z in (1, 2, threshold):
        result = g.render({"frame": im}, parameter_values={("cam", "field_camera_zoom"): z})
        assert result.tobytes() == source.render(im.size, {"field_camera_zoom": z}).tobytes()
        assert not fake
    g.render({"frame": im}, parameter_values={("cam", "field_camera_zoom"): threshold * 1.6})
    assert fake


def test_corner_pan_and_alpha_lineage_stays_original(pixels, fake):
    row = spec(field_camera_zoom=4, field_camera_pan=[0.5, 0.5])
    row["nodes"].append(
        dict(
            id="key",
            type="chroma_key",
            inputs=["cam"],
            key_color="#0000ff",
            alpha_source="original",
            tolerance=0,
            softness=0,
        )
    )
    row["output"] = "key"
    out = EffectGraph(row).render({"frame": pixels})
    assert out.getpixel((127, 95))[3] == 0
    assert out.getchannel("A").getbbox() is not None


def test_timeline_and_parameter_override_can_pass_old_zoom_ceiling(fake):
    row = spec(
        field_camera_timeline=dict(
            clock="output_seconds", keyframes=[dict(at=0, zoom=1), dict(at=2, zoom=2**26)]
        )
    )
    graph = EffectGraph(row)
    frame = Image.new("RGBA", (32, 32), "#122444")
    ctx = SimpleNamespace(output_seconds=2)
    config = graph._resolved_configs(context=ctx)["cam"]
    assert config["field_camera_zoom"] == 2**26
    assert graph.control_descriptors("cam")["field_camera_zoom"]["range"][1] == 2**40
    override = graph.render({"frame": frame}, context=ctx, parameter_values={("cam", "field_camera_zoom"): 2})
    assert override.size == frame.size
    assert fake


def test_native_settings_and_refiner_options_pass_through(tmp_path, monkeypatch):
    pytest.importorskip("rastermoves")
    import rastermoves.pipeline
    import rastermoves.refinement.api

    events = {}

    class Up:
        last_report = None

        def __init__(self, **opts):
            events["session"] = opts

        def load(self):
            return SimpleNamespace(scale=4)

        def upscale_image(self, im, **opts):
            events["upscale"] = opts
            return change(im)

        def close(self):
            events["upclose"] = True

    class Refiner:
        last_report = {"test": True}

        def refine_image(self, im, *, protect_mask=None):
            events["mask"] = protect_mask
            return im

        def close(self):
            events["refclose"] = True

    def factory(opts):
        events["refiner"] = opts
        return Refiner()

    monkeypatch.setattr(rastermoves.pipeline, "Upscaler", Up)
    monkeypatch.setattr(rastermoves.refinement.api, "config_refiner", factory)
    (tmp_path / "model.onnx").write_bytes(b"controlled model stub")
    Image.new("L", (64, 64), 100).save(tmp_path / "protected.png")
    engine = RasterMovesSession(
        dict(
            session=dict(
                model="foo",
                model_file="model.onnx",
                native_scale=4,
                backend="onnx",
                device="cpu",
                precision="fp32",
                model_dirs=["plugins"],
                strict_checksums=True,
            ),
            upscale=dict(
                tile=0, overlap=4, tile_pad=2, alpha="model", max_output_mp=20, force_tiling=True, width=96
            ),
            refinement=dict(
                refiner="sdxl-tile",
                device="cpu",
                precision="fp32",
                offload="none",
                scheduler="euler",
                vae_tiling=False,
                protect_mask="protected.png",
                options=dict(
                    prompt="rocks",
                    negative_prompt="blur",
                    seed=17,
                    strength=0.41,
                    steps=21,
                    guidance=4,
                    control_scale=0.7,
                    blend=0.5,
                    tile=128,
                    overlap=16,
                    color_match=True,
                    mask_feather=3,
                    max_output_mp=30,
                ),
            ),
            model_sha256=sha256((tmp_path / "model.onnx").read_bytes()).hexdigest(),
        ),
        tmp_path,
    )
    result = engine.tile(Image.new("RGBA", (32, 32)), lambda size, mask: mask.resize(size))
    assert result.size == (64, 64) and events["session"]["offline"] is True
    assert events["session"]["model_file"] == str(tmp_path / "model.onnx")
    assert events["session"]["model_dirs"] == [str(tmp_path / "plugins")]
    assert events["upscale"]["width"] == 96 and "scale" not in events["upscale"]
    assert events["upscale"]["alpha"] == "model"
    assert events["refiner"]["options"]["seed"] == 17 and events["refiner"]["scheduler"] == "euler"
    assert events["mask"].getpixel((0, 0)) == 100 and events["upclose"]
    engine.close()


def test_asset_hash_plugin_gate_and_inert_config(tmp_path, monkeypatch):
    pytest.importorskip("rastermoves")
    monkeypatch.delenv("FRAMERUDIMENTS_TRUST_RASTERMOVES_PLUGINS", raising=False)
    bad = RasterMovesSession({"session": {"external_plugins": True}}, tmp_path)
    with pytest.raises(ValueError, match="TRUST_RASTERMOVES"):
        bad.tile(Image.new("RGBA", (32, 32)))
    with pytest.raises(ValueError):
        validate_detail({"upscale": {"scale": 1}})
    with pytest.raises(ValueError):
        validate_detail({"upscale": {"scale": 2, "width": 96}})
    with pytest.raises(ValueError):
        validate_detail({"session": {"launch_command": "ignored entry"}})


def test_regular_compositor_path_closes_its_optional_graph(project, fake):
    data = dict(project.data)
    data["effect_graph"] = spec(field_camera_zoom=3)
    p = Project(data, project.base)
    with closing(Compositor(p)) as comp:
        image = comp.frame(0, apply_quality=False)[0]
        assert image.size == (p.width, p.height) and fake
    assert not comp.effect_graph.rastermoves_reports()


@pytest.mark.live_raster_weights
def test_real_onnx_detail_when_a_native_model_is_supplied(pixels):
    model = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not model:
        pytest.skip("optional real-model runtime smoke")
    pytest.importorskip("onnxruntime")
    cfg = spec(field_camera_zoom=3)
    cfg["nodes"][1]["rastermoves_zoom"].update(
        session=dict(
            model="4x-SPANkendata",
            model_file=str(Path(model).resolve()),
            device="cpu",
            backend="onnx",
            strict_checksums=True,
        ),
        upscale=dict(tile=0),
    )
    with closing(EffectGraph(cfg)) as g:
        actual = g.render({"frame": pixels})
        assert actual.size == pixels.size
        assert g.rastermoves_reports()["cam"]["upscale"]["publisher_verified"]
        assert g.rastermoves_reports()["cam"]["upscale"]["device"] == "cpu"


def test_missing_generated_coverage_fails_without_treating_alpha_as_missing(monkeypatch):
    from framerudiments.raster_detail import DetailPyramid

    source = Image.new("RGBA", (32, 32))
    stack = DetailPyramid(source, dict(tile_size=64, seam_blend=0), None, {}, "coverage-test")
    monkeypatch.setattr(stack, "cached", lambda *_: (Image.new("RGBA", (63, 64)), (0, 0)))
    with pytest.raises(ValueError, match="coverage incomplete at depth 1"):
        stack.read_region(1, (0, 0, 64, 64))
    monkeypatch.setattr(stack, "cached", lambda *_: (Image.new("RGBA", (64, 64)), (0, 0)))
    assert stack.read_region(1, (0, 0, 64, 64)).getbbox() is None
    with pytest.raises(ValueError, match="outside the depth-1 pixel grid"):
        stack.read_region(1, (-1, 0, 64, 64))
