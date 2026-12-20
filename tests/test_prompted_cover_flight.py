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
