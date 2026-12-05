import json
import importlib
from pathlib import Path

import pytest

from framerudiments.io import sha256, write_json
from framerudiments.project import Project
from framerudiments.work_cache import WorkingCache, cache_status, stage_project_inputs


def interrupted_allocation(tmp_path):
    cache = WorkingCache(tmp_path / "cache", tmp_path / "delivery" / "render",
                         reserve_bytes=8192, min_free_bytes=0)
    cache.prepare()
    cache.output.mkdir()
    write_json(cache.output / "plan.json", {"synthetic": "reservation ownership fixture"})
    cache.begin_render()
    cache.lease.close()
    return cache


def test_resume_retains_verified_physical_reservations_without_allocating(tmp_path, monkeypatch):
    old = interrupted_allocation(tmp_path)
    before = {key: (path.stat().st_size, path.stat().st_mtime_ns)
              for key, path in old.reservations.items() if path.exists()}
    module = importlib.import_module("framerudiments.work_cache")
    monkeypatch.setattr(module, "_allocated_file", lambda *a, **k: pytest.fail("reallocated saved space"))
    new = WorkingCache(old.cache_root, old.final_output, reserve_bytes=8192, min_free_bytes=0)
    try:
        assert new.prepare(resume=True) == old.output
        after = {key: (path.stat().st_size, path.stat().st_mtime_ns)
                 for key, path in new.reservations.items() if path.exists()}
        assert before == after
        assert new._status["reservation_adoption"]["exclusive_lease"]
        archive = Path(new._status["reservation_adoption"]["previous_status"])
        assert sha256(archive) == new._status["reservation_adoption"]["sha256"]
        new.begin_render()
    finally:
        new.fail("test cleanup")


@pytest.mark.parametrize("damage", ["size", "receipt", "owner", "missing", "cache_payload"])
def test_damaged_retained_reservations_are_preserved_and_rejected(tmp_path, damage):
    old = interrupted_allocation(tmp_path)
    previous = json.loads(old.status_path.read_text())
    if damage == "size":
        old.reservations["final_payload"].write_bytes(b"wrong allocation")
    elif damage == "receipt":
        previous["reservations"]["final_payload"]["physically_written"] = False
    elif damage == "owner":
        previous["job_id"] = "different-owner"
    elif damage == "missing":
        old.reservations["final_margin"].unlink()
    else:
        old.reservations["cache_payload"].write_bytes(b"unreleased payload")
    write_json(old.status_path, previous)
    before = old.status_path.read_bytes()
    files = {key: path.read_bytes() for key, path in old.reservations.items() if path.exists()}
    new = WorkingCache(old.cache_root, old.final_output, reserve_bytes=8192, min_free_bytes=0)
    try:
        with pytest.raises(ValueError, match="Retained reservation"):
            new.prepare(resume=True)
        assert old.status_path.read_bytes() == before
        assert files == {key: path.read_bytes() for key, path in old.reservations.items() if path.exists()}
    finally:
        old.release_reservations()


def test_checksum_pinned_inputs_are_copied_and_live_paths_switch_to_cache(tmp_path):
    source = tmp_path / "source.lrc"
    source.write_text("[00:00.00]hello\n", encoding="utf-8")
    ref = dict(path=str(source), sha256=sha256(source), bytes=source.stat().st_size)
    project = Project.__new__(Project)
    project.inputs = [ref]
    project.canonical_inputs = None
    evidence = stage_project_inputs(project, tmp_path / "cache-inputs")
    assert project.canonical_inputs == [dict(path=str(source), sha256=sha256(source), bytes=source.stat().st_size)]
    assert project.inputs[0]["path"] != str(source)
    assert sha256(project.inputs[0]["path"]) == ref["sha256"]
    assert evidence["files"] == 1
    project.verify_inputs()


def test_hash_only_native_dependency_gets_verified_byte_count(tmp_path):
    source = tmp_path / "native-provider.py"
    source.write_bytes(b"# synthetic native provider identity\n")
    project = Project.__new__(Project)
    project.inputs = [dict(path=str(source), sha256=sha256(source))]
    project.canonical_inputs = None
    evidence = stage_project_inputs(project, tmp_path / "cache-inputs")
    assert project.canonical_inputs == [dict(
        path=str(source), sha256=sha256(source), bytes=source.stat().st_size,
    )]
    assert project.inputs[0]["bytes"] == source.stat().st_size
    assert Path(project.inputs[0]["path"]).read_bytes() == source.read_bytes()
    assert evidence["bytes"] == source.stat().st_size
    project.verify_inputs()


def test_hash_only_dependency_still_rejects_changed_source(tmp_path):
    source = tmp_path / "native-provider.py"
    source.write_bytes(b"expected implementation")
    project = Project.__new__(Project)
    project.inputs = [dict(path=str(source), sha256=sha256(source))]
    project.canonical_inputs = None
    source.write_bytes(b"changed implementation")
    with pytest.raises(ValueError, match="Cached input hash mismatch"):
        stage_project_inputs(project, tmp_path / "cache-inputs")


def test_declared_dependency_size_is_not_silently_replaced(tmp_path):
    source = tmp_path / "native-provider.py"
    source.write_bytes(b"expected implementation")
    project = Project.__new__(Project)
    project.inputs = [dict(path=str(source), sha256=sha256(source), bytes=1)]
    project.canonical_inputs = None
    with pytest.raises(ValueError, match="Existing cached input differs"):
        stage_project_inputs(project, tmp_path / "cache-inputs")


@pytest.mark.parametrize("legacy", [False, True], ids=["moved-cache", "legacy-plan"])
def test_prepare_stages_inputs_and_keeps_resume_plan_independent_of_cache(monkeypatch, tmp_path, legacy):
    module = importlib.import_module("framerudiments.render")
    events = []
    source = tmp_path / "source.bin"
    source.write_bytes(b"source")
    layer = tmp_path / "layer.bin"
    layer.write_bytes(b"layer")
    output = tmp_path / "output"
    first_cache = tmp_path / "cached-inputs"
    resume_cache = first_cache if legacy else tmp_path / "moved-cache"

    def ref(path):
        return dict(path=str(path), sha256=sha256(path), bytes=path.stat().st_size)

    def make_project():
        project = Project.__new__(Project)
        project.inputs = [ref(source)]
        project.canonical_inputs = None
        project.lyrics = []
        project.words = []
        project.width = 16
        project.height = 16
        project.fps = 1
        project.frame_count = 1

        def verify_inputs():
            events.append("verify-cached" if project.canonical_inputs is not None else "verify-canonical")

        project.verify_inputs = verify_inputs
        project.summary = lambda: {
            "inputs": project.canonical_inputs or project.inputs,
            "word_timings": {"file": project.inputs[0]},
        }
        return project

    class FakeCompositor:
        def __init__(self, prepared, **_kwargs):
            assert prepared.canonical_inputs is not None
            assert prepared.inputs[0]["path"] != str(source)
            prepared.inputs.append(ref(layer))
            events.append("compositor")

    def validate_audio(prepared, _ffprobe):
        assert prepared.canonical_inputs is not None
        assert prepared.inputs[0]["path"] != str(source)
        events.append("audio-probe")
        return {"streams": []}

    monkeypatch.setattr(module.encoding, "binaries", lambda *_args: ("ffmpeg", "ffprobe"))
    monkeypatch.setattr(module.encoding, "validate_audio", validate_audio)
    monkeypatch.setattr(module, "Compositor", FakeCompositor)
    monkeypatch.setattr(module, "export_subtitles", lambda *_args, **_kwargs: None)

    project = make_project()
    module._prepare(project, output, None, None, None, None, input_cache=first_cache)
    assert events == ["verify-canonical", "verify-cached", "audio-probe", "compositor"]
    assert Path(project.inputs[0]["path"]).parent == first_cache

    plan_path = output / "plan.json"
    assert json.loads(plan_path.read_text(encoding="utf-8")) == {
        "inputs": [ref(source), ref(layer)],
        "word_timings": {"file": ref(source)},
    }
    if legacy:
        write_json(plan_path, {"inputs": project.inputs, "word_timings": {"file": project.inputs[0]}})
    resumed, *_ = module._prepare(
        make_project(), output, None, None, None, None, resume=True, input_cache=resume_cache,
    )
    assert Path(resumed.inputs[0]["path"]).parent == resume_cache

    layer.write_bytes(b"changed layer")
    with pytest.raises(ValueError, match="Chunked resume project differs"):
        module._prepare(
            make_project(), output, None, None, None, None, resume=True, input_cache=resume_cache,
        )

def test_working_cache_reserves_promotes_and_returns_to_empty(tmp_path):
    cache_root = tmp_path / "fast-cache"
    final = tmp_path / "delivery" / "render-001"
    cache = WorkingCache(
        cache_root,
        final,
        reserve_bytes=128 * 1024,
        min_free_bytes=0,
        status_interval=0.1,
    )
    output = cache.prepare()
    for item in cache.reservations.values():
        assert item.is_file()
    cache.begin_render()
    assert not cache.reservations["cache_payload"].exists()
    assert cache.reservations["cache_margin"].is_file()
    assert cache.reservations["final_payload"].is_file()
    output.mkdir()
    (output / "qa").mkdir()
    video = output / "video.mp4"
    video.write_bytes(b"synthetic-video")
    analysis = output / "rudiment-analysis.jsonl"
    analysis.write_text("{}\n", encoding="utf-8")
    result = {
        "state": "technical-QA passed; creative and attended listening review pending",
        "frames": 1,
        "output": {"path": str(video), "sha256": sha256(video), "bytes": video.stat().st_size},
        "analysis_sidecar": {
            "path": str(analysis),
            "sha256": sha256(analysis),
            "bytes": analysis.stat().st_size,
        },
    }
    write_json(output / "manifest.json", result)
    write_json(
        output / "candidate-health.json",
        {"artifacts": [{"path": str(video), "bytes": video.stat().st_size}]},
    )
    promoted = cache.promote(result)
    cache.finish()
    assert (final / "video.mp4").read_bytes() == b"synthetic-video"
    assert promoted["output"]["path"] == str(final / "video.mp4")
    assert promoted["analysis_sidecar"]["path"] == str(final / "rudiment-analysis.jsonl")
    health = json.loads((final / "candidate-health.json").read_text(encoding="utf-8"))
    assert health["artifacts"][0]["path"] == str(final / "video.mp4")
    assert (final / "cache-promotion.json").is_file()
    assert cache_status(cache_root)["empty"] is True


def test_failed_cache_job_is_visible_but_reservations_are_released(tmp_path):
    cache_root = tmp_path / "fast-cache"
    cache = WorkingCache(
        cache_root,
        tmp_path / "delivery" / "render-002",
        reserve_bytes=4096,
        min_free_bytes=0,
    )
    cache.prepare()
    cache.begin_render()
    cache.fail("synthetic interruption")
    status = cache_status(cache_root)
    assert status["empty"] is False
    assert status["reservations"] == []
    assert status["jobs"][0]["status"]["state"] == "failed"


def test_render_wrapper_resumes_retained_cache_then_promotes(monkeypatch, tmp_path):
    module = importlib.import_module("framerudiments.render")
    project = Project.__new__(Project)
    calls = []

    def fake_chunked(_project, output, **kwargs):
        output = __import__("pathlib").Path(output)
        calls.append(kwargs["resume"])
        if not kwargs["resume"]:
            output.mkdir()
            (output / "qa").mkdir()
            raise RuntimeError("synthetic interruption")
        video = output / "video.mp4"
        video.write_bytes(b"resumed-video")
        result = {
            "state": "technical-QA passed; creative and attended listening review pending",
            "frames": 1,
            "output": {"path": str(video), "sha256": sha256(video), "bytes": video.stat().st_size},
        }
        write_json(output / "manifest.json", result)
        write_json(output / "candidate-health.json", {"artifacts": [{"path": str(video)}]})
        return result

    monkeypatch.setattr(module, "_render_chunked", fake_chunked)
    cache_root = tmp_path / "fast-cache"
    final = tmp_path / "delivery" / "resumed"
    with pytest.raises(RuntimeError, match="synthetic interruption"):
        module.render(
            project,
            final,
            chunked=True,
            work_cache=cache_root,
            reserve_bytes=128 * 1024,
            min_free_bytes=0,
        )
    assert cache_status(cache_root)["empty"] is False
    result = module.render(
        project,
        final,
        chunked=True,
        resume=True,
        work_cache=cache_root,
        reserve_bytes=128 * 1024,
        min_free_bytes=0,
    )
    assert calls == [False, True]
    assert result["output"]["path"] == str(final / "video.mp4")
    assert cache_status(cache_root)["empty"] is True


def test_render_preserves_cache_setup_error_before_job_exists(tmp_path):
    module = importlib.import_module("framerudiments.render")
    project = Project.__new__(Project)
    cache_root = tmp_path / "fast-cache"
    final = tmp_path / "delivery" / "already-there"
    final.mkdir(parents=True)

    with pytest.raises(FileExistsError, match="Final output already exists"):
        module.render(
            project,
            final,
            chunked=True,
            work_cache=cache_root,
            reserve_bytes=4096,
            min_free_bytes=0,
        )

    assert not cache_root.exists()


def test_cache_status_cli_expect_empty(tmp_path, capsys):
    from framerudiments import cli

    root = tmp_path / "cache"
    assert cli.main(["cache-status", "--work-cache", str(root), "--expect-empty"]) == 0
    assert json.loads(capsys.readouterr().out)["empty"] is True
    (root / "retained-job").mkdir(parents=True)
    assert cli.main(["cache-status", "--work-cache", str(root), "--expect-empty"]) == 2
    assert json.loads(capsys.readouterr().out)["empty"] is False
