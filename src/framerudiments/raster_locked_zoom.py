"""Whole-frame RasterMoves prepass, exact nested viewport footprints and cadence."""

from math import isclose, log, log2
from bisect import bisect_right

from PIL import Image


def layer_for_zoom(zoom, first, step):
    if zoom < 1:
        return -1
    if zoom < first:
        return 0
    n = max(0, int(log(zoom / first, step)))
    if n and zoom < first * step**n:
        n -= 1
    return n + 1 if zoom < first * (step ** (n + 1)) else n + 2


def quick_fade(t):
    """Keep the whole interval but reveal 90% in its first half."""
    t = min(1.0, max(0.0, t))
    if t <= 0.5:
        x = 2 * t
        return 0.9 * x * x * (3 - 2 * x)
    x = 2 * t - 1
    return 0.9 + 0.1 * x * x * (3 - 2 * x)


class FullScreenCadence:
    """Index camera-only runs, including the next boundary, without rendering video."""

    def __init__(self, first, step, last):
        self.first, self.step, self.last = first, step, last
        self.starts = []
        self.levels = []
        self.cursor = 0

    def sample(self, frame, zoom_at):
        frame = min(frame, self.last)
        # The entry after this frame is needed to calculate its exact interval.
        # Each frame is evaluated at most once for this camera/time phase.
        while self.cursor <= self.last and (not self.starts or self.starts[-1] <= frame):
            level = layer_for_zoom(zoom_at(self.cursor), self.first, self.step)
            if not self.levels or self.levels[-1] != level:
                self.starts.append(self.cursor)
                self.levels.append(level)
            self.cursor += 1
        visit = bisect_right(self.starts, frame) - 1
        start, current = self.starts[visit], self.levels[visit]
        if current < 0:
            return current, 1.0, 1
        previous = self.levels[visit - 1] if visit else -1
        if previous > current:
            return current, 1.0, 1  # A finer tile cannot cover the zoomed-out view.
        if visit + 1 < len(self.starts):
            interval = self.starts[visit + 1] - start
        else:
            # The final level gets the preceding interval where available,
            # limited by the actual number of frames left in the project.
            prior = start - self.starts[visit - 1] if previous >= 1 else 16
            interval = min(max(1, prior), self.last - start + 1)
        if current == 0:
            # Do not make the opening cover handoff linger until the first deep step.
            interval = min(interval, 16)
        opacity = quick_fade((frame - start) / max(1, interval - 1)) if interval > 1 else 1.0
        return current, opacity, interval


def exact_strategy(source, size, camera, authored, *, project_blend_frames=0):
    """Keep existing explicit tiled controls and moving/oversized sources on their prior path."""
    cfg = camera["rastermoves_zoom"]
    mode = cfg.get("strategy", "auto")
    if mode == "timeline" or (mode == "auto" and any(
            "center" in row for row in authored.get("field_camera_timeline", {}).get("keyframes", ()))):
        return False
    from .raster_pan import PAN_KEYS
    planned = bool(PAN_KEYS & cfg.keys())
    can_pan = "lod_pan_window" in cfg
    if (can_pan and any(camera.get("field_camera_pan", (0,0)))
            and not isclose(camera.get("field_camera_zoom", 1), cfg["lod_target_zoom"], rel_tol=1e-12)):
        raise ValueError("RasterMoves camera may pan only at lod_target_zoom")
    if mode == "tiled" or (mode == "auto" and project_blend_frames and not planned):
        return False
    bitmap = not isinstance(source, Image.Image)
    w, h = (source.width, source.height)
    # Auto never materializes a Deep Zoom source. A bounded same-aspect
    # bitmap may opt into the exact path explicitly.
    invalid = (
        w * size[1] != h * size[0]
        or any(
            any(p.get(key, (0, 0)))
            for p in (camera, authored)
            for key in (("field_camera_drift",) if can_pan else ("field_camera_pan", "field_camera_drift"))
        )
        or (not can_pan and any(
            any(k.get("pan", (0, 0))) for k in authored.get("field_camera_timeline", {}).get("keyframes", ())
        ))
        or tuple(camera.get("field_camera_anchor", (0, 0)))
        != tuple(authored.get("field_camera_anchor", (0, 0)))
        or any(abs(x) > 0.5 for x in camera.get("field_camera_anchor", (0, 0)))
        or camera.get("field_camera_border", "transparent") != "transparent"
    )
    step = cfg.get("depth_step", 2)
    legacy = (
        not float(step).is_integer()
        or bool(
            cfg.keys()
            & {
                "tile_size",
                "context_pad",
                "seam_blend",
                "lod_blend",
                "lod_region_pixels",
                "lod_detail_gain",
                "lod_overlay_opacity",
                "lod_overlay_detail",
                "lod_blend_frames",
                "structure_lock",
                "structure_radius",
            }
        )
        or cfg.get("lod_feedback_mode", "full") != "full"
        or cfg.get("lod_composite", "replace") != "replace"
        or cfg.get("mix", 1) != 1
        or bool(cfg.get("upscale", {}).keys() & {"width", "height", "long_edge"})
        or cfg.get("upscale", {}).get("scale", step) != step
    )
    if planned and (invalid or legacy or bitmap):
        raise ValueError("RasterMoves depth targets and pan windows need an in-memory, same-aspect "
                         "coverage camera with a fixed anchor and no drift or legacy overrides")
    if mode == "exact" and (invalid or legacy):
        raise ValueError(
            "RasterMoves exact strategy needs an in-image locked camera, matching aspect and integer "
            "depth step without tiled sizing, fade or display-blend overrides"
        )
    return not invalid and not legacy and (not bitmap or mode == "exact")


def crop_view(image, size, width, anchor):
    """Sample the same world rectangle for both sides of every handoff."""
    w, h = (min(image.width, width[0]), min(image.height, width[1]))
    x, y = ((dim - n) * (0.5 + a) for dim, n, a in zip(image.size, (w, h), anchor))
    return image.resize(
        size, Image.Resampling.LANCZOS, box=(x, y, min(image.width, x + w), min(image.height, y + h))
    )


def first_handoff(source, size, config):
    dw = config.get("depth_step", 2)
    inferred = max(source.width * dw / size[0], source.height * dw / size[1])
    return config.get("lod_first_zoom", inferred)


def crop_parent(previous, size, step, anchor):
    # Exact parent sample. Subpixel anchor selection uses the camera's own
    # fixed rectangle; no pan or zoom command is sent to the model.
    return crop_view(previous, size, (previous.width / step, previous.height / step), anchor)


def distance_fallback(zoom, first, step, level):
    if level <= 0:
        return 1.0
    return quick_fade(log2(zoom / (first * step ** (level - 1))) / log2(step))
