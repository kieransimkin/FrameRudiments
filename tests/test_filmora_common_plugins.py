import hashlib
import json

import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_common_plugins import COMPONENTS, HUE_COMPONENTS, NATIVE, component_name, component_rows

HUE = {"knots": [[0, .75], [1, .75]], "first_controls": [[.3, .75]], "second_controls": [[.7, .75]]}
RGB = {"knots": [[0, 0], [1, .7]], "first_controls": [[.3, .2]], "second_controls": [[.7, .5]]}
CONTROLS = {
    "AlphaVideo": {"matte_channel": "alpha", "invert": False},
    "BrushShapeBlend": {"native_stops": [{"id": "start", "position": 0, "color": "#ff0000", "opacity": 1},
                                         {"id": "end", "position": 1, "color": "#00ff00", "opacity": 1}],
                        "native_angle": 30, "native_strength": .8},
    "ColorOverlay": {"native_color": "#00ff00", "native_strength": .8},
    "ColorWheel": {"native_wheels": {"gamma": {"exposure": .8}}},
    "HSL": {"native_hsl": {"red_saturation": -.8}},
    "PaperPaste": {"native_mode": "over", "native_opacity": .5},
    "pixelRotate": {"native_angle": 90},
    "rgbcurve": {"native_curves": {"channels": {"red": RGB}}},
    "Sharpen": {"native_sharpness": .9},
    **{k: {"native_curve": HUE, "native_offset": 0} for k in HUE_COMPONENTS},
}


@pytest.mark.parametrize("rel", COMPONENTS)
def test_common_descriptor(tmp_path, monkeypatch, rel):
    folder = tmp_path / "CommonFx"
    name = component_name(rel)
    guid, _ = COMPONENTS[rel]
    f = folder / rel
    f.parent.mkdir(parents=True)
    raw = json.dumps({"GUID": guid, "PARAMS": []}).encode()
    f.write_bytes(raw)
    # Fixture pins its own exact synthetic descriptor rather than spoof vendor bytes.
    monkeypatch.setitem(COMPONENTS, rel, (guid, hashlib.sha256(raw).hexdigest()))
    rows = list(component_rows(folder, tmp_path))
    assert len(rows) == 1
    row = rows[0]
    report = annotate_native_comparisons({"entries": rows})
    assert row["output_parity"] == "unverified"

    def graph(controls=CONTROLS.get(name)):
        return catalog_preview_graph(report, row["key"], install_root=tmp_path,
                                     source_matte=True, visual_controls=controls)

    if name not in NATIVE:
        assert row["native_status"] == "reference-required"
        with pytest.raises(ValueError):
            graph()
        return
    a = Image.new("RGBA", (128, 96), (40, 60, 80, 255))
    ImageDraw.Draw(a).rectangle((20, 15, 80, 70), fill=(160, 70, 40, 255))
    mask = Image.new("RGBA", a.size)
    ImageDraw.Draw(mask).rectangle((20, 25, 100, 65), fill="white")
    out = EffectGraph(graph()).render({"a": a, "paper": Image.new("RGBA", a.size, "yellow"), "source-matte": mask})
    assert out.size == a.size and out.tobytes() != a.tobytes(), name
    with pytest.raises(ValueError, match="Explicit"):
        graph({})
    f.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="changed"):
        graph()
