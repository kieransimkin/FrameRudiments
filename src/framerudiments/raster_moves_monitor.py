"""VibeFlow tray registration for generative zoom workflows.

No renderer, prompt, checkpoint or model choice is changed. The FrameRudiments producer owns its own socket.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import logging
import os
import time
from uuid import uuid4

from .asset_ipc import asset_job

_run = ContextVar("framerudiments_zoom_run", default=None)
_node = ContextVar("framerudiments_zoom_node", default=None)
log = logging.getLogger(__name__)
LABEL = "FrameRudiments · Generative zoom"


def monitored_zoom(function):
    @wraps(function)
    @asset_job("generative-zoom")
    def wrapped(*args, **kwargs):
        if _run.get() is not None:
            return function(*args, **kwargs)
        token = _run.set(os.environ.get("RASTERMOVES_WORKFLOW_ID") or uuid4().hex)
        try:
            try:
                from danceflow_vibeflow.moves import ensure_service, has_subscribers
                service = ensure_service(producer="FrameRudiments")
                if service is None:
                    log.warning("VibeFlow producer unavailable. Zoom will continue locally.")
                elif getattr(service, "tray_monitor", None) is not None:
                    deadline = time.monotonic() + 5
                    while not has_subscribers(producer="FrameRudiments"):
                        if time.monotonic() >= deadline:
                            log.warning("No VibeFlow bitmap subscriber after auto-start. Check the "
                                        "desktop startup lock and local pipe or use desktop replay.")
                            break
                        time.sleep(.1)
            except ImportError:
                log.warning("VibeFlow is missing from the zoom producer environment.")
            return function(*args, **kwargs)
        finally:
            _run.reset(token)
    return wrapped


def anchor_id(branch, zoom):
    return "anchor:root" if zoom == 1 else f"anchor:{branch}:{zoom}x"


def anchor_parent(branch, zoom):
    return () if zoom == 1 else (anchor_id(branch, zoom // 2),)


def anchor_node(depth):
    return image_node(anchor_id(depth.branch, depth.zoom), f"{depth.branch.title()} · {depth.zoom}× anchor",
                      "anchor", depth.zoom, depth.world_bounds(), anchor_parent(depth.branch, depth.zoom))


def region_id(prefix, zoom, xywh):
    # World-registered regions retain their identity between guide and matched
    # refinement; integer coordinates are not enough at deep zoom levels.
    from hashlib import sha256
    suffix = sha256(",".join(format(float(v), ".15g") for v in xywh).encode()).hexdigest()[:16]
    return f"{prefix}:{zoom}x:{suffix}"


def registered_anchor_id(tile, anchors):
    # The default two-branch example shares its root. Layer order at a depth is
    # left then right (the single-branch zoom-out has only left).
    siblings = [t for t in anchors if t.zoom == tile.zoom]
    branch = "left" if siblings[0] is tile else "right"
    return anchor_id(branch, tile.zoom)


@contextmanager
def image_node(node, title, kind, zoom, world_xywh, parents=()):
    run = _run.get()
    if run is None:
        yield
        return
    try:
        from danceflow_vibeflow.moves import workflow_scope
    except ImportError:
        yield
        return
    fields = (node, title, kind, zoom, tuple(float(v) for v in world_xywh), tuple(parents))
    token = _node.set(fields)
    try:
        with workflow_scope(run, node, label=LABEL, title=title, kind=kind, parents=parents,
                            zoom=zoom, world_xywh=fields[4], producer="FrameRudiments"):
            yield
    finally:
        _node.reset(token)


@contextmanager
def child_node(suffix, title, kind="detail", *, world_xywh=None):
    current = _node.get()
    if current is None:
        yield
        return
    node, _, _, zoom, world, _ = current
    with image_node(node + ":" + suffix, title, kind, zoom, world if world_xywh is None else world_xywh, (node,)):
        yield


def interested():
    if _node.get() is None:
        return False
    try:
        from danceflow_vibeflow.moves import has_subscribers
        return has_subscribers(producer="FrameRudiments")
    except ImportError:
        return False


def emit(image, stage="working", *, role="intermediate", **fields):
    if interested():
        from danceflow_vibeflow.moves import publish_bitmap
        publish_bitmap(image, stage, producer="FrameRudiments", workflow_role=role, **fields)


def emit_output(image, *, cached=False):
    """Publish a verified workflow output, chunking very large canvases.

    Without subscribers this is copy-free unless the user enabled replay.
    A large live output is represented
    by exact, disjoint registered tiles rather than a second huge PNG buffer.
    """
    if not interested():
        if _node.get() and os.environ.get("FRAMERUDIMENTS_ZOOM_OUTBOX"):
            try:
                from .zoom_tray import outbox, queue_image
                folder = outbox()
                if folder:
                    queue_image(folder, image, _run.get(), _node.get(), LABEL)
            except Exception as exc:
                log.warning("Zoom preview not queued (%s). Output retained", type(exc).__name__)
        return
    role = "cached" if cached else "output"
    w, h = image.size
    edge = 2048
    if w * h <= edge * edge:
        emit(image, "final", role=role)
        return
    count = ((w + edge - 1)//edge)*((h + edge - 1)//edge)
    index = 0
    for y in range(0, h, edge):
        for x in range(0, w, edge):
            r, b = min(x + edge, w), min(y + edge, h)
            index += 1
            with image.crop((x, y, r, b)) as tile:
                emit(tile, "final" if index == count else "tile", role=role, canvas=[w,h], rect=[x,y,r-x,b-y],
                     tile_index=index, tile_count=count)


def emit_file(path, *, cached=False):
    if interested() or (_node.get() and os.getenv("FRAMERUDIMENTS_ZOOM_OUTBOX")
                        and os.getenv("FRAMERUDIMENTS_ASSETS") != "0"):
        from PIL import Image
        with Image.open(path) as image:
            emit_output(image, cached=cached)
