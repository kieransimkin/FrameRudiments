import hashlib
import json

import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_ai_plugins import COMPONENTS, NATIVE, CUTOUTS, component_name, component_rows

BASE = {"matte_channel": "alpha", "native_expand": 1, "native_feather": 1.2}
OUTLINE = {"native_outline_width": 5, "native_outline_color": "#11ff99", "native_outline_strength": 1}
CONTROLS = {name: dict(BASE) for name in NATIVE}
CONTROLS["Cover_RemoveBG"].update(OUTLINE)
CONTROLS["Human_Border"].update(OUTLINE)
CONTROLS["Human_Noise"]["native_grain_amount"] = .8
CONTROLS["HumanSegmentationCaptureBlur"]["native_background_blur"] = .9
CONTROLS["HumanSegSequenceFrame"]["native_layer_opacity"] = {
    "background": 1, "behind-subject": .4, "subject": 1, "foreground": .1}


@pytest.mark.parametrize("rel", COMPONENTS)
def test_ai_component(tmp_path, monkeypatch, rel):
    folder = tmp_path / "AiEffect"
    name = component_name(rel)
    guid, _ = COMPONENTS[rel]
    f = folder / rel
    f.parent.mkdir(parents=True)
    raw = json.dumps({"GUID": guid, "PARAMS": []}).encode()
    f.write_bytes(raw)
    monkeypatch.setitem(COMPONENTS, rel, (guid, hashlib.sha256(raw).hexdigest()))
    rows = list(component_rows(folder, tmp_path))
    assert len(rows) == 1
    row = rows[0]
    report = annotate_native_comparisons({"entries": rows})
    assert row["output_parity"] == "unverified"

    def graph(controls=CONTROLS.get(name), source_matte=True):
        return catalog_preview_graph(report, row["key"], install_root=tmp_path,
                                     source_matte=source_matte, visual_controls=controls)

    if name not in NATIVE:
        assert row["native_status"] == "reference-required"
        with pytest.raises(ValueError):
            graph()
        return
    a = Image.new("RGBA", (128, 96), (40, 60, 80, 255))
    ImageDraw.Draw(a).rectangle((20, 15, 80, 70), fill=(160, 70, 40, 255))
    mask = Image.new("RGBA", a.size)
    ImageDraw.Draw(mask).rectangle((20, 25, 65, 65), fill="white")
    out = EffectGraph(graph()).render({"a": a, "source-matte": mask,
        "background": Image.new("RGBA", a.size, "blue"), "behind-subject": Image.new("RGBA", a.size, "green"),
        "foreground": Image.new("RGBA", a.size, "yellow")})
    assert out.size == a.size and out.tobytes() != a.tobytes(), name
    if name in CUTOUTS:
        assert out.getpixel((0, 0))[3] == 0
        assert out.getpixel((40, 40))[3] == 255
    with pytest.raises(ValueError, match="Explicit"):
        graph(source_matte=False)
    with pytest.raises(ValueError, match="Explicit"):
        graph({})
    f.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="changed"):
        graph()
