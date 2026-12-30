"""FrameRudiments' local asset publisher, using the released VibeFlow transport.

Only explicitly generated outputs are published. No filesystem watcher, input
file scraping, global write interception, or network listener is introduced.
"""
from __future__ import annotations

from contextvars import ContextVar
from functools import wraps
import logging
import mimetypes
import os
from pathlib import Path
import stat
from uuid import uuid4

PRODUCER = "FrameRudiments"
log = logging.getLogger(__name__)
_seen = ContextVar("framerudiments_published_assets", default=None)
_progress_unavailable = False


def _moves():
    try:
        from danceflow_vibeflow import moves
        return moves
    except ImportError:
        # A development checkout can still diagnose/render without telemetry.
        # The released FrameRudiments package requires VibeFlow.
        return None
    except Exception as exc:
        log.warning("VibeFlow unavailable (%s); output retained", type(exc).__name__)
        return None


def start():
    moves = _moves()
    if moves is not None:
        try:
            return moves.ensure_service(producer=PRODUCER)
        except Exception as exc:
            log.warning("Producer monitoring failed (%s); output retained", type(exc).__name__)
    return None


def asset_job(operation):
    """Start this producer on operation entry; share job IDs and deduplicate writes."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            moves = _moves()
            if moves is None:
                return function(*args, **kwargs)
            if _seen.get() is not None:
                return function(*args, **kwargs)
            token = _seen.set({})
            try:
                return moves.bitmap_job(operation, producer=PRODUCER)(function)(*args, **kwargs)
            finally:
                _seen.reset(token)
        return wrapped
    return decorate


def _kind(path):
    suffix = path.suffix.lower()
    if suffix in {".exr", ".hdr"}:
        return "image-aov"
    if suffix in {".otio", ".otioz"}:
        return "timeline"
    if suffix in {".usd", ".usda", ".usdc", ".usdz", ".gltf", ".glb", ".obj"}:
        return "scene"
    if suffix in {".srt", ".ass", ".vtt", ".lrc", ".cue"}:
        return "captions"
    if suffix in {".mid", ".midi"}:
        return "midi"
    if suffix in {".npy", ".npz"}:
        return "array"
    media = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return media.split("/", 1)[0] if media.startswith(("image/", "video/", "audio/")) else "data"


def _signature(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or path.is_symlink():
        return None
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def asset_file(path, *, kind=None, stage="final", name=None):
    """Publish a completed regular file of any type after its writer has closed.

    The renderer remains authoritative. Transport errors do not invalidate a
    generated asset. Offline copies of final MP4s require explicit opt-in.
    """
    moves = _moves() if os.environ.get("FRAMERUDIMENTS_ASSETS") != "0" else None
    if moves is None:
        return False
    try:
        moves.ensure_service(producer=PRODUCER)
        live = moves.has_subscribers(producer=PRODUCER, assets=True)
        if not live and not (stage == "final" and os.getenv("FRAMERUDIMENTS_ZOOM_OUTBOX")):
            return False
        path = Path(path).absolute()
        # Never expose private staging paths or temporary partial outputs.
        if any(part.startswith(".") for part in path.parts):
            return False
        if path.suffix.lower() in {".part", ".partial", ".tmp", ".lock"}:
            return False
        if not live:
            if path.suffix.lower() == ".mp4" and kind in (None, "video"):
                from .zoom_tray import outbox, queue_movie
                queue_movie(outbox(), path)
            return False
        signature = _signature(path)
        if signature is None:
            return False
        seen = _seen.get()
        key = os.path.normcase(str(path))
        if seen is not None and seen.get(key) == signature:
            return True
        sent = moves.publish_file(path, producer=PRODUCER, kind=kind or _kind(path), stage=stage, name=name)
        if sent and seen is not None:
            seen[key] = signature
            # Keep job-local duplicate suppression bounded.
            if len(seen) > 8192:
                seen.pop(next(iter(seen)))
        return bool(sent)
    except Exception as exc:
        log.warning("Asset monitoring failed (%s); output retained", type(exc).__name__)
        return False


def asset_bytes(data, *, name, kind="data", stage="final", media_type=None):
    """Publish an immutable in-memory asset without first creating a file."""
    moves = _moves() if os.environ.get("FRAMERUDIMENTS_ASSETS") != "0" else None
    if moves is None:
        return False
    try:
        moves.ensure_service(producer=PRODUCER)
        return moves.publish_bytes(data, name=name, producer=PRODUCER, kind=kind, stage=stage, media_type=media_type)
    except Exception as exc:
        log.warning("Asset monitoring failed (%s)", type(exc).__name__)
        return False


def asset_bitmap(image, stage="working", **fields):
    """Publish a generated frame/tile as a PNG on the existing moves channel."""
    moves = _moves()
    if moves is None:
        return
    try:
        moves.ensure_service(producer=PRODUCER)
        if moves.has_subscribers(producer=PRODUCER):
            moves.publish_bitmap(image, stage, producer=PRODUCER, **fields)
    except Exception as exc:
        log.warning("Bitmap monitoring failed (%s)", type(exc).__name__)


def frame_output(image, frame, *, final=True):
    """Keep distinct animation frames separate from mosaic fragments in VibeFlow."""
    asset_bitmap(image, "final" if final else "working", phase="render-frame", frame_index=int(frame),
                 pass_id=f"frame-{int(frame)}")


def save_image(image, path, *args, **kwargs):
    """Preserve Pillow save semantics; publish only after the file is complete."""
    result = image.save(path, *args, **kwargs)
    if isinstance(path, (str, os.PathLike)):
        asset_file(path, kind="image")
    return result


def asset_directory(directory):
    """Publish files in a newly committed output directory, not arbitrary input trees.

    Used at atomic directory-rename boundaries for native subprocess writers.
    Never follow links or descend into dot directories.
    """
    moves = _moves() if os.environ.get("FRAMERUDIMENTS_ASSETS") != "0" else None
    if moves is None:
        return
    try:
        moves.ensure_service(producer=PRODUCER)
        if not moves.has_subscribers(producer=PRODUCER, assets=True):
            return
        root = Path(directory)
        if root.is_symlink() or not root.is_dir():
            return
        for parent, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(parent) / d).is_symlink())
            for name in sorted(names):
                path = Path(parent) / name
                if not name.startswith(".") and not path.is_symlink():
                    asset_file(path)
    except Exception as exc:
        log.warning("Asset directory monitoring failed (%s)", type(exc).__name__)


class ProgressCue:
    """Stable measured CUE updates; never make telemetry a render prerequisite.

    VibeFlow 0.3.4 supports progress cards. Older producer/tray versions keep
    their bitmap/asset transport; do not simulate progress or start a new tray.
    """
    def __init__(self, subject):
        self.subject = subject
        self.update_id = uuid4().hex
        self.revision = 0

    def report(self, state, value, maximum):
        global _progress_unavailable
        try:
            from danceflow_vibeflow.cues import publish_cue
            publish_cue(producer=PRODUCER, kind="render.progress",
                        subject=self.subject, summary=f"{value}/{maximum} frames · {state}",
                        evidence="measurement", progress={
                            "update_id": self.update_id, "revision": self.revision,
                            "state": state, "value": value, "maximum": maximum})
        except (ImportError, TypeError):
            if not _progress_unavailable:
                log.warning("VibeFlow progress cards unavailable; use a matching 0.3.4+ producer and tray.")
                _progress_unavailable = True
        except Exception as exc:
            log.warning("Progress monitoring failed (%s); rendering continues", type(exc).__name__)
        finally:
            self.revision += 1


def generated_frame_array(pixels, frame):
    """Convert a completed native float RGB frame for a live subscriber only."""
    moves = _moves()
    if moves is None:
        return
    try:
        moves.ensure_service(producer=PRODUCER)
        if moves.has_subscribers(producer=PRODUCER):
            import numpy as np
            from PIL import Image
            with Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8)) as image:
                frame_output(image, frame)
    except Exception as exc:
        log.warning("Native frame monitoring failed (%s); output retained", type(exc).__name__)
