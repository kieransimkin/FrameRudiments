"""Installed motion template comparisons mapped to native geometry envelopes.

This is a data adapter, not an animation renderer. Old preset schemas differ
from authored WFP V3 curves. Unknown interpolation tokens use explicitly
labelled endpoint comparisons rather than guessed vendor splines.
"""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from ..io import parse_json
from ..keyframes import ExactEnvelope, exact_rational
from ..video_clip import VideoGeometryAnimation, VideoPlacement
from .filmora_curve import number_token
from .filmora_transform import CHANNELS as TRANSFORM_CHANNELS, _coordinates

CHANNELS = {**TRANSFORM_CHANNELS, "Opacity": "opacity"}
MAX_PRESET = 256 * 1024
TICKS = 10_000_000
EPSILON = Fraction(1, 1024)
# Named built-in references contain no numeric authored curve. These are
# intentionally independent native comparisons for the explicit preset name.
NAMED_RECIPES = {
    "Boom!": "boom",
    "Wham!": "wham",
    "Bounce to zoom in 1": "bounce-in",
    "Bounce to zoom in 2": "bounce-in-long",
    "Bounce to zoom out 1": "bounce-out",
    "Clockwise rotate to zoom in 1": "cw-zoom-in",
    "Clockwise rotate to zoom in 2": "cw-zoom-in-long",
    "Clockwise rotate": "cw",
    "Counter clockwise rotate": "ccw",
    "Down Up 1": "down-up",
    "Down Up 2": "up-down",
    "Drop": "drop",
    "Expansion": "expand",
    "Fade Slide 1": "fade-left",
    "Fade Slide 2": "fade-right",
    "Fade Slide 3": "fade-top",
    "Fade Slide 4": "fade-bottom",
    "Fade Zoom In": "fade-zoom-in",
    "Fade Zoom Out": "fade-zoom-out",
    "Fade2": "fade-in",
    "Flip Down1": "flip-y",
    "Flip Down2": "flip-y",
    "Flip Up1": "flip-y",
    "Flip Up2": "flip-y",
    "Fly in and Fade out": "fly-in-fade",
    "Fly in and Fly out": "fly-in-out",
    "Fly to zoom in": "fly-zoom",
    "Grow Shrink": "grow-shrink",
    "Move to bottom": "move-bottom",
    "Move to left": "move-left",
    "Move to lower left": "move-bottom-left",
    "Move to lower right": "move-bottom-right",
    "Move to right": "move-right",
    "Move to top": "move-top",
    "Move to upper left": "move-top-left",
    "Move to upper right": "move-top-right",
    "Move to upper right and zoom in": "move-top-right-zoom",
    "No Motion": "identity",
    "Photo Spin 3": "photo-spin-cw",
    "Photo Spin 4": "photo-spin-ccw",
    "Rotate to zoom in 1": "ccw-zoom-in",
    "Rotate to zoom in 2": "ccw-zoom-in-long",
    "Spin 1": "cw",
    "Spin 2": "ccw",
    "Spin 3": "cw-zoom-in",
    "Spin 4": "ccw-zoom-in",
    "Stretch in and zoom in": "stretch-zoom",
    "Stretch in and zoom in 1": "stretch-zoom",
    "Stretch in and zoom in 2": "stretch-zoom-y",
    "Stretch to left": "stretch-left",
    "Stretch to right": "stretch-right",
    "Tiny zoom": "tiny-zoom",
    "To the Left 1": "move-left",
    "To the Left 2": "move-left-long",
    "To the Right 1": "move-right",
    "To the Right 2": "move-right-long",
    "Up Down 1": "up-down",
    "Up Down 2": "down-up",
    "Zoom in": "zoom-in",
    "Zoom out": "zoom-out",
    "Zoom in 1": "zoom-in",
    "Zoom in 2": "zoom-in-long",
    "Zoom in 3": "zoom-in-deep",
    "Zoom in and out": "grow-shrink",
    "Zoom in to the bottom": "zoom-bottom",
    "Zoom in to the left": "zoom-left",
    "Zoom in to the right": "zoom-right",
    "Zoom in to the top": "zoom-top",
    "Zoom out 1": "zoom-out",
    "Zoom out 2": "zoom-out-long",
    "Zoom out 3": "zoom-out-deep",
    "Zoom out to the right": "zoom-out-right",
}


def _read(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_PRESET:
        raise ValueError("Missing or oversized Filmora motion metadata")
    raw = path.read_bytes()
    return _parse(raw.decode("utf-8-sig").strip()), sha256(raw).hexdigest()


def _parse(raw):
    if not isinstance(raw, str) or not 1 <= len(raw) <= MAX_PRESET:
        raise ValueError("Invalid motion parameter string")
    parse_json(raw)
    return json.loads(raw, parse_float=Decimal)


def inspect_motion_recipe(path, *, downloaded=False):
    try:
        doc, digest = _read(Path(path))
        if downloaded:
            _download(doc)
            return {"kind": "motion-downloaded-keyframes", "sha256": digest, "file": Path(path).name}
        if (
            set(doc) == {"Animation"}
            and isinstance(doc["Animation"], str)
            and doc["Animation"] in NAMED_RECIPES
        ):
            return {"kind": "motion-named-comparison", "sha256": digest, "file": Path(path).name}
        _builtin(doc)
        return {"kind": "motion-builtin-keyframes", "sha256": digest, "file": Path(path).name}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def _parameters(params, *, builtin):
    if not isinstance(params, list) or len(params) > 20:
        raise ValueError("Unmapped motion parameters")
    values = {}
    for row in params:
        if not isinstance(row, dict) or set(row) != {"fxParam", "name"}:
            raise ValueError("Unmapped motion parameter")
        name = row["name"]
        fx = row["fxParam"]
        if (
            not isinstance(fx, dict)
            or set(fx) - {"paramType", "unValue", "valid"}
            or not {"paramType", "unValue"} <= set(fx)
        ):
            raise ValueError("Unmapped motion parameter metadata")
        if fx.get("valid", True) is not True:
            raise ValueError("Invalid motion parameter")
        if name in values:
            raise ValueError("Duplicate motion parameter")
        if name in CHANNELS:
            if fx["paramType"] != 3:
                raise ValueError("Unmapped motion scalar type")
            values[name] = number_token(fx["unValue"], name)
        elif builtin and name in {
            "EnableTransform",
            "EnableShadow",
            "nDistance",
            "nBlur",
            "nAlpha",
            "dwValue",
            "uDirect",
        }:
            if name == "EnableTransform" and fx["unValue"] not in (1, True):
                raise ValueError("Transform disabled")
            if name == "EnableShadow" and fx["unValue"] not in (0, False):
                raise ValueError("Active shadow requires separate native effect")
        else:
            raise ValueError("Unmapped motion parameter name")
    return values


def _rows(rows):
    if not isinstance(rows, list) or len(rows) > 6:
        raise ValueError("Unmapped motion curves")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"key", "name", "keyFrame"} or row["key"] not in (2, 3):
            raise ValueError("Unmapped motion curve")
        name = row["name"]
        frame = row["keyFrame"]
        if (
            name not in CHANNELS
            or name in result
            or not isinstance(frame, dict)
            or set(frame) - {"parameter", "offset", "reverseOffset"}
        ):
            raise ValueError("Unmapped motion curve name")
        if frame.get("offset", 0) != 0 or frame.get("reverseOffset", 0) != 0:
            raise ValueError("Motion curve offset requires a new comparison")
        result[name] = (_parse(frame["parameter"]), Fraction(1))
    return result


def _builtin(doc):
    if not isinstance(doc, dict) or not set(doc) <= {"Opacity", "Transform"} or not doc:
        raise ValueError("Unknown installed motion template")
    values = {}
    curves = {}
    if "Transform" in doc:
        transform = _parse(doc["Transform"])
        if set(transform) != {"paramList", "paramMapList"}:
            raise ValueError("Unknown transform template")
        values = _parameters(transform["paramList"], builtin=True)
        curves = _rows(transform["paramMapList"])
    if "Opacity" in doc:
        curves["Opacity"] = (_parse(doc["Opacity"]), Fraction(1, TICKS))
    duration = max((_time_extent(curve) * unit for curve, unit in curves.values()), default=Fraction(1))
    return values, curves, duration


def _download(doc):
    required = {"effectChain", "outPoint", "projectName", "projectVersion", "serializationVersion"}
    if (
        not isinstance(doc, dict)
        or set(doc) != required
        or type(doc["outPoint"]) is not int
        or doc["outPoint"] <= 0
    ):
        raise ValueError("Unknown downloaded motion template schema")
    chain = doc["effectChain"]
    if not isinstance(chain, dict) or set(chain) != {"effectList", "name"} or len(chain["effectList"]) != 1:
        raise ValueError("Motion requires one native transform chain")
    effect = chain["effectList"][0]
    if (
        set(effect) != {"display", "id", "paramList", "paramMapList", "thisUId", "type", "userData"}
        or effect["id"] != "video/effect/motion"
        or effect["display"] != "motion"
        or effect["type"] != 3
        or effect["userData"] != [{"data": "MQ==", "key": 50003, "size": 1}]
    ):
        raise ValueError("Unknown downloaded motion identity or flags")
    return (
        _parameters(effect["paramList"], builtin=False),
        _rows(effect["paramMapList"]),
        Fraction(doc["outPoint"], TICKS),
    )


def _time_extent(curve):
    keys = curve.get("keyframeSets")
    if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
        raise ValueError("Unmapped installed motion key count")
    return number_token(keys[-1]["_time"], "motion key time")


def _named(name):
    recipe = NAMED_RECIPES[name]
    curves = {}

    def channel(key, points):
        curves[key] = points

    def scale(points):
        for key in ("Scale_x", "Scale_y"):
            channel(key, points)

    def travel(direction, zoom=False):
        words = direction.split("-")
        x = Fraction(1, 2) + (
            Fraction(1, 4) if "right" in words else -Fraction(1, 4) if "left" in words else 0
        )
        y = Fraction(1, 2) + (
            Fraction(1, 4) if "bottom" in words else -Fraction(1, 4) if "top" in words else 0
        )
        channel("Position_x", [(0, 0.5), (1, x)])
        channel("Position_y", [(0, 0.5), (1, y)])
        if zoom:
            scale([(0, 75), (1, 125)])

    if recipe == "identity":
        return {}
    if recipe in ("boom", "wham", "bounce-in", "bounce-in-long", "bounce-out"):
        points = [(0, 45), (0.45, 115), (0.72, 95), (1, 100)]
        if recipe == "bounce-in-long":
            points = [(0, 30), (0.6, 120), (0.8, 93), (1, 100)]
        if recipe == "bounce-out":
            points = [(0, 100), (0.3, 115), (0.6, 92), (1, 30)]
        if recipe == "wham":
            points = [(0, 130), (0.2, 90), (0.45, 108), (1, 100)]
        scale(points)
    elif recipe.startswith(("cw", "ccw", "photo-spin")):
        clockwise = recipe.startswith("cw") or recipe == "photo-spin-cw"
        angle = 360 if "long" in recipe else 180
        channel("Rotation", [(0, angle if clockwise else -angle), (1, 0)])
        if "zoom" in recipe or "photo" in recipe:
            scale([(0, 40), (1, 100)])
    elif recipe in ("down-up", "up-down"):
        channel("Position_y", [(0, 0.5), (0.5, 0.7 if recipe == "down-up" else 0.3), (1, 0.5)])
    elif recipe == "drop":
        channel("Position_y", [(0, -0.25), (1, 0.5)])
    elif recipe == "expand":
        scale([(0, 30), (1, 100)])
    elif recipe.startswith("fade-"):
        channel("Opacity", [(0, 0), (1, 100)] if recipe != "fade-zoom-out" else [(0, 100), (1, 0)])
        if "zoom" in recipe:
            scale([(0, 50), (1, 100)] if recipe == "fade-zoom-in" else [(0, 100), (1, 50)])
        elif recipe != "fade-in":
            direction = recipe[5:]
            channel(
                "Position_x",
                [(0, 1 if direction == "left" else 0 if direction == "right" else 0.5), (1, 0.5)],
            )
            channel(
                "Position_y",
                [(0, 1 if direction == "top" else 0 if direction == "bottom" else 0.5), (1, 0.5)],
            )
    elif recipe == "flip-y":
        channel("Scale_y", [(0, 5), (0.5, 105), (1, 100)])
    elif recipe.startswith("fly-"):
        channel("Position_x", [(0, 0), (0.4, 0.5), (1, 1 if recipe == "fly-in-out" else 0.5)])
        if recipe == "fly-in-fade":
            channel("Opacity", [(0, 100), (0.4, 100), (1, 0)])
        if recipe == "fly-zoom":
            scale([(0, 55), (1, 100)])
    elif recipe == "grow-shrink":
        scale([(0, 90), (0.5, 120), (1, 90)])
    elif recipe.startswith("move-"):
        travel(recipe[5:], "zoom" in recipe)
    elif recipe.startswith("stretch-"):
        key = "Scale_y" if recipe.endswith("-y") else "Scale_x"
        channel(key, [(0, 10), (1, 100)])
        if "zoom" in recipe:
            channel("Scale_y" if key == "Scale_x" else "Scale_x", [(0, 65), (1, 100)])
        else:
            channel("Position_x", [(0, 0.75 if recipe.endswith("left") else 0.25), (1, 0.5)])
    elif recipe == "tiny-zoom":
        scale([(0, 100), (1, 107)])
    elif recipe.startswith("zoom-"):
        if recipe.startswith("zoom-out"):
            scale([(0, 140 if "deep" in recipe else 120), (1, 100)])
            if recipe == "zoom-out-right":
                travel("right")
        elif recipe == "zoom-in-deep":
            scale([(0, 100), (1, 145)])
        elif recipe in ("zoom-in", "zoom-in-long"):
            scale([(0, 85), (1, 110)])
        else:
            travel(recipe[5:], True)
    else:
        raise ValueError("Unknown named native motion comparison")
    return curves


def _mapped_curve(curve, unit, duration, source_duration, factor, shift, start, name):
    keys = curve.get("keyframeSets")
    if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
        raise ValueError("Invalid motion curve")
    legacy = {"ParameterType", "_minVal", "_maxVal", "_baseRatio", "keyframeSets"}
    if (
        set(curve) not in (legacy, {"Version", "ParameterType", "keyframeSets", "MD5"})
        or curve["ParameterType"] != 0
    ):
        raise ValueError("Unmapped installed motion curve schema")
    if "Version" in curve and curve["Version"] != 2:
        raise ValueError("Unmapped downloaded motion curve version")
    tokens = set()
    result = []
    for i, k in enumerate(keys):
        if (
            not isinstance(k, dict)
            or set(k)
            - {
                "_time",
                "_value",
                "Interpolation",
                "_leftDerivative",
                "_rightDerivative",
                "_leftDerivativeY",
                "_rightDerivativeY",
            }
            or not {"_time", "_value", "Interpolation"} <= set(k)
            or type(k["Interpolation"]) is not int
            or k["Interpolation"] not in (1, 7, 12, 13, 15)
        ):
            raise ValueError("Unknown motion interpolation token")
        tokens.add(k["Interpolation"])
        t = number_token(k["_time"], "motion time") * unit
        if not 0 <= t <= source_duration:
            raise ValueError("Motion key outside template clock")
        value = number_token(k["_value"], name) * factor + shift
        if name.startswith("Scale_"):
            if value < 0:
                raise ValueError("Negative scale is not a native collapse")
            value = max(EPSILON, value)
        item = {"time": str(start + t * duration / source_duration), "value": str(value)}
        # Interpret ordinary signed, paired derivative only. Alternate
        # endpoint handle encodings/token families remain explicit linear
        # endpoint comparisons, never reconstructed vendor Beziers.
        if i + 1 < len(keys):
            nxt = keys[i + 1]
            delta = number_token(nxt["_value"], name) - number_token(k["_value"], name)
            if (
                k["Interpolation"] == nxt["Interpolation"] == 1
                and "_rightDerivative" in k
                and "_leftDerivative" in nxt
                and not any(field.endswith("DerivativeY") for field in set(k) | set(nxt))
                and number_token(k["_rightDerivative"], "out tangent") * delta >= 0
                and number_token(nxt["_leftDerivative"], "in tangent") * delta >= 0
                and not name.startswith("Scale_")
            ):
                item.update(
                    ease="hermite",
                    out_tangent=str(
                        number_token(k["_rightDerivative"], "out tangent")
                        * factor
                        * source_duration
                        / (unit * duration)
                    ),
                )
                # Native exact envelope requires incoming handle on next key.
            else:
                item["ease"] = "linear"
        if i and result[-1].get("ease") == "hermite":
            item["in_tangent"] = str(
                number_token(k["_leftDerivative"], "in tangent")
                * factor
                * source_duration
                / (unit * duration)
            )
        result.append(item)
    if exact_rational(result[0]["time"], "motion time") > start:
        result.insert(0, {"time": str(start), "value": result[0]["value"], "ease": "hold"})
    if exact_rational(result[-1]["time"], "motion time") < start + duration:
        result.append({"time": str(start + duration), "value": result[-1]["value"]})
    return {"keys": result}, sorted(tokens)


def motion_plan(
    row,
    *,
    install_root=None,
    profile_root=None,
    canvas=(1920, 1080),
    duration_beats=None,
    duration_seconds=None,
    start_beat=0,
):
    from .filmora_catalog_assets import _within

    recipe = row["motion_recipe"]
    if recipe["kind"] == "motion-downloaded-keyframes":
        pkg = _within(profile_root, row["local_package"])
        path = _within(pkg, recipe["data_directory"] + "/" + recipe["file"])
        downloaded = True
    else:
        path = _within(install_root, row["location"])
        downloaded = False
    current = inspect_motion_recipe(path, downloaded=downloaded)
    if current != {k: v for k, v in recipe.items() if k != "data_directory"}:
        raise ValueError("Installed motion descriptor changed after audit")
    doc, digest = _read(path)
    if duration_beats is not None and duration_seconds is not None:
        raise ValueError("Specify one native motion duration unit")
    if (
        not isinstance(canvas, (list, tuple))
        or len(canvas) != 2
        or any(type(v) is not int or not 16 <= v <= 7680 for v in canvas)
    ):
        raise ValueError("Motion plan requires bounded target canvas dimensions")
    named = recipe["kind"] == "motion-named-comparison"
    if named:
        values, curves, source_duration = {}, _named(doc["Animation"]), Fraction(1)
    else:
        values, curves, source_duration = _download(doc) if downloaded else _builtin(doc)
    if not 0 < source_duration <= 3600:
        raise ValueError("Invalid installed motion duration")
    if duration_beats is not None:
        duration = exact_rational(duration_beats, "motion duration beats")
        start = exact_rational(start_beat, "motion start beat")
        clock = "beat"
    else:
        duration = (
            exact_rational(duration_seconds, "motion duration seconds")
            if duration_seconds is not None
            else source_duration
        )
        start = Fraction(0)
        clock = "clip"
    if not 0 < duration <= 3600 or not 0 <= start <= 1_000_000:
        raise ValueError("Invalid native motion duration or anchor")
    base = {"scale": [1.0, 1.0], "offset": [0.0, 0.0], "rotation": 0.0, "opacity": 1.0}
    channels = {}
    tokens = {}
    zero_scale = []
    for name in CHANNELS:
        factor, shift = (Fraction(1, 100), Fraction(0)) if name == "Opacity" else _coordinates(name, canvas)
        if name in values and name not in curves:
            value = float(values[name] * factor + shift)
            channel = CHANNELS[name]
            if channel == "opacity" or channel == "rotation":
                base[channel] = value
            else:
                group, index = channel.rsplit("_", 1)
                base["offset" if group == "offset" else "scale"][0 if index == "x" else 1] = value
        if name not in curves:
            continue
        if named:
            points = curves[name]
            result = {
                "keys": [
                    {
                        "time": str(start + Fraction(str(t)) * duration),
                        "value": str(Fraction(str(v)) * factor + shift),
                        "ease": "smoothstep",
                    }
                    for t, v in points
                ]
            }
            tokens[name] = []
        else:
            raw, unit = curves[name]
            if name.startswith("Scale_"):
                for k in raw["keyframeSets"]:
                    if number_token(k["_value"], name) == 0:
                        zero_scale.append(
                            start
                            + number_token(k["_time"], "motion time") * unit * duration / source_duration
                        )
            result, tokens[name] = _mapped_curve(
                raw, unit, duration, source_duration, factor, shift, start, name
            )
        channels[CHANNELS[name]] = result
    # Native geometry bounds exclude a singular matrix. A zero vendor scale
    # becomes an invisible endpoint using the existing opacity envelope; the
    # epsilon geometry itself cannot leave a visible pixel.
    if zero_scale:
        op = channels.get(
            "opacity",
            {"keys": [{"time": str(start), "value": "1"}, {"time": str(start + duration), "value": "1"}]},
        )
        env = ExactEnvelope.from_spec(op, minimum=0, maximum=1)
        additions = {}
        for t in zero_scale:
            if env.sample(t) > 0:
                additions[t] = Fraction(0)
                near = t + (duration / 1024 if t == start else -duration / 1024)
                if start <= near <= start + duration:
                    additions[near] = env.sample(near)
        if additions:
            values = {
                exact_rational(k["time"], "time"): exact_rational(k["value"], "value") for k in op["keys"]
            }
            values.update(additions)
            channels["opacity"] = {
                "keys": [{"time": str(t), "value": str(v)} for t, v in sorted(values.items())]
            }
    if channels:
        animation = {"clock": clock, "channels": channels}
        # Use the existing native validator. If a rounded or ambiguous Hermite
        # handle overshoots native physical bounds, retain the original keys
        # and use the explicit endpoint comparison instead of inventing values.
        try:
            VideoGeometryAnimation.from_spec(animation)
        except ValueError:
            for curve in channels.values():
                for key in curve["keys"]:
                    key.pop("in_tangent", None)
                    key.pop("out_tangent", None)
                    if key.get("ease") == "hermite":
                        key["ease"] = "linear"
            VideoGeometryAnimation.from_spec(animation)
        base["animation"] = animation
    VideoPlacement.from_spec(base, canvas, canvas)
    return {
        "kind": "native-video-geometry-animation",
        "placement": base,
        "source_duration_seconds": str(source_duration),
        "duration": str(duration),
        "clock": clock,
        "source_descriptor_sha256": digest,
        "interpolation_tokens": tokens,
        "collapsed_scale_endpoints": sorted({str(t) for t in zero_scale}),
        "comparison": "named-native-motion" if named else "installed-keyframes-native-envelope-comparison",
        "output_parity": "unverified",
    }
