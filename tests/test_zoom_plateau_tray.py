"""Profile, branch, autostart, replay and no-subscriber contracts."""
import json
import time
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import asset_ipc, raster_moves_monitor as monitor, zoom_tray
from framerudiments.raster_depth_generation import depth_settings, plateau_profile, plateau_target
from framerudiments.raster_depth_tree import DepthLineage
from framerudiments.raster_detail import _stack_identity, validate_detail
from framerudiments.raster_detail_controls import detail_profile


@pytest.mark.parametrize("curved", (False, True))
def test_profile_on_shared_parent_and_branch(curved):
    spec = plateau_profile(curved=curved)
    validate_detail(dict(spec, strategy="exact", refinement={"refiner": "sd-turbo"}))
    base = detail_profile(spec)
    child = dict(base, refinement={"options": {"prompt": "another"}})
    tree = DepthLineage(base, [(6, 17, child)], int, _stack_identity, start=0)
    assert tree.key(6) == tree.key(6, 0)
    assert tree.key(7) != tree.key(7, 0)
    assert plateau_target(64) == 131072 and plateau_target() == 1024
    expected = ([.05, .264, .439, .575, .672, .731, .75] if curved
                else [.05, .15, .25, .375, .50, .625, .75])
    detail = [.50, .55, .60, .65, .70, .75, .75]
    for depth in range(19):
        i = depth if depth < 7 else min(6, depth-7)
        row = tree.settings(depth)
        assert row["structure_strength"] == expected[i]
        assert row["detail_strength"] == detail[i]
        assert row["seed"] == 2028+depth
        if not curved:
            assert depth_settings({}, i) == depth_settings(base, i)
    if curved:
        jumps = [b-a for a,b in zip(expected, expected[1:])]
        assert all(a > b > 0 for a,b in zip(jumps, jumps[1:]))


def test_overrides_and_profile_independence():
    config = dict(lod_structure_strength=.1, refinement={"options": {"strength": .28}})
    assert depth_settings(config, 19)["structure_strength"] == .1
    assert depth_settings(config, 19)["detail_strength"] == .28
    assert _stack_identity(config) != _stack_identity(dict(config, lod_detail_strength=.7))
    spec = plateau_profile()
    spec["profiles"].clear()
    assert plateau_profile()["profiles"]
    with pytest.raises(ValueError):
        plateau_target(64, extra_levels=3)


def test_nested_operation_requests_tray_before_work(monkeypatch):
    from danceflow_vibeflow import moves
    calls = []
    monkeypatch.setattr(moves, "ensure_service", lambda **kw: calls.append(kw["producer"]))

    @asset_ipc.asset_job("cli")
    @asset_ipc.asset_job("render")
    def go():
        assert calls == ["FrameRudiments"]
    go()


@pytest.mark.parametrize("connected", (False, True))
def test_zoom_waits_for_subscriber(monkeypatch, caplog, connected):
    from danceflow_vibeflow import moves
    events = []
    ticks = iter([0, .1, 5.1])
    states = iter([False, connected])
    monkeypatch.setattr(monitor, "time", SimpleNamespace(
        monotonic=lambda: next(ticks), sleep=lambda dt: events.append("wait")))
    service = SimpleNamespace(tray_monitor=object())
    monkeypatch.setattr(moves, "ensure_service", lambda **kw: service)
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: next(states))

    @monitor.monitored_zoom
    def go():
        events.append("render")
    go()
    assert events == ["wait", "render"]
    assert ("No VibeFlow bitmap subscriber" in caplog.text) is not connected


def test_native_archive_replay_has_one_registered_frame(tmp_path, monkeypatch):
    from danceflow_vibeflow import moves
    from danceflow_vibeflow.moves_receiver import History
    history = History(tmp_path / "history")
    monkeypatch.setenv("FRAMERUDIMENTS_ZOOM_OUTBOX", str(tmp_path))
    monkeypatch.setenv("RASTERMOVES_WORKFLOW_ID", "test-run")
    monkeypatch.delenv("FRAMERUDIMENTS_ASSETS", raising=False)
    monkeypatch.setattr(moves, "ensure_service", lambda **kw: None)
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: False)
    pixels = Image.new("RGB", (13, 11), "#ac0780")
    published = []

    def receive(bitmap, stage, **fields):
        published.append(stage)
        payload, w, h, mode = moves._encode(bitmap)
        record = dict(pid=5, instance_id="b"*32, producer="FrameRudiments")
        meta = dict(**record, schema=1, sequence=1, timestamp_ns=time.time_ns(), job_id="a"*32,
                    operation="zoom", stage=stage, encoding="png", width=w, height=h, mode=mode,
                    canvas=[w,h], rect=[0,0,w,h], workflow=moves._workflow.get(),
                    workflow_role=fields["workflow_role"])
        history.put(record, meta, payload)

    @monitor.monitored_zoom
    def go():
        with monitor.image_node("child", "Child", "anchor", 4, (0,0,.25,.25), ("parent",)):
            monitor.emit_output(pixels)

    monkeypatch.setattr(moves, "publish_bitmap", receive)
    go()
    assert not published
    with pytest.raises(RuntimeError, match="subscriber"):
        zoom_tray.replay(tmp_path, moves, history)
    ticket, = tmp_path.glob("*.json")
    raw = ticket.read_bytes()
    bitmap = ticket.with_suffix(".png")
    original = bitmap.read_bytes()
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: True)
    assert zoom_tray.replay(tmp_path, moves, history) == [1]
    assert not bitmap.exists() and not ticket.exists()
    assert history.get(1).metadata["workflow"]["parents"] == ["parent"]
    # Interrupted after archive commit: reconcile before sending another event.
    ticket.write_bytes(raw)
    bitmap.write_bytes(original)
    assert zoom_tray.replay(tmp_path, moves, history) == [1]
    assert published == ["final"]


def test_movie_replay_and_tamper(tmp_path, monkeypatch):
    from danceflow_vibeflow import moves
    source = tmp_path / "example.mp4"
    source.write_bytes(b"\x00\x00\x00\x20ftypisom"+b"\0"*80)
    monkeypatch.setenv("FRAMERUDIMENTS_ZOOM_OUTBOX", str(tmp_path))
    monkeypatch.delenv("FRAMERUDIMENTS_ASSETS", raising=False)
    monkeypatch.setattr(moves, "ensure_service", lambda **kw: None)
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: False)
    assert not asset_ipc.asset_file(source, kind="video")
    ticket, = tmp_path.glob("*.json")
    payload = ticket.with_suffix(".mp4")
    payload.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        zoom_tray.replay(tmp_path, moves, None)
    assert ticket.exists()
    payload.write_bytes(source.read_bytes())
    digest = json.loads(ticket.read_bytes())["sha256"]
    archive = []
    history = SimpleNamespace(assets=SimpleNamespace(recent=lambda **kw: archive))

    def publish(path, **kw):
        assert path.read_bytes() == source.read_bytes()
        archive.append(SimpleNamespace(id=9, path=source, metadata=dict(sha256=digest, **kw)))
        return True

    monkeypatch.setattr(moves, "publish_file", publish)
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: True)
    assert zoom_tray.replay(tmp_path, moves, history) == [9]
    assert source.exists()
    assert not payload.exists()
    assert zoom_tray.replay(tmp_path, moves, history) == []


def test_disabled_queue_does_not_touch_outputs(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAMERUDIMENTS_ZOOM_OUTBOX", str(tmp_path))
    monkeypatch.setenv("FRAMERUDIMENTS_ASSETS", "0")
    assert zoom_tray.outbox() is None
    with pytest.raises(ValueError):
        zoom_tray.queue_movie(tmp_path, tmp_path / "test.partial.mp4")
    assert not list(tmp_path.iterdir())
