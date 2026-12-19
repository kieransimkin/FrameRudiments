"""Authored RasterMoves profiles, native graph controls and stateless keyframes."""

from __future__ import annotations

from bisect import bisect_right
from copy import deepcopy
from fractions import Fraction
from math import isfinite

from .fractal_camera import CAMERA_CLOCKS, CAMERA_EASINGS, CAMERA_MODES, _eased
from .io import fields, number
from .raster_lod_fade import DEFAULT_DEPTH_STEP, MIN_DEPTH_STEP

PREFIX = "rastermoves_zoom."
PROFILE = PREFIX + "profile"
PROMPT_MIX = PREFIX + "refinement.options.prompt_mix"
PROMPT_STRENGTHS = frozenset(PREFIX + "refinement.options." + key for key in
                             ("prompt_strength", "prompt_to_strength"))
MAX_SEED = 2**63 - 1
SEED_PATHS = {"upscale.seed", "refinement.options.seed"}
SEED_PROPERTIES = frozenset(PREFIX + key for key in SEED_PATHS)
META = {"profiles", "profile", "timeline", "quantize", "depth_tree"}

# Defaults mirror the RasterMoves 0.5 single-image API. These are motion
# ranges, not additional limits on fixed authored RasterMoves settings.
# (factory default, minimum, maximum, integer increment or zero)
NUMERIC = {
    "mix": (1.0, 0, 1, 0),
    "lod_structure_strength": (.05, 0, 1, 0),
    "lod_detail_strength": (.50, 0, 1, 0),
    "structure_lock": (0.0, 0, 1, 0),
    "structure_radius": (3.0, 0.25, 64, 0),
    "upscale.seed": (0, 0, MAX_SEED, 1),
    "upscale.scale": (DEFAULT_DEPTH_STEP, MIN_DEPTH_STEP, 64, 0),
    "upscale.width": (512, 1, 32768, 1),
    "upscale.height": (512, 1, 32768, 1),
    "upscale.long_edge": (512, 1, 32768, 1),
    "upscale.tile": (256, 0, 8192, 1),
    "upscale.overlap": (32, 0, 8192, 1),
    "upscale.tile_pad": (16, 0, 8192, 1),
    "refinement.options.strength": (0.22, 0, 1, 0),
    "refinement.options.steps": (40, 1, 1000, 1),
    "refinement.options.guidance": (5.0, 0, 100, 0),
    "refinement.options.prompt_mix": (0.0, 0, 1, 0),
    "refinement.options.prompt_strength": (1.0, 0, 1, 0),
    "refinement.options.prompt_to_strength": (0.0, 0, 1, 0),
    "refinement.options.control_scale": (1.0, 0, 100, 0),
    "refinement.options.blend": (1.0, 0, 1, 0),
    "refinement.options.seed": (0, 0, MAX_SEED, 1),
    "refinement.options.tile": (512, 64, 8192, 8),
    "refinement.options.overlap": (64, 0, 8192, 1),
    "refinement.options.mask_feather": (0.0, 0, 1024, 0),
}
CATEGORICAL = {
    "upscale.alpha": ("lanczos", ("lanczos", "model")),
    "upscale.force_tiling": (False, (False, True)),
    "refinement.vae_tiling": (True, (True, False)),
    "refinement.scheduler": ("ddim", ("ddim", "euler")),
    "refinement.options.color_match": (False, (False, True)),
}
TEXT = frozenset("refinement.options." + key for key in
                 ("prompt", "negative_prompt", "prompt_to", "negative_prompt_to"))
DISCRETE = frozenset(CATEGORICAL) | TEXT | {"profile"}
SIZES = {"scale", "width", "height", "long_edge"}


def _lookup(config, path, default=None):
    for key in path.split("."):
        if not isinstance(config, dict) or key not in config:
            return default
        config = config[key]
    return config


def _merge(base, overlay):
    result = deepcopy(base)
    for key, value in overlay.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            if key == "upscale" and value.keys() & SIZES:
                # Sizing is mutually exclusive. Switching this authored
                # override must not inherit the previous mode.
                for mode in SIZES:
                    result[key].pop(mode, None)
            result[key] = _merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def detail_profile(config, choice=None):
    selected = config.get("profile", "base") if choice is None else choice
    base = {k: v for k, v in config.items() if k not in META}
    if selected == "base":
        return deepcopy(base)
    profiles = config.get("profiles", {})
    if not isinstance(selected, str) or selected not in profiles:
        raise ValueError("unknown RasterMoves detail profile")
    return _merge(base, profiles[selected])


def validate_detail_motion(config, base_validator):
    profiles = config.get("profiles", {})
    if not isinstance(profiles, dict) or len(profiles) > 31:
        raise ValueError("RasterMoves profiles must be an object of up to 31 named settings")
    base = {k: v for k, v in config.items() if k not in META}
    for name, override in profiles.items():
        if not isinstance(name, str) or not name or len(name) > 80 or name == "base":
            raise ValueError("invalid RasterMoves profile name")
        fields(
            override,
            {
                "session",
                "upscale",
                "refinement",
                "model_sha256",
                "mask_sha256",
                "mix",
                "residency",
                "seed_scope",
                "structure_lock",
                "structure_radius",
                "lod_structure_strength",
                "lod_detail_strength",
                "lod_depth_settings",
            },
            "RasterMoves profile",
        )
        base_validator(_merge(base, override))
    detail_profile(config)  # reject unknown authored selection
    quanta = config.get("quantize", {})
    fields(quanta, NUMERIC.keys(), "RasterMoves quantization")
    for key, step in quanta.items():
        _, lo, hi, _ = NUMERIC[key]
        number(step, f"{key} quantization", minimum=1e-10, maximum=hi - lo)
    if "timeline" in config:
        RasterDetailTimeline(config)


def _active(config, prop):
    if prop == "refinement.options.control_scale" and _lookup(config, "refinement.options.controlnets"):
        # Explicit selections carry their own scales; this is the legacy Tile scale.
        return False
    if prop in ("lod_structure_strength", "lod_detail_strength"):
        return bool(config.get("refinement")) and config.get("strategy") != "tiled" and (
            config.get("lod_generation", "structure_detail" if config.get("lod_reveal") != "cadence"
                       else "exact_parent") == "structure_detail")
    if prop.startswith("refinement.") and not config.get("refinement"):
        return False
    if prop.startswith("upscale.") and prop.split(".")[-1] in SIZES:
        sizing = config.get("upscale", {}).keys() & SIZES
        return prop.split(".")[-1] in (sizing or {"scale"})
    return True


def detail_target(config, prop):
    if not isinstance(prop, str) or not prop.startswith(PREFIX) or not isinstance(config, dict):
        return False
    path = prop.removeprefix(PREFIX)
    if path == "profile":
        return bool(config.get("profiles"))
    if path not in NUMERIC and path not in CATEGORICAL:
        return False
    if path.startswith("refinement."):
        return bool(
            config.get("refinement") or any(p.get("refinement") for p in config.get("profiles", {}).values())
        )
    return True


def detail_choices(config, prop):
    path = prop.removeprefix(PREFIX)
    if path == "profile":
        return ("base", *config.get("profiles", {}))
    return CATEGORICAL[path][1] if path in CATEGORICAL else None


def _default(path, profile):
    if path in ("refinement.options.prompt_strength", "refinement.options.prompt_to_strength"):
        ratio = _lookup(profile, "refinement.options.prompt_mix", 0)
        return ratio if path.endswith(".prompt_to_strength") else 1 - ratio
    if path == "refinement.options.tile" and _lookup(profile, "refinement.refiner") == "sdxl-tile":
        return 1024
    if path == "upscale.scale":
        return profile.get("depth_step", DEFAULT_DEPTH_STEP)
    if path in NUMERIC:
        return NUMERIC[path][0]
    return CATEGORICAL[path][0]


def detail_base_value(config, prop, choice=None, *, prompt_mix=None):
    path = prop.removeprefix(PREFIX)
    if path == "profile":
        return config.get("profile", "base") if choice is None else choice
    active = detail_profile(config, choice)
    value = _lookup(active, path)
    if value is None and prop in PROMPT_STRENGTHS and prompt_mix is not None:
        ratio = _control_value(config, PROMPT_MIX, prompt_mix)
        return ratio if path.endswith(".prompt_to_strength") else 1 - ratio
    return _default(path, active) if value is None else value


def detail_descriptors(config):
    active = detail_profile(config)
    result = {}
    for path in (*NUMERIC, *CATEGORICAL, "profile"):
        prop = PREFIX + path
        if not detail_target(config, prop):
            continue
        if path in NUMERIC:
            default, lo, hi, inc = NUMERIC[path]
            if path == "upscale.scale":
                lo = active.get("depth_step", DEFAULT_DEPTH_STEP)
            row = dict(
                type="integer" if inc else "number",
                default=_default(path, active),
                range=[lo, hi],
                step=inc or None,
                interpolation="stepped" if inc else "linear",
            )
        else:
            row = dict(
                type="enum"
                if path == "profile" or path in ("upscale.alpha", "refinement.scheduler")
                else "boolean",
                default="base" if path == "profile" else CATEGORICAL[path][0],
                choices=list(detail_choices(config, prop)),
                interpolation="discrete",
            )
        row.update(
            value=detail_base_value(config, prop),
            active=_active(active, path),
            animatable=True,
            group="rastermoves_zoom",
        )
        result[prop] = row
    return result


def _control_value(config, prop, value, *, quantize=True, round_integer=True):
    path = prop.removeprefix(PREFIX)
    if path in TEXT:
        if not isinstance(value, str):
            raise ValueError(f"{prop} must be text")
        return value
    choices = detail_choices(config, prop)
    if choices is not None:
        if not any(type(v) is type(value) and value == v for v in choices):
            raise ValueError(f"invalid RasterMoves choice: {prop}")
        return value
    _, lo, hi, inc = NUMERIC[path]
    if path == "upscale.scale":
        lo = config.get("depth_step", DEFAULT_DEPTH_STEP)
    step = config.get("quantize", {}).get(path) if quantize else None
    if path in SEED_PATHS:
        if type(value) not in (int, float) or not lo <= value <= hi or not isfinite(value):
            raise ValueError(f"{prop} must be a seed between 0 and {MAX_SEED}")
        n = Fraction(value)
        if step:
            step = Fraction(str(step))
            n = round(n / step) * step
        return min(hi, max(lo, round(n)))
    n = number(value, prop, minimum=lo, maximum=hi)
    if step:
        n = min(hi, max(lo, lo + round((n - lo) / step) * step))
    if inc and round_integer:
        return int(min(hi, max(lo, lo + round((n - lo) / inc) * inc)))
    return n


def _put(config, path, value):
    parts = path.split(".")
    for p in parts[:-1]:
        if not isinstance(config.get(p), dict):
            config[p] = {}
        config = config[p]
    config[parts[-1]] = value


def detail_apply(config, updates, *, preserve=False):
    choice = (
        _control_value(config, PROFILE, updates[PROFILE])
        if PROFILE in updates
        else config.get("profile", "base")
    )
    effective = detail_profile(config, choice)
    if preserve:
        target = deepcopy(config)
        if PROFILE in updates:
            target["profile"] = choice
        dest = target if choice == "base" else target["profiles"][choice]
    else:
        target = dest = effective
    for prop, value in updates.items():
        if prop == PROFILE:
            continue
        path = prop.removeprefix(PREFIX)
        valid = _control_value(config, prop, value)
        if not _active(effective, path):
            continue  # A profile without refinement may be selected intentionally.
        _put(dest, path, valid)
    return target


class RasterDetailTimeline:
    """Independent sparse, seek-safe tracks for each supported inference knob."""

    def __init__(self, config):
        authored = config["timeline"]
        fields(authored, {"clock", "mode", "easing", "keyframes"}, "RasterMoves parameter timeline")
        self.clock = authored.get("clock", "beat")
        self.mode = authored.get("mode", "hold")
        default_ease = authored.get("easing", "linear")
        if (
            not isinstance(self.clock, str)
            or self.clock not in CAMERA_CLOCKS
            or self.mode not in CAMERA_MODES
        ):
            raise ValueError("invalid RasterMoves timeline clock or mode")
        if default_ease not in CAMERA_EASINGS:
            raise ValueError("invalid RasterMoves timeline easing")
        frames = authored.get("keyframes")
        if not isinstance(frames, list) or not 2 <= len(frames) <= 256:
            raise ValueError("RasterMoves timeline requires 2..256 keyframes")
        self.tracks = {}
        times = []
        for k in frames:
            fields(k, {"at", "set", "easing"}, "RasterMoves parameter key")
            at = number(k.get("at"), "RasterMoves key time", minimum=-1e6, maximum=1e6)
            if times and at - times[-1] < 1e-6:
                raise ValueError("RasterMoves key times must strictly increase")
            times.append(at)
            ease = k.get("easing", default_ease)
            if ease not in CAMERA_EASINGS:
                raise ValueError("invalid RasterMoves key easing")
            values = k.get("set")
            if not isinstance(values, dict) or not values:
                raise ValueError("RasterMoves parameter key needs a set object")
            for path, value in values.items():
                prop = PREFIX + path
                text_track = path in TEXT and (
                    config.get("refinement") or any(p.get("refinement") for p in config.get("profiles", {}).values())
                )
                if not text_track and not detail_target(config, prop):
                    raise ValueError(f"unknown or inactive RasterMoves timeline property: {path}")
                valid = _control_value(config, prop, value, quantize=False)
                self.tracks.setdefault(prop, []).append((at, valid, ease))
        self.bounds = times[0], times[-1]
        self.times = {prop: tuple(r[0] for r in rows) for prop, rows in self.tracks.items()}

    def values(self, context):
        t = number(getattr(context, CAMERA_CLOCKS[self.clock], None), "RasterMoves timeline time")
        start, end = self.bounds
        if t >= end and self.mode != "hold":
            cycles, part = divmod(t - start, end - start)
            t = start + (end - start - part if self.mode == "ping_pong" and cycles % 2 else part)
        result = {}
        for prop, rows in self.tracks.items():
            i = bisect_right(self.times[prop], t) - 1
            if i < 0:
                continue
            a, value, ease = rows[i]
            if i + 1 < len(rows) and prop.removeprefix(PREFIX) not in DISCRETE:
                b, target, _ = rows[i + 1]
                fraction = _eased((t - a) / (b - a), ease)
                if prop in SEED_PROPERTIES:
                    value = round(value + (target - value) * Fraction(fraction))
                else:
                    value += (target - value) * fraction
            result[prop] = value
        return result
