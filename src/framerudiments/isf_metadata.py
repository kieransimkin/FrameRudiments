"""Inspect a bounded ISF header without loading a shader."""

from hashlib import sha256
import json
from pathlib import Path
import re

from .isf_legacy_profiles import CITY_FRAGMENT_SHA256, clean_city_metadata
from .isf_pass_size import MAX_PASS_SIDE, pass_dimension
from .io import fields, integer, number, parse_json

# Only the exact reviewed upstream Radial Spectrogram has this contradictory
# size header. Keep its authored maximum, use the nonnegative angular
# domain, and require an explicit value; never infer a corrected DEFAULT.
RADIAL_SPECTROGRAM_SHA256 = "d0d4086502dd7d014a61180f96fdfda1e7e66764f516d06055b5b83f002ad133"

MAX_SHADER_BYTES = 256 * 1024
MAX_INPUTS = 64
GLSL_FLOAT_MAX = 3.4028234663852886e38
INPUT_TYPES = {"image", "bool", "event", "long", "float", "point2D", "color", "audio", "audioFFT"}
AUDIO_TYPES = {"audio", "audioFFT"}
FILTER_IMAGE = "inputImage"
TRANSITION_IMAGES = {"startImage", "endImage"}
IMAGE_NAMES = {FILTER_IMAGE, *TRANSITION_IMAGES}
MAX_BOUND_IMAGES = 4
MAX_IMPORTED_IMAGES = 4
HOST_NAMES = {
    "main",
    "TIME",
    "TIMEDELTA",
    "DATE",
    "FRAMEINDEX",
    "PASSINDEX",
    "RENDERSIZE",
    "isf_FragNormCoord",
    "vv_FragNormCoord",
    "IMG_PIXEL",
    "IMG_NORM_PIXEL",
    "IMG_THIS_PIXEL",
    "IMG_THIS_NORM_PIXEL",
    "IMG_SIZE",
}


def _typed_value(kind, value, label):
    if kind == "bool":
        if type(value) in (bool, int, float) and value in (0, 1):
            return bool(value)
        raise ValueError(f"{label} must be a boolean or 0 or 1")
    if kind == "long":
        return integer(value, label, minimum=-(2**31), maximum=2**31 - 1)
    if kind in {"point2D", "color"}:
        length = 2 if kind == "point2D" else 4
        if not isinstance(value, list) or len(value) != length:
            raise ValueError(f"{label} must have {length} components")
        minimum, maximum = (0, 1) if kind == "color" else (-GLSL_FLOAT_MAX, GLSL_FLOAT_MAX)
        return [_float_value(component, label, minimum, maximum) for component in value]
    return _float_value(value, label, -GLSL_FLOAT_MAX, GLSL_FLOAT_MAX)


def _float_value(value, label, minimum, maximum):
    try:
        return number(value, label, minimum=minimum, maximum=maximum)
    except OverflowError as exc:
        raise ValueError(f"{label} exceeds the finite shader number range") from exc


def _exceeds(left, right):
    if isinstance(left, list):
        return any(a > b for a, b in zip(left, right, strict=True))
    return left > right


def _check_bounds(value, control, label):
    if ("minimum" in control and _exceeds(control["minimum"], value)) or (
        "maximum" in control and _exceeds(value, control["maximum"])
    ):
        raise ValueError(f"{label} is outside the declared range")


def _choices(entry, control, label):
    values, labels = entry.get("VALUES"), entry.get("LABELS")
    if (
        not isinstance(values, list)
        or not values
        or not isinstance(labels, list)
        or len(values) != len(labels)
        or any(not isinstance(text, str) for text in labels)
    ):
        raise ValueError(f"{label} needs equally sized, nonempty VALUES and LABELS arrays")
    choices = []
    for value, text in zip(values, labels, strict=True):
        value = _typed_value("long", value, f"{label} VALUES")
        _check_bounds(value, control, f"{label} VALUES")
        choices.append({"value": value, "label": text})
    for key in ("default", "identity"):
        if key in control and control[key] not in values:
            raise ValueError(f"{label} {key.upper()} must be in VALUES")
    return choices


def _input(entry, index, *, report_invalid_defaults=False):
    label = f"ISF INPUTS[{index}]"
    if not isinstance(entry, dict):
        raise ValueError(f"{label} must be an object")
    kind = entry.get("TYPE")
    if not isinstance(kind, str) or kind not in INPUT_TYPES:
        raise ValueError(f"{label} TYPE must be one of {', '.join(sorted(INPUT_TYPES))}")
    allowed = {"NAME", "TYPE", "LABEL"}
    if kind in AUDIO_TYPES:
        allowed.add("MAX")
    if kind not in {"image", "event", *AUDIO_TYPES}:
        allowed |= {"DEFAULT", "IDENTITY"}
    if kind not in {"image", "event", *AUDIO_TYPES}:
        allowed |= {"MIN", "MAX"}
    if kind == "long":
        allowed |= {"VALUES", "LABELS"}
    if kind == "image" and "DEFAULT" in entry and entry["DEFAULT"] is None:
        # Null is an inert legacy placeholder, never a source binding.
        entry = {key: value for key, value in entry.items() if key != "DEFAULT"}
    fields(entry, allowed, label)
    name = entry.get("NAME")
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name)
        or name.startswith("gl_")
        or "__" in name
        or name in HOST_NAMES
        or (name in IMAGE_NAMES and kind != "image")
    ):
        raise ValueError(
            f"{label} NAME must be a non-reserved ASCII shader identifier of up to 64 characters"
        )
    label = f"ISF input {name}"
    control = {"name": name, "type": kind}
    if "LABEL" in entry:
        if not isinstance(entry["LABEL"], str):
            raise ValueError(f"{label} LABEL must be a string")
        control["label"] = entry["LABEL"]
    if kind in AUDIO_TYPES:
        if "MAX" in entry:
            control["maximum_samples"] = integer(entry["MAX"], f"{label} MAX", minimum=1, maximum=4096)
        return control
    for key, field in (
        ("MIN", "minimum"),
        ("MAX", "maximum"),
        ("DEFAULT", "default"),
        ("IDENTITY", "identity"),
    ):
        if key in entry:
            control[field] = _typed_value(kind, entry[key], f"{label} {key}")
    if kind == "bool" and (control.get("minimum", False) or not control.get("maximum", True)):
        raise ValueError(f"{label} legacy bool bounds must be false to true")
    if "minimum" in control and "maximum" in control and _exceeds(control["minimum"], control["maximum"]):
        raise ValueError(f"{label} MIN exceeds MAX")
    if (
        report_invalid_defaults and kind == "float" and name != "progress"
        and {"default", "minimum", "maximum"} <= control.keys()
        and not control["minimum"] <= control["default"] <= control["maximum"]
    ):
        # Keep the author value for explanation, never as a fallback or a
        # hint to widen the declared range. Runtime must bind an explicit value.
        control["invalid_default"] = control.pop("default")
    for key in ("default", "identity"):
        if key in control:
            _check_bounds(control[key], control, f"{label} {key.upper()}")
    if "VALUES" in entry or "LABELS" in entry:
        control["choices"] = _choices(entry, control, label)
    return control


def _kind(inputs):
    by_name = {control["name"]: control for control in inputs}
    if len(by_name) != len(inputs):
        raise ValueError("Duplicate ISF input NAME")
    images = {name for name, control in by_name.items() if control["type"] == "image"}
    if not images & TRANSITION_IMAGES:
        return "filter" if FILTER_IMAGE in images else "generator"
    if not TRANSITION_IMAGES <= images or FILTER_IMAGE in images:
        raise ValueError(
            "ISF image inputs must declare the complete startImage/endImage pair without inputImage"
        )
    progress = by_name.get("progress", {})
    if progress.get("type") != "float" or progress.get("minimum", 0) != 0 or progress.get("maximum", 1) != 1:
        raise ValueError("ISF transition requires float progress with a 0 to 1 range")
    for key in ("default", "identity"):
        if key in progress:
            _check_bounds(progress[key], {"minimum": 0, "maximum": 1}, f"ISF transition progress {key}")
    return "transition"


def extra_image_names(inputs):
    return [c["name"] for c in inputs if c["type"] == "image" and c["name"] not in IMAGE_NAMES]


def event_names(inputs):
    return [c["name"] for c in inputs if c["type"] == "event"]


def input_counts(inputs, imports=()):
    """Account for uniform values separately from sampled texture bindings."""
    images = sum(c["type"] == "image" for c in inputs)
    audio = sum(c["type"] in AUDIO_TYPES for c in inputs)
    return dict(
        declared_inputs=len(inputs),
        value_inputs=len(inputs) - images - audio,
        image_inputs=images,
        audio_inputs=audio,
        imported_images=len(imports),
        input_samplers=images + audio + len(imports),
    )


def check_input_count(inputs, imports=()):
    counts = input_counts(inputs, imports)
    # The metadata ceiling already bounds scalar/vector declarations. A
    # float, colour or event is not a texture unit and must not spend one.
    if counts["declared_inputs"] > MAX_INPUTS:
        raise ValueError(f"ISF accepts up to {MAX_INPUTS} declared inputs")
    if counts["image_inputs"] > MAX_BOUND_IMAGES or counts["audio_inputs"] > 4:
        raise ValueError("ISF accepts up to four image inputs and four audio inputs")
    if counts["imported_images"] > MAX_IMPORTED_IMAGES:
        raise ValueError("ISF accepts up to four imported still textures")
    return counts


def _imports(entries, inputs):
    """Validate inert import hints without resolving or reading their paths."""
    if not isinstance(entries, dict) or len(entries) > MAX_IMPORTED_IMAGES:
        raise ValueError("ISF IMPORTED must name up to four still textures")
    occupied = HOST_NAMES | IMAGE_NAMES | {row["name"] for row in inputs}
    imports = []
    for name, entry in entries.items():
        if (
            not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name)
            or name in occupied
            or name.startswith(("gl_", "isf_"))
            or "__" in name
            or name == "progress"
        ):
            raise ValueError("ISF imported resources must have unique non-reserved names")
        fields(entry, {"PATH"}, "ISF imported texture")
        path = entry.get("PATH")
        if (
            not isinstance(path, str)
            or not 1 <= len(path) <= 256
            or any(ord(c) < 32 or c in "\\:?#" for c in path)
            or any(part in {"", ".", ".."} for part in path.split("/"))
        ):
            raise ValueError("ISF imported resources need a portable relative PATH hint")
        imports.append(dict(name=name, path_hint=path))
    return imports


def shader_inputs(meta):
    return meta["inputs"] + [{"name": row["name"], "type": "image"} for row in meta.get("imports", [])]


MAX_PASSES = 12


def _passes(rows, inputs):
    """Parse a bounded ordered ISF pass plan without opening a GL context."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PASSES:
        raise ValueError(f"ISF needs one to {MAX_PASSES} passes")
    occupied = HOST_NAMES | IMAGE_NAMES | {item["name"] for item in inputs}
    plan = []
    for index, item in enumerate(rows):
        fields(
            item, {"TARGET", "PERSISTENT", "persistent", "FLOAT", "WIDTH", "HEIGHT", "DESCRIPTION", "NAME", "MAIN"},
            "ISF named pass",
        )
        label = item.get("NAME")
        if "NAME" in item and (not isinstance(label, str) or not 1 <= len(label) <= 128):
            raise ValueError("ISF pass NAME must be text of 1–128 characters")
        if item.get("MAIN", "main") != "main":
            raise ValueError("ISF MAIN can only name the checked main entry point")
        description = item.get("DESCRIPTION")
        if "DESCRIPTION" in item and (not isinstance(description, str) or len(description) > 1024):
            raise ValueError("ISF pass DESCRIPTION must be text up to 1024 characters")
        display = {}
        if description is not None:
            display["description"] = description
        if label is not None:
            display["label"] = label
        if item.keys() <= {"DESCRIPTION", "NAME", "MAIN", "FLOAT"} and index == len(rows) - 1:
            if "FLOAT" in item:
                if type(item["FLOAT"]) is not bool:
                    raise ValueError("ISF FLOAT pass option must be boolean")
                display["float"] = item["FLOAT"]
            plan.append(display)
            continue
        target = item.get("TARGET")
        if (
            not isinstance(target, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", target)
            or target in occupied
            or target.startswith(("gl_", "isf_"))
            or "__" in target
        ):
            raise ValueError("ISF named pass needs a unique non-reserved target")
        occupied.add(target)
        passed = {"target": target, **display}
        if "persistent" in item:
            if "PERSISTENT" in item:
                raise ValueError("ISF pass must not declare both persistent and PERSISTENT")
            item = dict(item)
            item["PERSISTENT"] = item.pop("persistent")
        for field in ("PERSISTENT", "FLOAT"):
            v = item.get(field, False)
            if type(v) is not bool:
                raise ValueError(f"ISF {field} pass option must be boolean")
            passed[field.lower()] = v
        for field in ("WIDTH", "HEIGHT"):
            v = item.get(field, f"${field}")
            pass_dimension(v, field, MAX_PASS_SIDE, declarations=inputs)
            passed[field.lower()] = v
        plan.append(passed)
    return plan


class _HeaderPairs(list):
    """Preserve the distinction between JSON objects and arrays on recovery."""


def _isf_header(text):
    try:
        return parse_json(text), False
    except ValueError as exc:
        if str(exc) != "Duplicate JSON key: DESCRIPTION":
            raise

    raw = json.loads(text, object_pairs_hook=_HeaderPairs)
    if not isinstance(raw, _HeaderPairs):
        raise ValueError("Duplicate JSON key: DESCRIPTION")
    descriptions = [value for key, value in raw if key == "DESCRIPTION"]
    if (
        len(descriptions) != 2 or not all(isinstance(value, str) for value in descriptions)
        or sum(value == "" for value in descriptions) != 1
        or not any(value.strip() for value in descriptions)
    ):
        raise ValueError("Duplicate JSON key: DESCRIPTION")

    def unique(value):
        if isinstance(value, _HeaderPairs):
            output = {}
            for key, inner in value:
                if key in output:
                    raise ValueError(f"Duplicate JSON key: {key}")
                output[key] = unique(inner)
            return output
        if isinstance(value, list):
            return [unique(item) for item in value]
        return value

    # Only the one blank, root-level descriptive string can be dropped.
    # Every nested object remains strict, and nonfinite values cannot enter.
    cleaned = unique(_HeaderPairs((key, value) for key, value in raw if key != "DESCRIPTION" or value != ""))
    return parse_json(json.dumps(cleaned, allow_nan=False)), True


def _metadata(source, *, report_invalid_defaults=False):
    text = source.decode("utf-8-sig").lstrip()
    end = text.find("*/", 2)
    if not text.startswith("/*") or end < 0 or not text[end + 2 :].strip():
        raise ValueError("ISF needs a leading JSON block comment followed by a fragment body")
    try:
        header = text[2:end]
        if sha256(source).hexdigest() == CITY_FRAGMENT_SHA256:
            header = clean_city_metadata(header)
        data, legacy_description = _isf_header(header)
    except RecursionError as exc:
        raise ValueError("ISF metadata is nested too deeply") from exc
    fields(
        data,
        {"ISFVSN", "VSN", "DESCRIPTION", "CREDIT", "CATEGORIES", "KEYWORDS", "INPUTS", "IMPORTED", "PASSES"},
        "ISF metadata",
    )
    version = data.get("ISFVSN")
    declared = "ISFVSN" in data
    if not declared and "INPUTS" in data and not ({"IMPORTED", "PASSES"} & data.keys()):
        # The original ISF spec omitted the version key. Restrict its
        # compatibility route to declared inputs and a single screen pass.
        version = "1.0"
    elif type(version) in (int, float) and version == 2:
        version = "2"
    elif version not in ("2", "2.0"):
        raise ValueError("ISFVSN must be 2 or 2.0; legacy omission requires INPUTS and a single screen pass")
    entries = data.get("INPUTS", [])
    if not isinstance(entries, list) or len(entries) > MAX_INPUTS:
        raise ValueError(f"ISF INPUTS must be an array of up to {MAX_INPUTS} entries")
    radial_range = None
    if sha256(source).hexdigest() == RADIAL_SPECTROGRAM_SHA256:
        normalized = []
        for entry in entries:
            if (
                isinstance(entry, dict) and entry.get("NAME") == "size" and entry.get("TYPE") == "float"
                and entry.get("MIN") == 1 and entry.get("MAX") == 0.05 and entry.get("DEFAULT") == 0.001
            ):
                radial_range = dict(
                    authored={"minimum": 1, "maximum": 0.05, "default": 0.001},
                    accepted={"minimum": 0.0, "maximum": 0.05},
                    requires_explicit_value=True,
                )
                entry = {key: value for key, value in entry.items() if key != "DEFAULT"}
                entry["MIN"] = 0.0
            normalized.append(entry)
        entries = normalized
    inputs = [
        _input(entry, index, report_invalid_defaults=report_invalid_defaults)
        for index, entry in enumerate(entries)
    ]
    imports = _imports(data.get("IMPORTED", {}), inputs)
    passes = _passes(data.get("PASSES", [{}]), [*inputs, *imports])
    result = {
        "isf_version": version,
        "isf_version_declared": declared,
        "kind": _kind(inputs),
        "passes": len(passes),
        "pass_plan": passes,
        "inputs": inputs,
        "imports": imports,
    }
    if legacy_description:
        result["legacy_blank_description"] = True
    if radial_range:
        result["legacy_radial_size"] = radial_range
    for key, field in (("DESCRIPTION", "description"), ("CREDIT", "credit"), ("VSN", "shader_version")):
        if key in data:
            if not isinstance(data[key], str):
                raise ValueError(f"ISF {key} must be a string")
            result[field] = data[key]
    if "CATEGORIES" in data:
        categories = data["CATEGORIES"]
        if not isinstance(categories, list) or any(not isinstance(category, str) for category in categories):
            raise ValueError("ISF CATEGORIES must be an array of strings")
        result["categories"] = categories
    if "KEYWORDS" in data:
        keywords = data["KEYWORDS"]
        if (
            not isinstance(keywords, list) or len(keywords) > 64
            or any(not isinstance(word, str) or not 1 <= len(word) <= 128 for word in keywords)
        ):
            raise ValueError("ISF KEYWORDS must be at most 64 strings of 1–128 characters")
        result["keywords"] = keywords
    return result


def inspect_isf(path, *, expected_sha256=None):
    """Return typed metadata and provenance for one local ISF file."""
    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256)
    ):
        raise ValueError("Expected ISF SHA-256 must be 64 hexadecimal characters")
    path = Path(path)
    if not path.is_file():
        raise ValueError("ISF input must be a local regular file")
    with path.open("rb") as stream:
        source = stream.read(MAX_SHADER_BYTES + 1)
    if len(source) > MAX_SHADER_BYTES:
        raise ValueError(f"ISF file exceeds {MAX_SHADER_BYTES} bytes")
    digest = sha256(source).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise ValueError("ISF input SHA-256 mismatch")
    return {
        "schema": "framerudiments.isf-metadata.v1",
        "scope": "metadata_only",
        "source": {"sha256": digest, "bytes": len(source)},
        **_metadata(source),
    }
