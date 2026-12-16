"""Opt-in replay of finished zoom images and MP4s on the VibeFlow desktop.

Only a user-selected private directory is read. Tickets never point at source
files. A receipt follows an independent read of the local VibeFlow archive.
"""
from __future__ import annotations

import argparse
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
from uuid import uuid4

from PIL import Image

from .asset_ipc import PRODUCER

MAX_PIXELS = 16_777_216
MAX_MOVIE = 512 * 1024 * 1024


def outbox():
    folder = os.getenv("FRAMERUDIMENTS_ZOOM_OUTBOX")
    if folder and os.getenv("FRAMERUDIMENTS_ASSETS") != "0":
        return Path(folder)
    return None


def _ordinary(path, *, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected(info.st_mode) or not directory and info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Zoom tray requires ordinary files and directories")
    return info


def _folder(folder):
    path = Path(folder)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("Choose an existing absolute private zoom tray folder")
    _ordinary(path, directory=True)
    return path


def _checksum(path, limit):
    if not 0 < _ordinary(path).st_size <= limit:
        raise ValueError("Unexpected queued asset size")
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def _write(folder, meta, write):
    folder = _folder(folder)
    temp = folder / (uuid4().hex + ".part")
    try:
        with temp.open("xb") as handle:
            write(handle)
        video = meta["kind"] == "video"
        digest = _checksum(temp, MAX_MOVIE if video else 96 * 1024 * 1024)
        data = json.dumps(dict(meta, sha256=digest), sort_keys=True, allow_nan=False).encode()
        key = sha256(data).hexdigest()
        ticket = folder / (key + ".json")
        if ticket.exists() or ticket.with_suffix(".sent").exists():
            return
        temp.replace(ticket.with_suffix(".mp4" if video else ".png"))
        with temp.open("xb") as handle:
            handle.write(data)
        temp.replace(ticket)
    finally:
        temp.unlink(missing_ok=True)


def queue_image(folder, image, run, node, label):
    from danceflow_vibeflow.moves_workflow import checked_workflow

    name, title, kind, zoom, world, parents = node
    workflow = checked_workflow(dict(schema=1, id=run, node=name, title=title, label=label, kind=kind,
                                     zoom=zoom, world_xywh=world, parents=parents))
    if not workflow or image.width * image.height > MAX_PIXELS or image.mode not in ("RGB", "RGBA", "L"):
        raise ValueError("Unsupported workflow image")
    _write(folder, dict(kind="image", workflow=workflow), lambda stream: image.save(stream, format="PNG"))


def queue_movie(folder, path):
    source = Path(path)
    if (not source.name.lower().endswith(".mp4") or source.name.lower().endswith(".partial.mp4")
            or source.name.startswith(".") or not 0 < _ordinary(source).st_size <= MAX_MOVIE):
        raise ValueError("Expected a completed MP4")

    def copy(dest):
        with source.open("rb") as handle:
            if handle.read(12)[4:8] != b"ftyp":
                raise ValueError("Missing MP4 header")
            handle.seek(0)
            shutil.copyfileobj(handle, dest, 1024 * 1024)

    _write(folder, dict(kind="video"), copy)


def _replay_image(moves, history, path, workflow):
    from danceflow_vibeflow.moves_workflow import checked_workflow

    if not workflow or checked_workflow(workflow) != workflow:
        raise ValueError("Invalid zoom workflow")
    run, name = workflow["id"], workflow["node"]

    def existing():
        return next((f for f in history.workflow_frames("run/" + run)
                     if f.metadata["workflow"]["node"] == name and f.metadata["stage"] == "final"
                     and f.metadata["producer"] == PRODUCER and
                     f.metadata.get("workflow_role") in ("cached", "output")), None)

    with Image.open(path, formats=["PNG"]) as image:
        if image.width * image.height > MAX_PIXELS or image.mode not in ("RGB", "RGBA", "L"):
            raise ValueError("Unexpected queued image")
        frame = existing()
        if frame is None:
            if not moves.has_subscribers(producer=PRODUCER):
                raise RuntimeError("No live bitmap subscriber")
            fields = {k: workflow[k] for k in ("label", "title", "kind", "parents", "zoom", "world_xywh")
                      if k in workflow}
            with moves.workflow_scope(run, name, producer=PRODUCER, **fields):
                moves.publish_bitmap(image, "final", producer=PRODUCER, workflow_role="cached")
            frame = existing()
        if frame is None or frame.metadata["workflow"] != workflow:
            raise RuntimeError("No matching workflow readback")
        with Image.open(frame.path, formats=["PNG"]) as archived:
            if (archived.size != image.size or archived.mode != image.mode
                    or archived.tobytes() != image.tobytes()):
                raise RuntimeError("Archived pixels differ")
        return frame.id


def _replay_movie(moves, history, path, digest):
    def existing():
        before = None
        while batch := history.assets.recent(before=before, limit=100):
            for asset in batch:
                if asset.metadata["producer"] == PRODUCER and asset.metadata.get("sha256") == digest:
                    return asset
            before = batch[-1].id
        return None

    asset = existing()
    if asset is None:
        if not moves.has_subscribers(producer=PRODUCER, assets=True):
            raise RuntimeError("No live asset subscriber")
        if not moves.publish_file(path, producer=PRODUCER, kind="video", stage="final",
                                  name=f"zoom-{digest[:12]}.mp4"):
            raise RuntimeError("Movie delivery unconfirmed")
        asset = existing()
    if asset is None or _checksum(asset.path, MAX_MOVIE) != digest:
        raise RuntimeError("No matching movie readback")
    return asset.id


def _deliver(ticket, moves, history):
    if _ordinary(ticket).st_size > 16384:
        raise ValueError("Oversized zoom ticket")
    data = ticket.read_bytes()
    if sha256(data).hexdigest() != ticket.stem:
        raise ValueError("Zoom ticket changed")
    meta = json.loads(data)
    video = meta["kind"] == "video"
    if meta["kind"] not in ("image", "video"):
        raise ValueError("Unknown zoom ticket")
    path = ticket.with_suffix(".mp4" if video else ".png")
    digest = _checksum(path, MAX_MOVIE if video else 96 * 1024 * 1024)
    if digest != meta["sha256"]:
        raise ValueError("Queued payload changed")
    if video:
        with path.open("rb") as stream:
            if stream.read(12)[4:8] != b"ftyp":
                raise ValueError("Invalid movie")
        entry = _replay_movie(moves, history, path, digest)
    else:
        entry = _replay_image(moves, history, path, meta["workflow"])
    receipt = ticket.with_suffix(".sent")
    temp = ticket.with_suffix(".receipt-" + uuid4().hex)
    temp.write_text(json.dumps(dict(archive_id=entry, sha256=digest, kind=meta["kind"])), encoding="utf8")
    temp.replace(receipt)
    ticket.unlink()
    path.unlink()
    return entry


def replay(folder, moves, history):
    """Read complete tickets in generation order. Retain failures for inspection."""
    root = _folder(folder)
    lock = root / ".zoom-replay.lock"
    with lock.open("x") as file:
        file.write(str(os.getpid()))
    try:
        pending = (p for p in root.glob("*.json") if re.fullmatch("[a-f0-9]{64}", p.stem))
        return [_deliver(p, moves, history) for p in sorted(pending, key=lambda p: p.lstat().st_mtime_ns)]
    finally:
        lock.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--watch", action="store_true", help="Follow new tickets until Ctrl+C")
    args = parser.parse_args(argv)
    from danceflow_vibeflow import moves
    from danceflow_vibeflow.moves_receiver import History, history_directory

    try:
        folder = _folder(args.folder)
        if not moves.ensure_service(producer=PRODUCER):
            raise RuntimeError("Could not start VibeFlow producer")
        history = History(history_directory())
        end = time.monotonic() + 25
        while not all(moves.has_subscribers(producer=PRODUCER, assets=channel) for channel in (False, True)):
            if time.monotonic() >= end:
                raise RuntimeError("Run on the desktop with the VibeFlow tray")
            time.sleep(.25)
        while True:
            entries = replay(folder, moves, history)
            if entries:
                print("Verified VibeFlow archive entries", *entries, flush=True)
            if not args.watch:
                return 0
            time.sleep(2)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Zoom replay stopped ({exc}). Inspect the queue before resuming.\n")


if __name__ == "__main__":
    raise SystemExit(main())
