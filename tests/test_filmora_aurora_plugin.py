import hashlib
import json

import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers import filmora_aurora_plugin as aurora
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph

STAGES = [
    {"kind": "color_correction", "controls": {"contrast": .4, "red_saturation": -.5}},
    {"kind": "color_wheels", "controls": {"wheels": {"gamma": {"exposure": .6}}}},
    {"kind": "sharpen", "controls": {"sharpness": .8}},
    {"kind": "vignette", "controls": {"amount": -.7, "size": .5, "softness": .4}},
    {"kind": "auto_levels", "controls": {"amount": .4}},
    {"kind": "tone_curves", "controls": {"curves": {"channels": {"red": {
        "knots": [[0, 0], [1, .7]], "first_controls": [[.3, .2]], "second_controls": [[.7, .5]]}}}}},
]


def test_aurora_ordered_graph(tmp_path, monkeypatch):
    folder = tmp_path / "Aurora"
    folder.mkdir()
    f = folder / "description.json"
    params = [{"name": "amount" if i in (10, 20) else f"control-{i}", "type": 3} for i in range(123)]
    raw = json.dumps({"type": "video_effect", "display_name": "Aurora", "unique_name": "video/effect/aurora",
                      "params": params}).encode()
    monkeypatch.setattr(aurora, "DIGEST", hashlib.sha256(raw).hexdigest())
    f.write_bytes(raw)
    rows = list(aurora.component_rows(folder, tmp_path))
    assert len(rows) == 1
    row = rows[0]
    assert [p["index"] for p in row["aurora_component_recipe"]["parameters"] if p["name"] == "amount"] == [10, 20]
    report = annotate_native_comparisons({"entries": rows})
    assert row["output_parity"] == "unverified"

    def graph(stages=STAGES):
        return catalog_preview_graph(report, row["key"], install_root=tmp_path, visual_controls={"native_stages": stages})

    a = Image.new("RGBA", (128, 96), (40, 60, 80, 255))
    ImageDraw.Draw(a).rectangle((20, 15, 80, 70), fill=(160, 70, 40, 255))
    spec = graph()
    assert [n["inputs"][0] for n in spec["nodes"][1:]] == ["a", "stage-1", "stage-2", "stage-3", "stage-4", "stage-5"]
    out = EffectGraph(spec).render({"a": a})
    reverse = EffectGraph(graph(list(reversed(STAGES)))).render({"a": a})
    assert out.tobytes() != reverse.tobytes() != a.tobytes()
    assert out.getchannel("A").tobytes() == a.getchannel("A").tobytes()
    with pytest.raises(ValueError, match="distinct"):
        graph([STAGES[0], STAGES[0]])
    with pytest.raises(ValueError, match="opaque"):
        graph([{"kind": "color_match", "controls": {}}])
    lut = tmp_path / "invert.cube"
    lut.write_text("LUT_3D_SIZE 2\n" + "".join(f"{1-r} {1-g} {1-b}\n"
                   for b in range(2) for g in range(2) for r in range(2)))
    lut_stage = {"kind": "pinned_lut", "controls": {
        "lut_asset": {"path": str(lut), "sha256": hashlib.sha256(lut.read_bytes()).hexdigest()},
        "lut_encoding": "cube-3d-red-fastest", "mix": 1}}
    inverted = EffectGraph(graph([lut_stage])).render({"a": a})
    assert inverted.getpixel((0, 0)) == (215, 195, 175, 255)
    lut.write_bytes(lut.read_bytes() + b" ")
    with pytest.raises(ValueError):
        graph([lut_stage])
    f.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="changed"):
        graph()
