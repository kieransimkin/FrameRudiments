"""Continuous diffusion seed positions on the native graph frame and beat clocks."""
from bisect import bisect_right
from fractions import Fraction
from math import floor, isfinite

from .io import fields, integer, number
from .raster_detail_controls import MAX_SEED
from .raster_depth_generation import depth_settings

CONTROLS = frozenset({"ai_seed", "ai_structure_seed", "ai_detail_seed"})
FIELDS = CONTROLS | {key + "_sequence" for key in CONTROLS} | {"ai_seed_target", "ai_seed_fade_frames"}


def base(config, name="ai_seed"):
    if name in config:
        return config[name]
    if "ai_seed" in config and config.get("ai_seed_target", "both") in ("both", name.split("_")[1]):
        return config["ai_seed"]
    model = config.get("rastermoves", {})
    options = (model.get("refinement") or {}).get("options", {})
    return depth_settings(model, config.get("ai_passes", 2) - 1).get("seed", options.get("seed", 0))


def stages(config):
    """Return overrides for structure, intermediate detail and final detail."""
    shared = config.get("ai_seed")
    target = config.get("ai_seed_target", "both")
    shape = config.get("ai_structure_seed", shared if target != "detail" else None)
    intermediate = shared if target == "both" and config.get("ai_passes", 2) > 1 else None
    texture = config.get("ai_detail_seed", shared if target != "structure" else None)
    return shape, intermediate, texture


def validate_target(config, name):
    model = config.get("rastermoves", {})
    if not model.get("refinement"):
        raise ValueError(f"{name} requires rastermoves.refinement")
    passes = config.get("ai_passes", 2)
    if name == "ai_detail_seed" and not depth_settings(model, passes - 1)["detail_strength"]:
        raise ValueError("ai_detail_seed requires a final detail pass")
    if name == "ai_structure_seed" and not any(depth_settings(model, i)["structure_strength"] for i in range(passes)):
        raise ValueError("ai_structure_seed requires a structure pass")


def validate(config):
    if not FIELDS.intersection(config):
        return
    target = config.get("ai_seed_target", "both")
    if target not in ("both", "structure", "detail"):
        raise ValueError("ai_seed_target must be both, structure or detail")
    validate_target(config, "ai_seed" if target == "both" else f"ai_{target}_seed")
    if integer(config.get("ai_seed_fade_frames", 0), "ai_seed_fade_frames", maximum=4096):
        if config.get("ai_reference") != "plate":
            raise ValueError("ai_seed_fade_frames requires a plate")
    for name in CONTROLS:
        if name in config or name + "_sequence" in config:
            validate_target(config, name)
            _position(base(config, name), name)
        if name + "_sequence" in config:
            _validate_sequence(config[name + "_sequence"], name + "_sequence")


def _position(value, name, *, signed=False):
    minimum = -MAX_SEED if signed else 0
    if type(value) not in (int, float) or not minimum <= value <= MAX_SEED:
        raise ValueError(f"{name} must be a finite seed in [{minimum}, {MAX_SEED}]")


def sample_position(value):
    """Keep exact integer anchors, including in the 63-bit range above float precision."""
    if value.denominator == 1 or abs(value) >= 2**52:
        return round(value)
    return float(value)


def _validate_sequence(seq, label):
    fields(seq, {"every_frames", "every_beats", "step", "keys", "interpolation"}, label)
    if seq.get("interpolation", "linear") not in ("linear", "smoothstep", "hold"):
        raise ValueError("Seed interpolation must be linear, smoothstep or hold")
    if len({"every_frames", "every_beats", "keys"}.intersection(seq)) != 1:
        raise ValueError("Choose exactly one seed interval or keys")
    if "keys" in seq:
        keys = seq["keys"]
        if "step" in seq or not isinstance(keys, list) or not 1 <= len(keys) <= 1024:
            raise ValueError("Use 1..1024 seed keys without a step")
        previous = -1
        for key in keys:
            fields(key, {"frame", "seed"}, "seed key")
            previous = integer(key.get("frame"), "seed key frame", minimum=previous + 1)
            _position(key.get("seed"), "seed key")
    else:
        _position(seq.get("step", 1), "seed step", signed=True)
        if "every_frames" in seq:
            integer(seq["every_frames"], "seed frame interval", minimum=1)
        else:
            number(seq["every_beats"], "seed beat interval", minimum=1 / 64, maximum=4096)


def _ease(u, method):
    if method == "hold":
        return 0
    if method == "smoothstep":
        return u * u * (3 - 2 * u)
    return u


def resolve(config, context, name="ai_seed"):
    """Absolute addressing makes repeats and seeks independent of render count."""
    seq = config[name + "_sequence"]
    seed = Fraction(base(config, name))
    method = seq.get("interpolation", "linear")
    if "every_beats" in seq:
        beat = getattr(context, "beat", None)
        if type(beat) not in (float, int) or not isfinite(beat):
            raise ValueError("Beat seed sequence needs a finite continuous beat")
        ticks = max(0, beat / seq["every_beats"])
        if not isfinite(ticks):
            raise ValueError("Seed beat position must be finite")
        if abs(ticks - round(ticks)) < 1e-10:
            ticks = round(ticks)
        ticks = Fraction(ticks)
    else:
        frame = integer(getattr(context, "frame", None), "seed sequence frame")
        if "keys" in seq:
            keys = seq["keys"]
            i = bisect_right(keys, frame, key=lambda key: key["frame"])
            if not i:
                return sample_position(seed)
            a = keys[i - 1]
            if i == len(keys):
                return a["seed"]
            b = keys[i]
            u = Fraction(frame - a["frame"], b["frame"] - a["frame"])
            start = Fraction(a["seed"])
            return sample_position(start + _ease(u, method) * (Fraction(b["seed"]) - start))
        ticks = Fraction(frame, seq["every_frames"])
    whole = floor(ticks)
    position = seed + (whole + _ease(ticks - whole, method)) * Fraction(seq.get("step", 1))
    return min(MAX_SEED, sample_position(position % (MAX_SEED + 1)))
