import json

import numpy as np
import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_backend_contract import gpu_requirements
from framerudiments.effect_graph_filter import filter_capabilities, render_filter, validate_filter
from framerudiments.project_importers.filmora_catalog import (
    _builtin_groups, annotate_native_comparisons, catalog_preview_graph,
)
from framerudiments.project_importers.filmora_catalog_nested import IDENTITIES


DEFAULTS = dict(fdog_n=1, fdog_sigma_e=1, fdog_sigma_r=1.6, fdog_tau=.99,
                fdog_sigma_m=3, fdog_phi=2, radio=100)
CONFIG = dict(filter_type="flow_dog", filter_radius=1, filter_dog_ratio=1.6,
              filter_dog_tau=.99, filter_dog_tangent_sigma=3, filter_dog_phi=8)


def plate():
    raw = np.full((63, 81, 4), 255, dtype=np.uint8)
    raw[:, :40, :3] = 20
    raw[:3, :, 3] = 0
    return Image.fromarray(raw)


def test_flow_dog_edges_and_alpha():
    a = plate()
    b = render_filter(a, CONFIG)
    c = np.asarray(b)
    assert c[20, 5, 0] == 255 and c[20, 75, 0] == 255
    assert c[20, 37:40, 0].min() < 180
    rotated = render_filter(a.transpose(Image.Transpose.ROTATE_90), CONFIG)
    assert np.max(np.abs(np.asarray(rotated.transpose(Image.Transpose.ROTATE_270)).astype(int) - c)) <= 1
    assert b.getchannel("A").tobytes() == a.getchannel("A").tobytes()
    assert render_filter(a, CONFIG).tobytes() == b.tobytes()
    raw = np.asarray(a).copy()
    raw[:3, :, :3] = [255, 0, 255]
    assert render_filter(Image.fromarray(raw), CONFIG).tobytes() == b.tobytes()
    assert render_filter(a, dict(CONFIG, filter_mix=0)).tobytes() == a.tobytes()
    assert render_filter(a, dict(CONFIG, filter_radius=0)).tobytes() == a.tobytes()
    assert not filter_capabilities(CONFIG)["gpu_native"]
    assert not gpu_requirements("filter", CONFIG, 1).supported


def test_flow_dog_tangent_smoothing_and_controls():
    raw = np.asarray(plate()).copy()
    raw[25:28, 33:40, :3] = 220
    a = Image.fromarray(raw)
    x = render_filter(a, dict(CONFIG, filter_dog_tangent_sigma=0))
    y = render_filter(a, CONFIG)
    assert x.tobytes() != y.tobytes()
    assert y.size == a.size
    for key, value in (("filter_dog_ratio", 1), ("filter_dog_phi", float("inf")),
                       ("filter_dog_tau", 2), ("filter_dog_tangent_sigma", 5)):
        with pytest.raises(ValueError):
            validate_filter(dict(CONFIG, **{key: value}), 1)


def test_installed_fdog_descriptor(tmp_path):
    rel, guid = IDENTITIES["FDOG"]
    path = tmp_path / "resources/wfx_effect/nle_default/BaseFilter/FDOG" / rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID": guid, "PARAMS": [
        {"NAME": k, "DEFAULT": v} for k, v in DEFAULTS.items()]}))
    report = annotate_native_comparisons({"entries": _builtin_groups(tmp_path)})
    row = next(r for r in report["entries"] if r["name"] == "FDOG")
    assert row["nested_recipe"]["comparison_scope"] == "native-local-flow-dog-reference"
    a = plate()
    spec = catalog_preview_graph(report, row["key"], install_root=tmp_path, canvas=a.size)
    assert spec["nodes"][-1]["filter_dog_ratio"] == 1.6
    graph = EffectGraph(spec)
    with graph.render({"a": a}) as out:
        assert out.tobytes() != a.tobytes()
        assert out.getchannel("A").tobytes() == a.getchannel("A").tobytes()
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="changed"):
        catalog_preview_graph(report, row["key"], install_root=tmp_path)


def test_graph_catalogue_discovers_without_asset_access():
    from framerudiments.effect_controls_catalogue import _graph_catalogue
    from framerudiments.effect_graph import KINDS

    rows = _graph_catalogue()
    assert {entry["kind"] for entry in rows.values()} == KINDS
    assert rows["filter/flow_dog"]["parameters"]["filter_dog_phi"]["bindable"]
    assert rows["optical/path_trim_stroke"]["configuration_required"]
    assert rows["transition/edge_mesh_region_morph"]["kind"] == "transition"
    for kind in ("pinned_lut", "pinned_overlay"):
        assert set(rows[kind]["parameters"]) == {"mix", "opacity"}
        assert rows[kind]["parameters"]["mix"]["range"] == [0, 1]
        assert rows[kind]["configuration_required"] and rows[kind]["configuration"] == {}
