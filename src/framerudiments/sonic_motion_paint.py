"""Causal, motion-vector advected paint on pinned prepared footage."""

from bisect import bisect_right
from hashlib import sha256 as digest_bytes
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .io import fields, number, read_json
from .sonic_club_footage import PreparedClubFootage

FLOW_SCHEMA = "framerudiments.motion-paint-flow.v1"
CONVENTION = "current-to-previous; xy; prepared-frame pixels; float16 little endian"
MAX_GRID = 98_304
MAX_BYTES = 128 * 1024 * 1024
MAX_COMPONENT = 64
CHECKPOINTS = 32


def grid_budget(width, height, frames):
    count = width * height * frames * 4
    if width * height > MAX_GRID or count > MAX_BYTES:
        raise ValueError("Motion Paint exceeds its flow pixel/byte budget; use a smaller or shorter proxy")
    return count


def advect(previous, x, y, flow, strength):
    """Gather premultiplied paint density at the backward-map coordinates."""
    if not strength:
        return previous.copy()
    h, w = previous.shape
    qx = x + flow[:, :, 0].astype(np.float32) * strength
    qy = y + flow[:, :, 1].astype(np.float32) * strength
    valid = (qx >= 0) & (qy >= 0) & (qx <= w - 1) & (qy <= h - 1)
    qx = np.clip(qx, 0, w - 1)
    qy = np.clip(qy, 0, h - 1)
    left, top = qx.astype(np.int32), qy.astype(np.int32)
    right, bottom = np.minimum(left + 1, w - 1), np.minimum(top + 1, h - 1)
    kx, ky = qx - left.astype(np.float32), qy - top.astype(np.float32)
    return (
        (previous[top, left] * (1 - kx) + previous[top, right] * kx) * (1 - ky)
        + (previous[bottom, left] * (1 - kx) + previous[bottom, right] * kx) * ky
    ) * valid


class MotionPaint:
    def __init__(self, project, config, names, events, start, end):
        fields(
            config,
            {
                "footage",
                "flow",
                "transport",
                "half_life",
                "deposit",
                "peak_gain",
                "peak_lanes",
                "peak_release",
                "threshold",
                "motion_floor",
                "plate_gain",
                "show_footage",
            },
            "motion paint",
        )
        if not {"footage", "flow"}.issubset(config):
            raise ValueError("Motion Paint needs both footage and flow pins")
        self.start = start
        self.footage = PreparedClubFootage(
            project, dict(manifest=config["footage"], edge="error", fit="contain")
        )
        self.w, self.h = self.footage.width, self.footage.height
        self.size = self.w, self.h
        self.fps = float(self.footage.rate)
        frames = len(self.footage.refs)
        if end - start > frames / self.fps + 1e-9:
            raise ValueError("Motion Paint requires prepared footage for the entire source excerpt")
        count = grid_budget(self.w, self.h, frames)
        manifest = project.ref(config["flow"])
        if manifest["bytes"] > 16384:
            raise ValueError("Motion Paint flow manifest exceeds 16 KiB")
        data = read_json(manifest["path"])
        fields(
            data,
            {"schema", "footage_sha256", "frames", "width", "height", "convention", "producer", "vectors"},
            "motion paint flow",
        )
        if (
            data.get("schema") != FLOW_SCHEMA
            or data.get("convention") != CONVENTION
            or data.get("footage_sha256") != self.footage.evidence["manifest"]["sha256"]
            or data.get("frames") != frames
            or (data.get("width"), data.get("height")) != self.size
        ):
            raise ValueError(
                "Motion Paint flow identity, geometry or direction differs from the pinned footage"
            )
        if not isinstance(data.get("producer"), str) or not 1 <= len(data["producer"]) <= 120:
            raise ValueError("Motion Paint flow needs a bounded producer name")
        binary = data.get("vectors")
        fields(binary, {"path", "sha256"}, "motion paint vector pin")
        if not isinstance(binary.get("path"), str) or not binary["path"]:
            raise ValueError("Motion Paint vectors need a pinned payload path")
        vector_path = Path(manifest["path"]).parent / binary["path"]
        ref = project.ref(dict(binary, path=str(vector_path.resolve())))
        if ref["bytes"] != count:
            raise ValueError("Motion Paint vector payload has the wrong byte count")
        shared = getattr(project, "_motion_paint_flow_cache", None)
        if shared is None or shared[0] != ref["sha256"]:
            with Path(ref["path"]).open("rb") as stream:
                raw = stream.read(count + 1)
            if len(raw) != count or digest_bytes(raw).hexdigest() != ref["sha256"]:
                raise ValueError("Motion Paint vectors changed during load")
            vectors = np.frombuffer(raw, dtype="<f2").reshape((frames, self.h, self.w, 2))
            for frame in vectors:
                if not np.isfinite(frame).all() or np.max(np.abs(frame)) > MAX_COMPONENT:
                    raise ValueError("Motion Paint vectors are non-finite or exceed 64 pixels per step")
            if np.any(vectors[0]):
                raise ValueError("Motion Paint first-frame vectors must be zero")
            project._motion_paint_flow_cache = ref["sha256"], vectors
        else:
            vectors = shared[1]
            if vectors.shape != (frames, self.h, self.w, 2):
                vectors = vectors.reshape((frames, self.h, self.w, 2))
            if np.any(vectors[0]):
                raise ValueError("Motion Paint first-frame vectors must be zero")
        self.flow = vectors
        self.transport = number(config.get("transport", 1), "Motion Paint transport", minimum=0, maximum=2)
        half_life = number(config.get("half_life", 0.45), "Motion Paint half_life", minimum=0.05, maximum=2)
        self.decay = 0.5 ** (1 / (self.fps * half_life))
        self.deposit = number(config.get("deposit", 0.22), "Motion Paint deposit", minimum=0, maximum=1)
        self.peak_gain = number(config.get("peak_gain", 0.76), "Motion Paint peak gain", minimum=0, maximum=1)
        self.release = number(
            config.get("peak_release", 0.16), "Motion Paint peak release", minimum=0.02, maximum=0.75
        )
        self.threshold = number(
            config.get("threshold", 0.22), "Motion Paint threshold", minimum=0, maximum=0.95
        )
        self.floor = number(
            config.get("motion_floor", 0.2), "Motion Paint motion floor", minimum=0, maximum=8
        )
        self.plate_gain = number(
            config.get("plate_gain", 0.65), "Motion Paint plate_gain", minimum=0, maximum=1
        )
        self.show_footage = config.get("show_footage", True)
        if type(self.show_footage) is not bool:
            raise ValueError("Motion Paint show_footage must be boolean")
        lanes = config.get("peak_lanes", list(names))
        if (
            not isinstance(lanes, list)
            or any(not isinstance(x, str) for x in lanes)
            or len(set(lanes)) != len(lanes)
            or not set(lanes).issubset(names)
        ):
            raise ValueError("Motion Paint peak_lanes must be unique configured peak names")
        self.events = tuple(
            (t, strength) for t, index, strength in events if names[index] in lanes and t >= start
        )
        self.times = tuple(t for t, _ in self.events)
        self.y, self.x = np.indices((self.h, self.w), dtype=np.float32)
        empty = np.zeros((self.h, self.w), dtype=np.float32)
        self.stride = max(1, math.ceil(frames / CHECKPOINTS))
        self.checkpoints = {-1: empty}
        self.current = (-1, empty)
        self.evidence = dict(
            footage=self.footage.evidence,
            flow_manifest=manifest,
            vector_payload=ref,
            vector_producer=data["producer"],
            convention=CONVENTION,
            transport=self.transport,
            source_start=start,
            checkpoint_stride=self.stride,
            peak_lanes=lanes,
            boundary="outside field is transparent; excerpt repeats restart the paint",
        )

    def pulse(self, index):
        now = self.start + index / self.fps
        hi = bisect_right(self.times, now + 1e-9)
        lo = bisect_right(self.times, now - self.release)
        value = max(
            (strength * max(0, 1 - (now - at) / self.release) ** 2 for at, strength in self.events[lo:hi]),
            default=0,
        )
        return min(1, value)

    def update(self, previous, index):
        flow = self.flow[index]
        plate = self.footage._cached(index, self.size)
        light = np.asarray(plate.convert("L"), dtype=np.float32) / 255
        mask = np.clip((light - self.threshold) / (1 - self.threshold), 0, 1)
        if self.floor:
            motion = np.hypot(flow[:, :, 0].astype(np.float32), flow[:, :, 1].astype(np.float32))
            mask *= np.clip((motion - self.floor) * 1.8, 0, 1)
        fresh = mask * min(1, self.deposit + self.peak_gain * self.pulse(index))
        carried = advect(previous, self.x, self.y, flow, self.transport) * self.decay
        return fresh + carried * (1 - fresh)

    def state(self, index):
        current, value = self.current
        if index < current or index - current >= self.stride:
            cached = max(i for i in self.checkpoints if i <= index)
            if index < current or cached > current:
                current, value = cached, self.checkpoints[cached]
        for frame in range(current + 1, index + 1):
            value = self.update(value, frame)
            if (frame + 1) % self.stride == 0:
                self.checkpoints.setdefault(frame, value)
        self.current = index, value
        return value

    def draw(self, canvas, now, palette):
        index = self.footage.index(now - self.start)
        density = self.state(index)
        shape = self.size
        plate = Image.new("RGBA", shape)
        if self.show_footage:
            original = self.footage._cached(index, shape)
            plate = Image.blend(Image.new("RGBA", shape, (0, 0, 0, 255)), original, self.plate_gain)
        beam = Image.fromarray(np.rint(np.clip(density, 0, 1) * 255).astype(np.uint8))
        for mask, colour in ((beam.filter(ImageFilter.GaussianBlur(3.0)), palette[1]), (beam, palette[0])):
            ink = Image.new("RGBA", shape, colour)
            ink.putalpha(mask.point(lambda alpha: alpha * colour[3] // 255))
            plate.alpha_composite(ink)
        scale = min(canvas.width / self.w, canvas.height / self.h)
        size = max(1, round(self.w * scale)), max(1, round(self.h * scale))
        plate = plate.resize(size, Image.Resampling.LANCZOS)
        canvas.alpha_composite(plate, ((canvas.width - size[0]) // 2, (canvas.height - size[1]) // 2))
        return dict(
            footage_frame=index,
            peak_envelope=self.pulse(index),
            transport=self.transport,
            paint_mass=float(density.sum(dtype=np.float64)),
        )
