import json

import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_timeline_plugins import COMPONENTS, NATIVE, component_rows

CONTROLS = {
    "Blend": {"native_mode": "over"},
    "Drop Shadow": {"native_offset": [7, 5], "native_blur": 3, "native_color": "#998822", "native_strength": .8},
    "Inner Shadow": {"native_offset": [7, 5], "native_blur": 3, "native_color": "#998822", "native_strength": .8},
}


@pytest.mark.parametrize("name", COMPONENTS)
def test_timeline_descriptor(tmp_path, name):
    folder = tmp_path / "Timeline"
    rel, guid, keys = COMPONENTS[name]
    f = folder / rel
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"GUID": guid, "PARAMS": [
        {"NAME": k, "TYPE": "string"} if k == "Profile" else
        {"NAME": k, "TYPE": "float", "DEFAULT": 50, "MIN": 0, "MAX": 100} for k in keys]}))
    rows = list(component_rows(folder, tmp_path))
    assert len(rows) == 1
    row = rows[0]
    report = annotate_native_comparisons({"entries": rows})
    assert row["output_parity"] == "unverified"

    def graph(controls=CONTROLS.get(name)):
        return catalog_preview_graph(report, row["key"], install_root=tmp_path, visual_controls=controls)

    if name not in NATIVE:
        assert row["native_status"] == "reference-required"
        with pytest.raises(ValueError):
            graph()
        return
    assert row["native_status"] == "requires-local-timeline-component-descriptor"
    a = Image.new("RGBA", (128, 96), (0, 0, 0, 0))
    ImageDraw.Draw(a).rectangle((20, 15, 80, 70), fill=(160, 70, 40, 255))
    ImageDraw.Draw(a).rectangle((25, 20, 40, 40), fill=(45, 90, 115, 255))
    b = Image.new("RGBA", a.size, (20, 200, 30, 100))
    out = EffectGraph(graph()).render({"a": a, "b": b})
    assert out.size == a.size and out.tobytes() != a.tobytes()
    if name == "Swap RB":
        assert out.getpixel((25, 20)) == (115, 90, 45, 255)
        assert out.getchannel("A").tobytes() == a.getchannel("A").tobytes()
    if name.startswith("Auto Enhance"):
        assert EffectGraph(graph({"amount": 0})).render({"a": a}).tobytes() == a.tobytes()
    if name in CONTROLS:
        with pytest.raises(ValueError, match="Explicit"):
            graph({})
    f.write_bytes(f.read_bytes() + b" ")
    with pytest.raises(ValueError, match="changed"):
        graph()


def test_swap_rb_preserves_hidden_rgb_and_partial_alpha():
    a = Image.new("RGBA", (3, 1))
    a.putdata([(10, 30, 90, 0), (50, 70, 210, 127), (90, 30, 10, 255)])
    graph = EffectGraph({"nodes": [{"id": "a", "type": "source"},
         {"id": "fx", "type": "optical", "inputs": ["a"], "optic": "swap_rb", "optic_amount": 1}], "output": "fx"})
    assert list(graph.render({"a": a}).getdata()) == [(90, 30, 10, 0), (210, 70, 50, 127), (10, 30, 90, 255)]
