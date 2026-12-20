"""Portable full-workflow contract test with a fake renderer and real compositing."""

import json
from pathlib import Path
import numpy as np
from PIL import Image
import pytest


@pytest.fixture
def flow(monkeypatch):
    pytest.importorskip("cv2")
    repo = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(repo / "examples" / "diffusion-temporal-smoothing"))
    import workflow

    return workflow


@pytest.mark.parametrize("mode, expected_native", [("native", 5), ("adaptive", 6)])
def test_ai_fill_workflow_supersamples_and_resumes(tmp_path, monkeypatch, flow, mode, expected_native):
    w, h = 64, 40
    Image.new("RGB", (w, h), (16, 22, 30)).save(tmp_path / "guide.png")
    Image.new("RGB", (w, h), (19, 180, 53)).save(tmp_path / "fg.png")
    m = Image.new("L", (w, h))
    m.paste(255, (8, 8, 17, 17))
    m.save(tmp_path / "matte.png")
    (tmp_path / "graph.json").write_text(
        json.dumps({"effect_graph": {"nodes": [{"id": "fill", "type": "ai_redetail"}]}})
    )
    keys = [
        {"frame": 0, "guide": "guide.png", "ai_prompt_mix": 0, "ai_structure_seed": 1842},
        {"frame": 2, "guide": "guide.png", "ai_prompt_mix": 1, "ai_structure_seed": 1842.24},
    ]
    d = {
        "output_size": [w, h],
        "fps": 12,
        "subdivisions": 2,
        "graph": "graph.json",
        "protect": "matte.png",
        "foreground": "fg.png",
        "intermediates": mode,
        "deflicker": True,
        "keys": keys,
        "hold_end": 1,
        "jump_threshold": 1,
    }
    if mode == "adaptive":
        # A warm first move is significant; the second anchor pair remains the same.
        keys.append({"frame": 3, "guide": "guide.png", "ai_prompt_mix": 1, "ai_structure_seed": 1842.24})
    f = tmp_path / "manifest.json"
    f.write_text(json.dumps(d))
    calls = []
    all_frames = []

    class FakeNative:
        def __init__(self, graph, path, mask, fg):
            assert graph["nodes"][0]["ai_supersample"] == 1
            assert mask.shape == (h * 2, w * 2)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def __call__(self, guide, controls):
            assert guide.shape == (h * 2, w * 2, 3)
            calls.append(controls)
            value = round(120 * controls["ai_prompt_mix"])
            return np.full(guide.shape, value, np.uint8)

    def movie(frames, fps, path):
        assert fps == 24
        all_frames[:] = list(frames)

    monkeypatch.setattr(flow, "movie", movie)
    dest = tmp_path / "result"
    for _ in range(2):
        flow.run(flow.Sequence(f), dest, FakeNative)
    e = json.loads((dest / "sequence-evidence.json").read_text())
    assert len(calls) == expected_native
    assert e["diffusion_size"] == [128, 80] and e["output_size"] == [64, 40]
    assert all(np.array_equal(x[10, 10], [19, 180, 53]) for x in all_frames)
    assert all_frames[0][1, 1, 0] == 0 and all_frames[-1][1, 1, 0] == 120
    assert len(all_frames) == (7 if mode == "native" else 9)
    d["keys"][0]["ai_structure_seed"] = 1841
    f.write_text(json.dumps(d))
    with pytest.raises(ValueError, match="different recipe"):
        flow.run(flow.Sequence(f), dest, FakeNative)
