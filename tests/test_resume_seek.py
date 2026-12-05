from types import SimpleNamespace

import pytest

from framerudiments.resume import equivalent_runtime_inputs, prefix_strategy


def strategy(data, **kwargs):
    return prefix_strategy(SimpleNamespace(data=data), **kwargs)["strategy"]


def test_native_sprites_and_weather_can_seek_with_full_quality():
    assert strategy({"layers": [
        {"type": "sprite"}, {"type": "material", "kind": "snow"},
        {"type": "material", "kind": "fog"},
    ], "render_quality": {"spatial_scale": 2, "temporal_samples": 4},
        "post_effects": {"elements": {"background": []}}}) == "seek"


@pytest.mark.parametrize("data", [
    {"effects": [{"engine": "projectm"}]},
    {"effect_graph": {}}, {"vision_sources": {}}, {"visualiser_routing": {}},
    {"word_indicator": {}}, {"post_effects": {"feedback": {}}},
    {"post_effects": {"temporal": {}}}, {"post_effects": {"temporal_fx": []}},
    {"layers": [{"type": "emitter"}]}, {"layers": [{"type": "rudiment"}]},
    {"layers": [{"type": "material", "kind": "fire"}]},
    {"layers": [{"type": "future-custom-layer"}]},
])
def test_history_and_unqualified_features_keep_replay(data):
    assert strategy(data) == "replay"


def test_custom_drawing_never_claims_seek_safety():
    assert strategy({}, scene=lambda: None) == "replay"
    assert strategy({}, renderers={}) == "replay"


def test_exact_plan_and_non_input_changes():
    plan = {"inputs": [], "fps": 60}
    assert equivalent_runtime_inputs(plan, plan) == []
    assert equivalent_runtime_inputs(plan, {"inputs": [], "fps": 30}) is None
    assert equivalent_runtime_inputs(plan, {"inputs": [{"path": "missing"}], "fps": 60}) is None


def test_asset_relocation_is_not_runtime_relocation(tmp_path):
    old = {"inputs": [{"path": str(tmp_path / "old.png"), "sha256": "a" * 64}]}
    new = {"inputs": [{"path": str(tmp_path / "new.png"), "sha256": "a" * 64}]}
    assert equivalent_runtime_inputs(old, new) is None


@pytest.mark.parametrize("filename", ["weather_renderer.py", "natural_materials.py"])
def test_runtime_relocation_checks_both_bytes_and_all_metadata(tmp_path, monkeypatch, filename):
    import framerudiments.resume as module
    from framerudiments.io import sha256

    a, b = tmp_path / "old" / "framerudiments", tmp_path / "new" / "framerudiments"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    original, replacement = a / filename, b / filename
    original.write_bytes(b"same immutable implementation")
    replacement.write_bytes(original.read_bytes())
    monkeypatch.setattr(module, "__file__", str(b / "resume.py"))
    before = {"inputs": [{"path": str(original), "sha256": sha256(original)}], "fps": 60}
    after = {"inputs": [{"path": str(replacement), "sha256": sha256(replacement)}], "fps": 60}
    assert len(equivalent_runtime_inputs(before, after)) == 1
    assert after["inputs"][0]["path"] == str(replacement)
    replacement.write_bytes(b"changed renderer")
    assert equivalent_runtime_inputs(before, after) is None
    replacement.write_bytes(original.read_bytes())
    after["fps"] = 30
    assert equivalent_runtime_inputs(before, after) is None
    original.unlink()
    assert equivalent_runtime_inputs(before, after) is None


def test_real_chunk_resume_skips_pixels_and_preserves_decode(tmp_path, monkeypatch):
    import importlib
    import json
    import os
    import subprocess

    from framerudiments import Project, render
    from framerudiments.compositor import Compositor
    from framerudiments.demo import create_demo
    from framerudiments.io import sha256

    ffmpeg = os.environ.get("FRAMERUDIMENTS_FFMPEG")
    font = os.environ.get("FRAMERUDIMENTS_TEST_FONT")
    if not ffmpeg or not font:
        pytest.skip("Requires real FFmpeg and a licensed test font")
    demo = create_demo(tmp_path / "demo", font, width=180, height=320)
    data = json.loads(demo.read_text())
    data["layers"] = [data["layers"][0]]
    data["render_quality"] = {"enabled": True, "spatial_scale": 2, "temporal_samples": 4}
    demo.write_text(json.dumps(data), encoding="utf-8")
    native = Compositor.frame
    calls = []
    fail = True

    def drawing(self, frame, **kwargs):
        # Virtual shutter samples use a different FPS; count encoded steps only.
        if self.project.fps == 60:
            calls.append(frame)
            if fail and frame == 130:
                raise RuntimeError("qualified test interruption")
        return native(self, frame, **kwargs)

    monkeypatch.setattr(Compositor, "frame", drawing)
    output = tmp_path / "resumed"
    options = dict(ffmpeg=ffmpeg, preset="ultrafast", chunked=True, chunk_seconds=9,
                   min_free_bytes=0)
    with pytest.raises(RuntimeError, match="qualified test interruption"):
        render(Project.load(demo), output, **options)
    first = output / "chunks" / "chunk-0000.mp4"
    digest = sha256(first)
    fail = False
    calls.clear()
    result = render(Project.load(demo), output, resume=True, **options)
    retained = result["chunk_plan"]["chunks"][0]["end_frame_exclusive"]
    assert calls == list(range(retained, result["frames"]))
    assert sha256(first) == digest
    assert result["replayed_frames"] == 0
    assert result["prefix_resume"]["skipped_prefix_frames"] == retained
    assert result["seam_verification"]["all_matched"]
    assert result["verification"]["full_decode"] == "passed"
    reference = tmp_path / "reference"
    # Force the former full-prefix strategy for an independent reference.
    runner = importlib.import_module("framerudiments.render")
    monkeypatch.setattr(runner, "prefix_strategy", lambda *a, **k: {
        "strategy": "replay", "reason": "independent reference"})
    render(Project.load(demo), reference, **options)

    def frames(path):
        raw = subprocess.check_output([
            ffmpeg, "-v", "error", "-i", str(path / "video.mp4"),
            "-map", "0:v:0", "-f", "framemd5", "-"], text=True)
        return [row for row in raw.splitlines() if not row.startswith("#")]

    assert frames(output) == frames(reference)
