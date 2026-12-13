"""Source-clocked hierarchical cutout sprites for the offline compositor."""

from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass
import math

from PIL import Image

from .io import fields, number
from .keyframes import sample_envelope, validate_envelope
from .transforms import MAX_TRANSFORM_PIXELS, place_rgba


def _identifier(value, description):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{description} needs a nonempty name")
    return value


def _pair(value, name):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{name} needs two coordinates")
    return tuple(number(coordinate, name) for coordinate in value)


def _channel(value):
    if isinstance(value, dict):
        return validate_envelope(value, minimum=-1e6, maximum=1e6)
    return number(value, "rigged-sprite channel", minimum=-1e6, maximum=1e6)


def _sample(value, time):
    return sample_envelope(value, time) if isinstance(value, tuple) else value


@dataclass(frozen=True, slots=True)
class Bone:
    name: str
    parent: str | None
    offset: tuple
    rotation: object


@dataclass(frozen=True, slots=True)
class Part:
    bone: str
    pivot: tuple
    images: dict
    times: tuple
    names: tuple

    def at(self, seconds):
        index = bisect_right(self.times, seconds)
        return self.images[self.names[index]]


class RiggedSpriteLayer:
    """Draw a bone hierarchy using separate pinned RGBA images in author order."""

    motion = None

    def __init__(self, project, config):
        fields(config, {"id", "type", "position", "x", "y", "bones", "parts",
                        "source_facing", "facing", "facing_keys", "start_seconds", "end_seconds"}, "rigged-sprite")
        self.cfg = deepcopy(config)
        self.id = _identifier(config.get("id"), "rigged-sprite id")
        self.position = _pair(config.get("position", [0, 0]), "rigged-sprite position")
        self.x, self.y = _channel(config.get("x", 0)), _channel(config.get("y", 0))
        self.start = number(config.get("start_seconds", 0), "rigged-sprite start", minimum=0)
        self.end = (number(config["end_seconds"], "rigged-sprite end", minimum=self.start)
                    if "end_seconds" in config else math.inf)
        self.source_facing = self._direction(config.get("source_facing", "right"))
        self.facing = self._direction(config.get("facing", self.source_facing))
        self.turns = self._turns(config.get("facing_keys", []))
        self.turn_times = tuple(row[0] for row in self.turns)
        self.bones = self._bones(config.get("bones"))
        self.parts = self._parts(project, config.get("parts"))

    @staticmethod
    def _bones(rows):
        if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
            raise ValueError("rigged-sprite needs 1..128 bones")
        bones = {}
        for row in rows:
            fields(row, {"id", "parent", "offset", "rotation"}, "rigged-sprite bone")
            name = _identifier(row.get("id"), "Bone id")
            parent = row.get("parent")
            if parent is not None:
                _identifier(parent, "Bone parent")
            if name in bones:
                raise ValueError(f"Duplicate bone {name}")
            bones[name] = Bone(name, parent, _pair(row.get("offset", [0, 0]), "Bone offset"),
                               _channel(row.get("rotation", 0)))
        if sum(bone.parent is None for bone in bones.values()) != 1:
            raise ValueError("rigged-sprite needs exactly one root bone")
        ordered, visiting = {}, set()

        def visit(name):
            if name in ordered:
                return
            if name in visiting:
                raise ValueError("rigged-sprite bone hierarchy contains a cycle")
            if name not in bones:
                raise ValueError(f"Unknown rigged-sprite bone {name}")
            visiting.add(name)
            bone = bones[name]
            if bone.parent is not None:
                visit(bone.parent)
            visiting.remove(name)
            ordered[name] = bone

        for name in bones:
            visit(name)
        return ordered

    def _parts(self, project, rows):
        if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
            raise ValueError("rigged-sprite needs 1..256 parts")
        parts = []
        loaded = {}
        decoded_pixels = 0
        for row in rows:
            fields(row, {"bone", "asset", "pivot", "variants", "variant_keys"}, "rigged-sprite part")
            bone = _identifier(row.get("bone"), "Part bone")
            if bone not in self.bones:
                raise ValueError(f"Unknown part bone {bone}")
            pivot = _pair(row.get("pivot", [0, 0]), "Sprite pivot")
            variants = row.get("variants", {})
            if not isinstance(variants, dict) or "base" in variants or len(variants) > 16:
                raise ValueError("Use up to 16 named rigged-sprite variants besides base")
            assets = {"base": row.get("asset"), **variants}
            images = {}
            for name, ref in assets.items():
                _identifier(name, "Variant")
                reference = project.ref(ref)
                path = reference["path"]
                if path not in loaded:
                    with Image.open(path) as source:
                        decoded_pixels += source.width * source.height
                        if decoded_pixels > MAX_TRANSFORM_PIXELS:
                            raise ValueError("Rigged-sprite assets exceed the decoded pixel budget")
                        loaded[path] = source.convert("RGBA")
                images[name] = loaded[path]
            keys = row.get("variant_keys", [])
            if not isinstance(keys, list) or len(keys) > 128:
                raise ValueError("Use up to 128 rigged-sprite variant keys")
            times, names = [], ["base"]
            for key in keys:
                fields(key, {"time", "variant"}, "rigged-sprite variant key")
                time = number(key.get("time"), "Variant time", minimum=0)
                variant = _identifier(key.get("variant"), "Variant key")
                if variant not in images or (times and time <= times[-1]):
                    raise ValueError("Variant keys need known names and strictly increasing times")
                times.append(time)
                names.append(variant)
            parts.append(Part(bone, pivot, images, tuple(times), tuple(names)))
        return tuple(parts)

    @staticmethod
    def _direction(value):
        if value not in ("left", "right"):
            raise ValueError("Sprite facing must be left or right")
        return value

    def _turns(self, keys):
        if not isinstance(keys, list) or len(keys) > 128:
            raise ValueError("Use up to 128 facing keys")
        turns = []
        previous = self.facing
        for key in keys:
            fields(key, {"time", "facing", "duration"}, "facing key")
            start = number(key.get("time"), "turn start", minimum=0)
            duration = number(key.get("duration", 0), "turn duration", minimum=0)
            target = self._direction(key.get("facing"))
            if turns and (start <= turns[-1][0] or start < turns[-1][1] - 1e-12):
                raise ValueError("Facing keys must be ordered without overlap")
            if duration and (target == previous or not math.isfinite(start + duration)
                             or start + duration == start):
                raise ValueError("A timed turn needs a new facing and a finite interval")
            turns.append((start, start + duration, target))
            previous = target
        return tuple(turns)

    def facing_scale(self, seconds):
        """Signed screen width relative to the source art, sampled without playback state."""
        i = bisect_right(self.turn_times, seconds) - 1
        if i < 0:
            return 1 if self.facing == self.source_facing else -1
        start, end, target = self.turns[i]
        sign = 1 if target == self.source_facing else -1
        if seconds >= end:
            return sign
        # Ease to a narrow edge-on silhouette, then open on the opposite side.
        phase = (seconds - start) / (end - start)
        width = 0.15 + 0.85 * math.cos(math.pi * phase) ** 2
        return sign * width if seconds >= (start + (end - start) / 2) else -sign * width

    def pose(self, seconds):
        """Return output-space joint positions and accumulated CCW angles."""
        root = (self.position[0] + _sample(self.x, seconds),
                self.position[1] + _sample(self.y, seconds), 0)
        joints = {}
        for bone in self.bones.values():
            x, y, parent_angle = root if bone.parent is None else joints[bone.parent]
            angle = math.radians(parent_angle)
            dx, dy = bone.offset
            cosine, sine = math.cos(angle), math.sin(angle)
            joints[bone.name] = (x + cosine * dx + sine * dy, y - sine * dx + cosine * dy,
                                 parent_angle + _sample(bone.rotation, seconds))
        scale = self.facing_scale(seconds)
        if scale != 1:
            pivot = next(iter(joints.values()))[0]
            joints = {name: (pivot + (x - pivot) * scale, y, -a if scale < 0 else a)
                      for name, (x, y, a) in joints.items()}
        return joints

    def draw(self, canvas, context):
        seconds = context.source_seconds
        if not self.start <= seconds < self.end:
            return None
        joints = self.pose(seconds)
        scale = self.facing_scale(seconds)
        bounds = []
        for part in self.parts:
            x, y, angle = joints[part.bone]
            box = place_rgba(canvas, part.at(seconds), (x, y), rotation=-angle if scale < 0 else angle,
                             anchor=part.pivot, screen_scale_x=scale)
            if box is not None:
                bounds.append(box)
        if not bounds:
            return None
        return (min(box[0] for box in bounds), min(box[1] for box in bounds),
                max(box[2] for box in bounds), max(box[3] for box in bounds))
