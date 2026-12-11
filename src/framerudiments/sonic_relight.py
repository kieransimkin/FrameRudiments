"""Camera-space relighting of native geometry AOVs, never inferred from RGB."""

from pathlib import Path
from types import SimpleNamespace
import math

import numpy as np
from PIL import Image, ImageColor

from .colour_aov import read_exr, scene_linear_to_srgb8, srgb8_to_scene_linear
from .io import fields, number
from .solid_spatial_aov import render_solid_aov
from .solid_spatial_renderers import SolidSpatialRenderer
from .sonic_stage_track import StageTrack

_LAMPS = ("near", "far", "rim")
_STAGE = {**{name: (1.0, 0.0, 2.0) for name in _LAMPS}, "sweep": (0.0, -180.0, 180.0)}
_DEFAULT = {
    "near": ("#ff905e", [-0.9, 0.2, 0.6], "mid", 0.20),
    "far": ("#2acbff", [0.75, 0.1, 0.65], "low", 0.18),
    "rim": ("#f2a3ff", [0.1, -0.75, 0.45], "high", 0.12),
}
_BANDS = ("low", "mid", "high")


def _vector(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("Relight direction needs three camera-space components")
    axis = np.asarray([number(v, "Relight direction component") for v in value], dtype=np.float64)
    # Scale first, so finite very large or tiny vectors do not overflow or underflow.
    m = np.max(np.abs(axis))
    if not m:
        raise ValueError("Relight direction cannot be zero")
    axis /= m
    return axis / np.linalg.norm(axis)


def _fraction(value, name):
    return number(value, name, minimum=0, maximum=1)


def _depth_interval(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("Relight depth range needs two positive camera distances")
    lo, hi = (number(v, "Relight camera depth", minimum=0) for v in value)
    if not 0 < lo < hi:
        raise ValueError("Relight depth range must be positive and increasing")
    return lo, hi


def _validate_aov(aov, size):
    if aov.size != size:
        raise ValueError("Relight AOV size must exactly match its layer bounds")
    if aov.colour_space != "Linear-sRGB" or aov.depth is None or aov.normals is None:
        raise ValueError("Relight requires Linear-sRGB and real Z / N.X / N.Y / N.Z AOVs")
    if np.any((aov.depth > 0) & ~np.any(aov.normals != 0, axis=-1)):
        raise ValueError("Relight visible surfaces require nonzero normals")


def _protect(project, config, size):
    width, height = size
    ref = None
    if "protect_mask" in config:
        ref = project.ref(config["protect_mask"])
        if Path(ref["path"]).suffix.lower() != ".png":
            raise ValueError("Relight protection matte must be a PNG")
        with Image.open(ref["path"]) as src:
            if src.format != "PNG" or src.size != size:
                raise ValueError("Relight protection PNG must exactly match its layer bounds")
            mask = np.asarray(src.convert("L"), dtype=np.float32) / 255
    else:
        mask = np.zeros((height, width), dtype=np.float32)
    rectangles = config.get("protected", [])
    if not isinstance(rectangles, list):
        raise ValueError("Relight protected regions must be a list")
    for rect in rectangles:
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            raise ValueError("Relight protected region needs [left, top, right, bottom]")
        x0, y0, x1, y1 = (_fraction(value, "Relight protected boundary") for value in rect)
        if x0 >= x1 or y0 >= y1:
            raise ValueError("Relight protected region must have positive area")
        mask[math.floor(y0 * height) : math.ceil(y1 * height), math.floor(x0 * width) : math.ceil(x1 * width)] = 1
    return mask, ref


def _rgb(value):
    if not isinstance(value, str):
        raise ValueError("Relight lamp colour must be a CSS colour")
    rgb = ImageColor.getcolor(value, "RGB")
    return srgb8_to_scene_linear(np.asarray([[rgb]], dtype=np.uint8))[0, 0]


class RelightSet:
    """Keep the beauty image, depth, and normals in the same camera and sample."""

    def __init__(self, project, config, track, names, size):
        fields(
            config,
            {"native", "aov", "depth_range", "lights", "protected", "protect_mask", "reactive"},
            "relight-the-set",
        )
        if ("native" in config) == ("aov" in config):
            raise ValueError("Relight needs exactly one native mesh or pinned EXR AOV")
        self.size = size
        self.reactive = config.get("reactive", True)
        if type(self.reactive) is not bool:
            raise ValueError("Relight reactive must be a boolean")
        self.mask, mask_ref = _protect(project, config, size)
        self.depth_range = _depth_interval(config.get("depth_range", [2.7, 4.7]))
        self.stage = StageTrack(project, track, _STAGE)
        self.depth_cache = self.still = self.renderer = None
        self.animated = False
        if "native" in config:
            native = config["native"]
            fields(native, {"style", "animate"}, "relight native geometry")
            self.animated = native.get("animate", False)
            if type(self.animated) is not bool:
                raise ValueError("Relight native animate must be a boolean")
            style = dict(
                geometry="torus",
                camera_distance=3.6,
                rotation=-31,
                orbit=13,
                rings=14,
                segments=30,
                background="#0a1428",
                colours=["#596882", "#3f5268", "#53677e"],
                ambient=0.42,
                light_colour="#7182a5",
                fog=0,
                glow=0,
            )
            custom = native.get("style", {})
            if not isinstance(custom, dict):
                raise ValueError("Relight native style needs an object")
            style.update(custom)
            if style["fog"] or style["glow"]:
                raise ValueError("Relight native reads pre-fog/pre-glow geometry; set fog and glow to zero")
            self.renderer = SolidSpatialRenderer(size, style)
            if not self.animated:
                self.still = self._native(0.0)
            geometry = dict(producer="native-depth-tested-solid", style=style, animate=self.animated)
        else:
            ref = project.ref(config["aov"])
            self.still = read_exr(ref["path"], sha256=ref["sha256"])
            geometry = dict(producer="pinned-camera-aov-still", file=ref)
        if self.still is not None:
            _validate_aov(self.still, size)
            self.depth_cache = self._surfaces(self.still)
        self.lamps = {}
        lights = config.get("lights", {})
        fields(lights, set(_LAMPS), "Relight lights")
        for name, (color, direction, band, base) in _DEFAULT.items():
            row = lights.get(name, {})
            fields(row, {"colour", "direction", "band", "peak_lane", "base", "gain", "decay_seconds"}, "Relight lamp")
            lane = row.get("peak_lane")
            band = row.get("band", band)
            if lane is not None and (not isinstance(lane, str) or lane not in names):
                raise ValueError("Relight peak_lane must name a configured peak track")
            if band is not None and band not in _BANDS:
                raise ValueError("Relight band must be low, mid, high or null")
            css = row.get("colour", color)
            self.lamps[name] = dict(
                colour=_rgb(css),
                direction=_vector(row.get("direction", direction)),
                band=_BANDS.index(band) if band is not None else None,
                peak=names.index(lane) if lane is not None else None,
                base=number(row.get("base", base), "Relight base", minimum=0, maximum=2),
                gain=number(row.get("gain", 1.2), "Relight gain", minimum=0, maximum=4),
                decay=number(row.get("decay_seconds", 0.23), "Relight peak decay", minimum=0.001, maximum=3),
            )
        self.start = project.start_sample / project.sample_rate
        self.evidence = dict(
            geometry=geometry,
            depth_range=list(self.depth_range),
            normals="camera space, normalized per visible pixel",
            irradiance="linear RGB; depth weighting, Lambert orientation and silhouette rim",
            protect_mask=mask_ref,
            stage_track=self.stage.evidence,
            reactive=self.reactive,
        )

    def _native(self, t):
        frame = SimpleNamespace(context=SimpleNamespace(output_seconds=t), values=(0.0, 0.0))
        return render_solid_aov(self.renderer, frame)

    def _surfaces(self, aov):
        z, n = aov.depth, aov.normals
        # Normal normalization is scale-first even for finite, non-unit input.
        scale = np.max(np.abs(n), axis=-1, keepdims=True)
        n = np.divide(n, scale, out=np.zeros_like(n), where=scale != 0)
        length = np.sqrt(np.sum(n * n, axis=-1, keepdims=True))
        n = np.divide(n, length, out=n, where=length != 0)
        lo, hi = self.depth_range
        depth = np.clip((z - lo) / (hi - lo), 0.0, 1.0)
        depth = depth * depth * (3 - 2 * depth)
        valid = (z > 0) * (1.0 - self.mask)
        edge = (1 - np.abs(n[..., 2])) ** 2
        return n, valid, (1 - depth, depth, edge)

    def camera_aov(self, source_seconds):
        if self.still is not None:
            return self.still
        return self._native(max(0.0, source_seconds - self.start))

    def draw(self, canvas, ctx, bands, active):
        t = ctx.source_seconds
        aov = self.camera_aov(t)
        n, valid, weights = self.depth_cache if self.depth_cache is not None else self._surfaces(aov)
        phase = self.stage.at(t)
        rgb = aov.rgb.copy()
        report = {}
        angle = math.radians(phase["state"]["sweep"])
        c, s = math.cos(angle), math.sin(angle)
        for (name, lamp), weight in zip(self.lamps.items(), weights):
            peak = max(
                (power * math.exp(-age / lamp["decay"]) for index, age, power in active if index == lamp["peak"]),
                default=0.0,
            )
            band = bands[lamp["band"]] if lamp["band"] is not None else 0.0
            response = (band + peak) if self.reactive else 0.0
            strength = phase["state"][name] * (lamp["base"] + lamp["gain"] * response)
            x, y, z = lamp["direction"]
            facing = np.maximum(0, n[..., 0] * (c * x + s * z) + n[..., 1] * y + n[..., 2] * (c * z - s * x))
            illumination = valid * weight * facing * strength
            rgb += illumination[..., None] * lamp["colour"]
            report[name] = dict(strength=float(strength), band=float(band), peak=float(peak))
        rgba = np.empty((self.size[1], self.size[0], 4), dtype=np.uint8)
        rgba[..., :3] = scene_linear_to_srgb8(rgb, tone_map="clip")
        rgba[..., 3] = 255 if aov.alpha is None else np.rint(aov.alpha * 255).astype(np.uint8)
        canvas.alpha_composite(Image.fromarray(rgba))
        return dict(scene=phase, lights=report, visible_pixels=int(np.count_nonzero(aov.depth > 0)))
