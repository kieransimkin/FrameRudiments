"""The standard prompted example must use the same native camera path throughout."""

from contextlib import closing
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "prompted-cover-flight"


@pytest.fixture
def recipe():
    return json.loads((EXAMPLE / "flight.json").read_text(encoding="utf-8-sig"))


def test_prompted_flight_uses_parent_depths_without_regional_fades(recipe, monkeypatch):
    seen_prompts = set()

    def generate(engine, parent, config, settings, mask, coordinates, **kwargs):
        engine.generated_tiles += 1
        prompt = settings["structure_prompt"]
        seen_prompts.add(prompt)
        return Image.new("RGBA", (parent.width * 2, parent.height * 2), (20, 30 + len(prompt) % 80, 90, 255))

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", generate)
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    spec = mod["graph_spec"](recipe["camera"], recipe["rastermoves"])
    source = Image.new("RGBA", (64, 64), "#a35c18")
    with closing(EffectGraph(spec)) as graph:

        def at(t):
            return graph.render({"cover": source}, context=SimpleNamespace(output_seconds=t))

        for key in recipe["camera"]["keyframes"]:
            view = at(key["at"])
            assert view.getchannel("A").getextrema() == (255, 255)
            if key["zoom"] == 1:
                assert view.tobytes() == source.tobytes()
            if key["zoom"] == 8:
                report = graph.rastermoves_reports()["flight"]
                assert report["strategy"] == "timeline"
                assert set(report["timeline_depth_coverage"]) == {1, 2, 3}
        assert len(seen_prompts) == 3


def test_prompted_flight_rejects_single_patch_reveal(recipe):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    with pytest.raises(ValueError, match="scale-based"):
        mod["graph_spec"](recipe["camera"], dict(recipe["rastermoves"], lod_region_pixels=100))


def test_preflight_failure_reaches_dependent_job_without_partial_file(recipe, tmp_path, monkeypatch):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    source = tmp_path / "source.png"
    Image.new("RGB", (64, 64), "#a35c18").save(source)
    output = tmp_path / "flight.mp4"

    def missing(_):
        raise RuntimeError("Missing SciPy")

    monkeypatch.setitem(mod["render"].__globals__, "preflight", missing)
    with pytest.raises(RuntimeError, match="Missing SciPy"):
        mod["render"](source, recipe, output, size=64, fps=24)
    with pytest.raises(RuntimeError, match="failed during preflight: Missing SciPy"):
        mod["wait_for_render"](output)
    assert not output.exists()
    assert not (tmp_path / "flight.working.mp4").exists()


def test_dependent_job_times_out_instead_of_accepting_partial(tmp_path):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    output = tmp_path / "flight.mp4"
    (tmp_path / "flight.working.mp4").write_bytes(b"incomplete")
    mod["write_status"](output, "running", "generating")
    with pytest.raises(TimeoutError, match="last stage: generating"):
        mod["wait_for_render"](output, timeout=0.02, interval=0.005)


def test_rejected_tile_is_a_terminal_failure_not_a_success(recipe, tmp_path, monkeypatch):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    output = tmp_path / "flight.mp4"

    def reject(*args, status, **kwargs):
        status["stage"] = "generating"
        raise RuntimeError("Safety checker flagged a tile")

    monkeypatch.setitem(mod["render"].__globals__, "_render", reject)
    with pytest.raises(RuntimeError, match="flagged a tile"):
        mod["render"](tmp_path / "source.png", recipe, output, size=64, fps=24)
    with pytest.raises(RuntimeError, match="failed during generating: Safety checker"):
        mod["wait_for_render"](output)
    assert not output.exists()


def test_consumer_gets_only_verified_output(tmp_path):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    output = tmp_path / "flight.mp4"
    mod["write_status"](output, "complete", "verified")
    with pytest.raises(RuntimeError, match="output is missing"):
        mod["wait_for_render"](output)
    output.write_bytes(b"verified fixture")
    assert mod["wait_for_render"](output) == output


def test_generation_contract_blocks_silent_recipe_substitution(recipe, tmp_path, monkeypatch):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    recipe["generation_contract"] = {
        "geometry": "registered_layers",
        "detail_control": "prompt_conditioning_at_fixed_denoise",
        "tile_core_pixels": [1536, 1536],
    }
    output = tmp_path / "flight.mp4"

    def should_not_run(_):
        pytest.fail("incompatible generation must stop before backend startup")

    monkeypatch.setitem(mod["render"].__globals__, "preflight", should_not_run)
    with pytest.raises(ValueError, match="Incompatible generation recipe"):
        mod["render"](tmp_path / "unused.png", recipe, output, size=64, fps=24)
    with pytest.raises(RuntimeError, match="prompt_conditioning_at_fixed_denoise"):
        mod["wait_for_render"](output)
    assert not (tmp_path / "flight.working.mp4").exists()


def test_generation_contract_checks_actual_tile_pixels(recipe):
    mod = runpy.run_path(str(EXAMPLE / "render.py"))
    spec = mod["graph_spec"](recipe["camera"], recipe["rastermoves"])
    pixels = recipe["rastermoves"]["tile_size"]
    assert mod["verify_generation_contract"](recipe, spec)["tile_core_pixels"] == [pixels, pixels]
    spec["nodes"][1]["rastermoves_zoom"]["tile_size"] = pixels // 2
    with pytest.raises(ValueError, match="tile_core_pixels"):
        mod["verify_generation_contract"](recipe, spec)
