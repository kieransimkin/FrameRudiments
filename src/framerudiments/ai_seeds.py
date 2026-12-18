"""Discrete diffusion seeds on the native graph frame and beat clocks."""
from bisect import bisect_right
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
            integer(base(config, name), name, maximum=MAX_SEED)
        if name + "_sequence" in config:
            _validate_sequence(config[name + "_sequence"], name + "_sequence")


def _validate_sequence(seq, label):
    fields(seq, {"every_frames", "every_beats", "step", "keys"}, label)
    if len({"every_frames", "every_beats", "keys"}.intersection(seq)) != 1:
        raise ValueError("Choose exactly one seed interval or keys")
    if "keys" in seq:
        keys = seq["keys"]
        if "step" in seq or not isinstance(keys, list) or not 1 <= len(keys) <= 1024:
            raise ValueError("Use 1..1024 discrete seed keys without a step")
        previous = -1
        for key in keys:
            fields(key, {"frame", "seed"}, "seed key")
            previous = integer(key.get("frame"), "seed key frame", minimum=previous + 1)
            integer(key.get("seed"), "seed key", maximum=MAX_SEED)
    else:
        integer(seq.get("step", 1), "seed step", minimum=-MAX_SEED, maximum=MAX_SEED)
        if "every_frames" in seq:
            integer(seq["every_frames"], "seed frame interval", minimum=1)
        else:
            number(seq["every_beats"], "seed beat interval", minimum=1 / 64, maximum=4096)


def resolve(config, context, name="ai_seed"):
    """Absolute addressing makes repeats and seeks independent of render count."""
    seq = config[name + "_sequence"]
    seed = base(config, name)
    if "every_beats" in seq:
        beat = getattr(context, "beat", None)
        if type(beat) not in (float, int) or not isfinite(beat):
            raise ValueError("Beat seed sequence needs a finite continuous beat")
        index = max(0, floor(beat / seq["every_beats"] + 1e-10))
    else:
        frame = integer(getattr(context, "frame", None), "seed sequence frame")
        if "keys" in seq:
            keys = seq["keys"]
            i = bisect_right(keys, frame, key=lambda key: key["frame"])
            return keys[i - 1]["seed"] if i else seed
        index = frame // seq["every_frames"]
    return (seed + index * seq.get("step", 1)) % (MAX_SEED + 1)
