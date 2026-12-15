"""Local protocol integration without a running tray, desktop, or neural models."""
from pathlib import Path

import pytest
from PIL import Image

from danceflow_vibeflow import moves
from framerudiments import asset_ipc as a


@pytest.fixture
def published(monkeypatch):
    rows = []
    monkeypatch.delenv("FRAMERUDIMENTS_ASSETS", raising=False)
    monkeypatch.delenv("VIBEFLOW_MOVES", raising=False)
    monkeypatch.setattr(moves, "ensure_service", lambda **kw: rows.append(("start", kw)))
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: True)
    def file(path, **kw):
        rows.append(("file", Path(path).name, Path(path).read_bytes(), kw))
        return True
    monkeypatch.setattr(moves, "publish_file", file)
    monkeypatch.setattr(moves, "publish_bitmap", lambda image, stage, **kw: rows.append(("bitmap", image.size, stage, kw)))
    monkeypatch.setattr(moves, "publish_bytes", lambda data, **kw: rows.append(("bytes", data, kw)) or True)
    return rows


def test_job_and_arbitrary_file(tmp_path, published):
    path = tmp_path / "geometry.custom"
    @a.asset_job("test")
    def job():
        path.write_bytes(b"first")
        assert a.asset_file(path)
        assert a.asset_file(path)
        path.write_bytes(b"second version")
        assert a.asset_file(path)
    job()
    files = [r for r in published if r[0] == "file"]
    assert [r[2] for r in files] == [b"first", b"second version"]
    assert all(r[3]["producer"] == "FrameRudiments" for r in files)
    assert all(r[1]["producer"] == "FrameRudiments" for r in published if r[0] == "start")


def test_image_and_memory_bytes(tmp_path, published):
    path = tmp_path / "frame.png"
    with Image.new("RGB", (8, 6), "red") as image:
        a.save_image(image, path)
        a.frame_output(image, 42)
    a.asset_bytes(b"audio", name="sample.wav", kind="audio")
    assert published[-1][0] == "bytes"
    bitmap = next(r for r in published if r[0] == "bitmap")
    assert bitmap[3]["frame_index"] == 42 and bitmap[3]["pass_id"] == "frame-42"
    assert next(r for r in published if r[0] == "file")[2] == path.read_bytes()


def test_committed_directory_does_not_follow_symlinks_or_parts(tmp_path, published):
    path = tmp_path / "published"
    path.mkdir()
    (path / "data.npy").write_bytes(b"array")
    (path / ".scratch").write_bytes(b"private")
    (path / "unfinished.partial").write_bytes(b"partial")
    (path / ".stage").mkdir()
    (path / ".stage" / "input.bin").write_bytes(b"private")
    a.asset_directory(path)
    assert [r[1] for r in published if r[0] == "file"] == ["data.npy"]


def test_attachment_opt_out_keeps_socket_and_bitmap_events(monkeypatch, published):
    monkeypatch.setenv("FRAMERUDIMENTS_ASSETS", "0")
    monkeypatch.setenv("VIBEFLOW_MOVES", "0")
    a.start()
    assert not a.asset_file(object())
    assert not a.asset_bytes(object(), name="test")
    a.asset_directory(object())
    a.frame_output(Image.new("RGB", (8, 6)), 42)
    assert [r[0] for r in published] == ["start", "start", "bitmap"]


def test_no_subscriber_does_not_touch_file(monkeypatch, published):
    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: False)
    assert not a.asset_file(object())
    assert all(r[0] == "start" for r in published)
