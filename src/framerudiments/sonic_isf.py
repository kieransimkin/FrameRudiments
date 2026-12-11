"""Explicitly trusted, pinned ISF generators, filters, transitions and feedback."""

from collections import OrderedDict
from datetime import datetime, timedelta
from hashlib import sha256
import math
from pathlib import Path
import re

import numpy as np
from PIL import Image

from .gl_shader_guard import FORBIDDEN_STATEMENTS, PURE_CALLS
from .isf_compat import MAX_SOURCE_CHARS, LEGACY_FUNCTION_PREFIX, desktop_fragment, legacy_helper_names
from .isf_vertex import extract_varyings, varying_declarations, varying_types, vertex_profile, vertex_source
from .isf_body_guard import (
    FRAGMENT_RESULT, ISF_PRIVATE, ISFBodyChecker, MAX_ISF_SOURCE_TOKENS, MAX_LOOP_BOUND, OUTPUT, WRAPPER, split_functions,
)
from .io import fields, integer
from .isf_metadata import (
    AUDIO_TYPES,
    _check_bounds,
    _metadata,
    _typed_value,
    check_input_count,
    event_names,
    extra_image_names,
    input_counts,
    shader_inputs,
)
from .isf_palette import PALETTE_PREFIX
from .isf_sort_network import lower_grid_gathers
from .isf_truchet import lower_truchet
from .isf_glyphs import COST_BODY, GLYPH_CALL, GLYPH_PREFIX, glyph_glsl, lower_glyph_decoder
from .isf_legacy_profiles import CITY_FRAGMENT_SHA256, CITY_VERTEX_PROFILE, city_vertex, compile_reviewed
from .isf_circle_trail import lower_circle_trail
from .isf_cmyk_dots import lower_cmyk_dots
from .isf_lattice import lower_lattice
from .isf_histogram_window import lower_histogram_window
from .isf_pass_return import lower_pass_return
from .isf_pass_size import MAX_PASS_SIDE, pass_dimension
from .isf_image_input import ISFImageInput

GLSL_TYPES = {
    "float": "float",
    "bool": "bool",
    "event": "bool",
    "long": "int",
    "point2D": "vec2",
    "color": "vec4",
    "image": "sampler2D",
    "audio": "sampler2D",
    "audioFFT": "sampler2D",
}
HOST = {
    "TIME": "float",
    "TIMEDELTA": "float",
    "DATE": "vec4",
    "RENDERSIZE": "vec2",
    "FRAMEINDEX": "int",
    "PASSINDEX": "int",
    "isf_FragNormCoord": "vec2",
    "gl_FragCoord": "vec4",
}
HELPERS = {"IMG_NORM_PIXEL", "IMG_PIXEL", "IMG_THIS_PIXEL", "IMG_THIS_NORM_PIXEL", "IMG_SIZE"}
MAX_BYTES = 64 * 1024
FFT_SIZE = 2048
MAX_CHECKPOINT_BYTES = 32 * 1024 * 1024
MAX_EVENT_PULSES = 4096
UTC_START = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
LAST_SECOND_OF_DAY_F32 = float(np.nextafter(np.float32(86400), np.float32(0)))
# A reviewed legacy control collides with the GLSL length() builtin.
LEGACY_VALUE_NAMES = {"length": "float"}
UNIFORM_ALIAS_PREFIX = "isf_host_input_"
LEGACY_IMAGE_RECT = re.compile(r"\b_[A-Za-z_][A-Za-z_0-9]*_imgRect\b")
VERTEX = """#version 330
out vec2 isf_FragNormCoord;
void main() {
    vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
    isf_FragNormCoord = p * 0.5 + 0.5;
    gl_Position = vec4(p, 0.0, 1.0);
}
"""
LIBRARY = """
vec4 IMG_NORM_PIXEL(sampler2D tex, vec2 uv) { return texture(tex, uv); }
vec2 IMG_SIZE(sampler2D tex) { return vec2(textureSize(tex, 0)); }
vec4 IMG_PIXEL(sampler2D tex, vec2 pixel) { return IMG_NORM_PIXEL(tex, pixel / IMG_SIZE(tex)); }
vec4 IMG_THIS_PIXEL(sampler2D tex) { return IMG_PIXEL(tex, gl_FragCoord.xy); }
vec4 IMG_THIS_NORM_PIXEL(sampler2D tex) { return IMG_NORM_PIXEL(tex, isf_FragNormCoord); }
"""


def _event_schedule(project, config, names):
    """Bind momentary uniforms to an immutable schedule on the existing ISF clock."""
    fields(config, set(names), "ISF events")
    last_frame = math.ceil(project.slice_duration * project.fps) - 1
    schedule, total = {}, 0
    for name in names:
        frames = config.get(name, [])
        label = f"ISF event {name}"
        if not isinstance(frames, list):
            raise ValueError(f"{label} must be a list of source frame indices")
        total += len(frames)
        if total > MAX_EVENT_PULSES:
            raise ValueError("ISF events accept at most 4096 pulses per layer")
        previous = -1
        for frame in frames:
            integer(frame, f"{label} frame", maximum=last_frame)
            if frame <= previous:
                raise ValueError(f"{label} frames must be strictly increasing")
            previous = frame
        schedule[name] = frozenset(frames)
    return schedule


def _date_start(value, duration):
    if not isinstance(value, str) or not UTC_START.fullmatch(value):
        raise ValueError("ISF DATE needs date_start_utc as an ISO 8601 timestamp ending in Z")
    try:
        start = datetime.fromisoformat(value[:-1] + "+00:00")
        start + timedelta(seconds=float(duration))
    except (ValueError, OverflowError) as exc:
        raise ValueError("ISF date_start_utc and the excerpt must fit the UTC calendar") from exc
    return start


def _date_at(start, elapsed):
    now = start + timedelta(seconds=float(elapsed))
    second = now.hour * 3600 + now.minute * 60 + now.second + now.microsecond / 1_000_000
    # Keep GLSL's single-precision conversion inside the current day until
    # the calendar actually rolls over.
    return float(now.year), float(now.month), float(now.day), min(second, LAST_SECOND_OF_DAY_F32)


def _integer_control_bounds(controls):
    bounds = {}
    for item in controls:
        if item["type"] != "long":
            continue
        if choices := item.get("choices"):
            values = [choice["value"] for choice in choices]
            lo, hi = min(values), max(values)
        else:
            lo, hi = item.get("minimum"), item.get("maximum")
        if type(lo) is int and type(hi) is int and -MAX_LOOP_BOUND <= lo <= hi <= MAX_LOOP_BOUND:
            bounds[item["name"]] = (lo, hi)
    return bounds


def micro_pass_sizes(plan):
    """Use only immutable named raster sizes, not estimates or uniform bounds."""
    result = {}
    for index, row in enumerate(plan):
        if row.get("target") is None:
            continue
        width, height = (str(row.get(axis)) for axis in ("width", "height"))
        if width in {"1", "2"} and height in {"1", "2"} and int(width) * int(height) <= 2:
            result[index] = int(width) * int(height)
    return result


def compile_fragment(raw, controls, targets=(), *, vertex=None, pass_count=None, micro_passes=None):
    """Translate the one ISF output assignment into the existing guarded grammar."""
    text = raw.decode("utf-8-sig").lstrip()
    input_types = {c["name"]: GLSL_TYPES[c["type"]] for c in controls}
    names = list(input_types) + list(targets)
    uniform_aliases = {
        name: UNIFORM_ALIAS_PREFIX + name
        for name, kind in LEGACY_VALUE_NAMES.items()
        if input_types.get(name) == kind
    }
    scopes = dict(HOST, **{uniform_aliases.get(name, name): kind for name, kind in input_types.items()})
    scopes.update({name: "sampler2D" for name in targets})
    if any(
        name.startswith((UNIFORM_ALIAS_PREFIX, LEGACY_FUNCTION_PREFIX, PALETTE_PREFIX, GLYPH_PREFIX))
        or LEGACY_IMAGE_RECT.fullmatch(name)
        or (name in PURE_CALLS and (name not in uniform_aliases or name in targets))
        or name in {"vv_FragNormCoord", "transition", "isf_arg", FRAGMENT_RESULT, OUTPUT, WRAPPER}
        for name in names
    ):
        raise ValueError("ISF audio input shadows a host function or reserved name")
    reserved = (
        set(scopes)
        | HELPERS
        | PURE_CALLS
        | ISF_PRIVATE
        | FORBIDDEN_STATEMENTS
        | {
            "transition",
            "void",
            "const",
            "return",
            "true",
            "false",
            "sampler2D",
            WRAPPER,
        }
    )
    native = compile_reviewed(
        raw, scopes, fragment_result=FRAGMENT_RESULT, library=LIBRARY, vertex=vertex,
    )
    if native is not None:
        return native
    clean, compatibility = desktop_fragment(text[text.index("*/") + 2 :], reserved=reserved)
    if compatibility.get("sorting_macros"):
        clean, compatibility["grid_gathers"] = lower_grid_gathers(clean,MAX_SOURCE_CHARS,MAX_ISF_SOURCE_TOKENS)
    if re.search(rf"\b{UNIFORM_ALIAS_PREFIX}[A-Za-z_0-9]*", clean):
        raise ValueError("ISF shader uses a reserved uniform alias")
    if re.search(rf"\b{GLYPH_PREFIX}[A-Za-z_0-9]*", clean):
        raise ValueError("ISF shader uses the reserved packed glyph prefix")
    clean, glyphs, glyph_clock = lower_glyph_decoder(clean)
    unit_sizes = {
        c["name"] for c in controls
        if c["type"] == "float" and c.get("minimum") == 0.0 and c.get("maximum") == 1.0
    } - set(targets)
    clean, truchet = lower_truchet(clean, unit_sizes)
    if truchet:
        compatibility["truchet_tiles"] = True
    if targets:
        clean, pass_return = lower_pass_return(clean)
        if pass_return:
            compatibility["early_pass_return"] = True
    if micro_passes:
        clean, histogram_window = lower_histogram_window(clean, controls)
        if histogram_window:
            compatibility["bounded_histogram_window"] = True
    if input_types.get("inputImage") == "sampler2D":
        clean, wraps, folded = lower_lattice(clean)
        if wraps:
            compatibility["vector_lattice_helpers"] = wraps
            compatibility["folded_lattice_opacity"] = folded
        clean, vectorized_inks = lower_cmyk_dots(clean)
        if vectorized_inks:
            compatibility["cmyk_vectorized_inks"] = True
    clean, circle_trail = lower_circle_trail(clean, controls, targets)
    if circle_trail:
        compatibility["circle_trail_first_hit"] = True
    # Do not rename actual builtin calls. No admitted swizzle can be
    # named length, but excluding dotted identifiers keeps the split clear.
    for name, alias in uniform_aliases.items():
        clean = re.sub(rf"(?<![.\w]){name}\b(?!\s*\()", alias, clean)
    # VIDVOX's legacy pixel rectangle is host data, not an extra image
    # binding. Admit it only for an existing pinned image (including imports).
    image_rects = {
        f"_{item['name']}_imgRect": item["name"] for item in controls if item["type"] == "image"
    }
    requested_rects = set(LEGACY_IMAGE_RECT.findall(clean))
    if unknown := requested_rects - image_rects.keys():
        raise ValueError(f"ISF legacy image rectangle requires a declared image: {min(unknown)}")
    image_rects = {name: image_rects[name] for name in sorted(requested_rects)}
    scopes.update(dict.fromkeys(image_rects, "vec4"))
    reserved.update(image_rects)
    clean, legacy_coord_reads = re.subn(r"(?<![.\w])vv_FragNormCoord\b", "isf_FragNormCoord", clean)
    clean, legacy_helpers = legacy_helper_names(clean)
    clean, varyings = extract_varyings(clean, vertex, reserved, scopes)
    scopes.update(varying_types(vertex, varyings))
    local_controls = {
        item["name"] for item in controls if item["type"] not in {"event", "image", *AUDIO_TYPES}
    } - uniform_aliases.keys() - HOST.keys() - {"progress"}
    control_bounds = _integer_control_bounds(controls)
    # Integer endpoints are exactly representable as GLSL floats. The
    # metadata validator limits the value before conversion on the GPU.
    float_bounds = {}
    for item in controls:
        if item["type"] != "float" or item["name"] not in local_controls:
            continue
        lo, hi = item.get("minimum"), item.get("maximum")
        if lo is not None and hi is not None and 0 <= lo <= hi <= 15 and lo == int(lo) and hi == int(hi):
            float_bounds[item["name"]] = (int(lo), int(hi))
    # A project cannot set a manual long to anything outside its declared
    # choices. Only that exact finite host domain establishes exhaustiveness.
    control_choices = {
        item["name"]: frozenset(choice["value"] for choice in item["choices"])
        for item in controls if item["type"] == "long" and item.get("choices")
        and item["name"] in local_controls
    }
    body, helpers, functions, constants, loop_constants, source_tokens, aliases, constant_array_elements, records = (
        split_functions(
            clean, scopes, HELPERS, local_controls=local_controls, control_bounds=control_bounds,
            control_choices=control_choices, float_bounds=float_bounds,
            forward_images={
                item["name"] for item in controls
                if item["type"] == "image" and item["name"] in {"startImage", "endImage"}
            } - set(targets),
            shadowable=(
                {name for name, kind in input_types.items() if kind != "sampler2D"}
                - uniform_aliases.keys() - HOST.keys()
            ),
        )
    )
    if glyphs is not None:
        checked = f"float {GLYPH_CALL}(float code, vec2 point) {{  {COST_BODY}  }}"
        if helpers.count(checked) != 1:
            raise ValueError("ISF packed glyph helper must pass its unchanged work check")
        # 96 rows × 10 tokens per uvec4 plus declaration/array separators.
        if source_tokens + 1080 > MAX_ISF_SOURCE_TOKENS:
            raise ValueError("ISF packed glyph table exceeds its source token budget")
        helpers = helpers.replace(checked, glyph_glsl(glyphs))
        compatibility["packed_glyphs"] = len(glyphs)
        if glyph_clock:
            compatibility["packed_glyph_clock"] = True
    if re.search(rf"\b(?:return|{OUTPUT})\b", body):
        raise ValueError("ISF audio has a reserved result name or an early return")
    # Each ISF output write is an ordinary assignment to our private accumulator.
    writes = r"\bgl_FragColor(?=\s*(?:\.\s*[A-Za-z]{1,4}\s*)?=(?!=))"
    translated, assignments = re.subn(writes, OUTPUT, body)
    if not assignments or re.search(r"\bgl_FragColor\b", translated):
        raise ValueError("ISF requires explicit gl_FragColor assignments")
    partial_output = re.search(rf"\b{OUTPUT}\s*\.", translated) is not None
    checker = ISFBodyChecker(
        translated, dict(scopes, **constants), HELPERS, functions=functions,
        loop_constants=loop_constants, pass_targets=targets,
        local_controls=local_controls, control_bounds=control_bounds, control_choices=control_choices,
        float_bounds=float_bounds, records=records, micro_passes=micro_passes, circle_trail=circle_trail,
        local_callables={name for name, report in functions.items() if "global_alias_type" not in report},
    )
    report = checker.inspect(complete_output=partial_output)
    for key in (
        "deferred_locals", "short_arms", "return_sites", "component_initializers", "literal_indices",
        "counted_indices", "array_elements", "clamped_indices", "break_sites", "continue_sites",
        "empty_statements", "local_precision_qualifiers", "scoped_value_bindings", "control_loops",
        "exhaustive_choice_chains", "inlined_image_reads", "bounded_float_loops", "zero_witnesses", "counted_witnesses",
        "unevaluated_initializers", "palette_cells", "overload_forwards", "discarded_image_reads",
        "unrolled_radial_taps", "unrolled_radial_tokens",
    ):
        report[key] += sum(row[key] for row in functions.values())
    if source_tokens + report["unrolled_radial_tokens"] > MAX_ISF_SOURCE_TOKENS:
        raise ValueError("ISF radial expansion exceeds its source token limit")
    source = (
        f"vec4 {WRAPPER}(vec2 isf_arg) {{vec4 {OUTPUT} = vec4(0); "
        f"{checker.rendered_source()} return {OUTPUT};}}"
    )
    uniforms = "\n".join(
        f"uniform {ty} {key};"
        for key, ty in scopes.items()
        if key not in {"isf_FragNormCoord", "gl_FragCoord", *varyings}
    )
    fragment = (
        f"#version 330\nin vec2 isf_FragNormCoord;\nout vec4 {FRAGMENT_RESULT};\n"
        + varying_declarations(vertex, varyings, "in")
        + "\n"
        + uniforms
        + "\n"
        + LIBRARY
        + helpers
        + "\n"
        + source
        + f"\nvoid main() {{ {FRAGMENT_RESULT} = {WRAPPER}(isf_FragNormCoord); }}"
    )
    total_steps, total_calls, total_work = checker._pass_budget()
    if checker.micro_work:
        compatibility["micro_pass_work"] = {
            str(index): dict(zip(("steps", "calls", "expression_tokens"), work, strict=True),
                             pixels=checker.micro_passes[index])
            for index, work in checker.micro_work.items()
        }
    return fragment, dict(
        report,
        helpers=sum(row["implementations"] for row in functions.values()) - aliases,
        overloaded_helpers=sum(row["implementations"] > 1 for row in functions.values()),
        global_aliases=aliases,
        constant_array_elements=constant_array_elements,
        source_tokens=source_tokens,
        constants=len(constants),
        uniforms=sorted(scopes),
        policy="trusted-isf-circle-trail-v55",
        record_types={name: list(fields) for name, fields in records.items()},
        pass_reads=checker.checked_pass_reads(pass_count, helpers),
        pass_budget_chains=checker.pass_budget_chains,
        whole_source_steps=total_steps,
        whole_source_calls=total_calls,
        whole_source_expression_tokens=total_work,
        choice_dispatch_helpers=sum("choice_contract" in row for row in functions.values()),
        requires_date_start_utc=re.search(r"\bDATE\b", clean) is not None,
        legacy_coord_reads=legacy_coord_reads,
        legacy_helpers=legacy_helpers,
        image_rects=image_rects,
        uniform_aliases=uniform_aliases,
        varyings=varyings,
        vertex_profile=vertex,
        **compatibility,
    )


def window(pcm, end, count):
    end = min(len(pcm), max(0, end))
    first = max(0, end - count)
    a = np.zeros((count, 2), dtype=np.float32)
    if end > first:
        a[-(end - first) :] = pcm[first:end]
    return a


def audio_texture(pcm, end, kind, count):
    if kind == "audio":
        return np.ascontiguousarray((0.5 + 0.5 * np.clip(window(pcm, end, count).T, -1, 1)), dtype="<f4")
    taper = np.hanning(FFT_SIZE)
    data = window(pcm, end, FFT_SIZE) * taper[:, None]
    magnitude = np.abs(np.fft.rfft(data, axis=0))[: FFT_SIZE // 2] * (2 / taper.sum())
    magnitude[0] *= 0.5
    edges = np.linspace(0, len(magnitude), count + 1).astype(int)
    pooled = [magnitude[a:b].max(axis=0) for a, b in zip(edges, edges[1:])]
    return np.ascontiguousarray(np.clip(np.asarray(pooled).T, 0, 1), dtype="<f4")


MAX_SAMPLER_SLOTS = 16
MAX_LAYER_PIXELS = 2_097_152


def _pool_transients(layout, reads):
    """Assign same-format textures to disjoint, write-before-read lifetimes."""
    if reads is None:
        return
    pools = []
    for index, row in enumerate(layout):
        name = row["target"]
        if name is None or row["persistent"]:
            continue
        readers = [i for i, names in enumerate(reads) if name in names]
        if readers and readers[0] <= index:
            continue
        if index == len(layout) - 1:
            readers.append(len(layout))  # The final display draw still reads it.
        last = max(readers, default=index)
        key = row["size"], row["dtype"]
        for slot, (slot_key, slot_end) in enumerate(pools):
            if slot_key == key and slot_end < index:
                pools[slot] = key, last
                break
        else:
            slot = len(pools)
            pools.append((key, last))
        row["pool_slot"] = slot


def _working_texture_bytes(layout, size, image_bytes):
    total = size[0] * size[1] * 4 + image_bytes
    allocated = set()
    for row in layout:
        if row["target"] is None:
            if row["dtype"] == "f4":
                # One transient final surface, in addition to the RGBA8
                # compositor readback. It is never sampled by the effect.
                total += row["size"][0] * row["size"][1] * 16
            continue
        width, height = row["size"]
        surface = width * height * (16 if row["dtype"] == "f4" else 4)
        if "pool_slot" not in row:
            total += 2 * surface
        elif (slot := row["pool_slot"]) not in allocated:
            allocated.add(slot)
            total += surface
    return total + (4 if allocated else 0)  # A transparent dummy for inactive target samplers.


def plans(meta, size, *, controls=None, pass_reads=None):
    if (
        len(size) != 2
        or any(type(d) is not int or not 1 <= d <= MAX_PASS_SIDE for d in size)
        or size[0] * size[1] > MAX_LAYER_PIXELS
    ):
        raise ValueError("ISF target exceeds the 2048-side / 2 Mi-pixel budget")
    result = []
    sizing = dict(declarations=meta.get("inputs", ()), values=controls)
    for row in meta["pass_plan"]:
        if "target" not in row:
            result.append(dict(target=None, size=size, dtype="f4" if row.get("float") else "f1", persistent=False))
        else:
            w = pass_dimension(row["width"], "WIDTH", size[0], **sizing)
            h = pass_dimension(row["height"], "HEIGHT", size[1], **sizing)
            result.append(
                dict(
                    target=row["target"],
                    size=(w, h),
                    dtype="f4" if row["float"] else "f1",
                    persistent=row["persistent"],
                )
            )
        for key in ("description", "label"):
            if key in row:
                result[-1][key] = row[key]
    named = [p for p in result if p["target"]]
    samplers = input_counts(meta.get("inputs", ()), meta.get("imports", ()))["input_samplers"]
    if len(named) + samplers > MAX_SAMPLER_SLOTS:
        raise ValueError("ISF pass plan exceeds the portable 16 sampler slots")
    _pool_transients(result, pass_reads)
    return result


DISPLAY = """#version 330
in vec2 isf_FragNormCoord;
out vec4 out_color;
uniform sampler2D final_surface;
void main() { out_color = texture(final_surface, isf_FragNormCoord); }
"""


class TrustedISFAudio:
    def __init__(self, project, config, size):
        fields(
            config,
            {
                "shader",
                "trusted_shader",
                "controls",
                "events",
                "date_start_utc",
                "input_image",
                "transition",
                "vertex",
                "images",
                "imports",
            },
            "ISF",
        )
        if config.get("trusted_shader") is not True or "shader" not in config:
            raise ValueError("ISF audio requires an exact shader pin and trusted_shader: true")
        if size[0] * size[1] > MAX_LAYER_PIXELS or max(size) > MAX_PASS_SIDE:
            raise ValueError("ISF audio target exceeds the 2048-side / 2 Mi-pixel budget")
        ref = project.ref(config["shader"])
        with Path(ref["path"]).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or sha256(raw).hexdigest() != ref["sha256"]:
            raise ValueError("ISF audio shader exceeds 64 KiB or changed after pinning")
        meta = _metadata(raw, report_invalid_defaults=True)
        inputs = meta["inputs"]
        imports = meta["imports"]
        counts = check_input_count(inputs, imports)
        imported_names = [row["name"] for row in imports]
        pinned_imports = config.get("imports", {})
        fields(pinned_imports, set(imported_names), "ISF imports")
        missing_imports = [name for name in imported_names if name not in pinned_imports]
        if missing_imports:
            raise ValueError(f"ISF missing explicit imported texture pins: {missing_imports}")
        self.samplers = [c for c in inputs if c["type"] in AUDIO_TYPES]
        extra = extra_image_names(inputs)
        supplied = config.get("images", {})
        fields(supplied, set(extra), "ISF images")
        missing = [name for name in extra if name not in supplied]
        if missing:
            raise ValueError(f"ISF missing pinned image inputs: {missing}")
        if ("input_image" in config) != (meta["kind"] == "filter"):
            raise ValueError(
                "ISF inputImage filters require input_image; other shader kinds must not supply it"
            )
        is_transition = meta["kind"] == "transition"
        if ("transition" in config) != is_transition:
            raise ValueError(
                "ISF transitions require transition settings; other shader kinds must not supply them"
            )
        self.images = {}
        self.image_indices = {}
        self.timing = None
        if meta["kind"] == "filter":
            self.images["inputImage"] = ISFImageInput(project, config["input_image"])
        if is_transition:
            timing = config["transition"]
            required = {"start_image", "end_image", "start_seconds", "duration_seconds"}
            fields(timing, required, "ISF transition")
            if timing.keys() != required:
                raise ValueError(
                    "ISF transition requires start_image, end_image, start_seconds and duration_seconds"
                )
            begin = _typed_value("float", timing["start_seconds"], "ISF transition start_seconds")
            duration = _typed_value("float", timing["duration_seconds"], "ISF transition duration_seconds")
            # The end may coincide with the slice boundary (a half-open frame interval).
            if (
                begin < 0
                or duration <= 0
                or begin + duration <= begin
                or (begin + duration > float(project.slice_duration) + 1e-9)
            ):
                raise ValueError(
                    "ISF transition needs positive duration and a window within the source excerpt"
                )
            self.timing = (begin, duration)
            self.images = {
                "startImage": ISFImageInput(project, timing["start_image"]),
                "endImage": ISFImageInput(project, timing["end_image"]),
            }
        self.images.update({name: ISFImageInput(project, supplied[name]) for name in extra})
        # Metadata PATH is a hint, never a lookup. Only this explicit project binding is read.
        self.images.update(
            {name: ISFImageInput(project, {"file": pinned_imports[name]}) for name in imported_names}
        )
        self.events = _event_schedule(project, config.get("events", {}), event_names(inputs))
        driven = {"image", "event", *AUDIO_TYPES}
        manual = {c["name"] for c in inputs if c["type"] not in driven}
        if is_transition:
            manual.remove("progress")
        self.controls = {}
        overrides = config.get("controls", {})
        fields(overrides, manual, "ISF controls")
        for control in inputs:
            name, kind = control["name"], control["type"]
            if kind == "image":
                continue
            if kind in AUDIO_TYPES:
                cap = 4096 if kind == "audio" else FFT_SIZE // 2
                control["texture_width"] = control.get("maximum_samples", min(512, cap))
                if control["texture_width"] > cap:
                    raise ValueError("ISF audioFFT texture cannot exceed 1024 bins")
                continue
            if name not in manual:
                continue
            if "invalid_default" in control and name not in overrides:
                raise ValueError(f"ISF input {name} has an out-of-range DEFAULT; provide an explicit value in controls")
            value = overrides.get(name, control.get("default"))
            if value is None:
                raise ValueError(f"ISF audio needs a DEFAULT or explicit value for {name}")
            value = _typed_value(kind, value, name)
            _check_bounds(value, control, name)
            if "choices" in control and value not in [c["value"] for c in control["choices"]]:
                raise ValueError(f"ISF audio {name} not in declared choices")
            self.controls[name] = tuple(value) if isinstance(value, list) else value
        bound_bytes = sum(x.size[0] * x.size[1] * 4 for x in self.images.values())
        bound_bytes += sum(c["texture_width"] * 2 * 4 for c in self.samplers)
        companion = None
        reviewed_vertex = None
        if ref["sha256"] == CITY_FRAGMENT_SHA256:
            if "vertex" not in config:
                raise ValueError("City Lights needs an explicit reviewed vertex companion")
            vref = project.ref(config["vertex"])
            with Path(vref["path"]).open("rb") as stream:
                vraw = stream.read(MAX_BYTES + 1)
            reviewed_vertex = city_vertex(vraw, vref["sha256"])
            companion = dict(profile=CITY_VERTEX_PROFILE, sha256=vref["sha256"])
        elif "vertex" in config:
            vref = project.ref(config["vertex"])
            companion = vertex_profile(vref["path"], vref["sha256"])
        self.source, report = compile_fragment(
            raw,
            shader_inputs(meta),
            [p["target"] for p in meta["pass_plan"] if "target" in p],
            vertex=companion["profile"] if companion else None, pass_count=len(meta["pass_plan"]),
            micro_passes=micro_pass_sizes(meta["pass_plan"]),
        )
        self.pass_reads = report["pass_reads"]
        self.passes = plans(meta, size, controls=self.controls, pass_reads=self.pass_reads)
        self.persistent = [p["target"] for p in self.passes if p["persistent"]]
        if self.persistent and project.slice_duration * project.fps > 72_000:
            raise ValueError("ISF feedback accepts at most 72000 samples on its source-frame clock")
        self.date_start = None
        if report["requires_date_start_utc"]:
            self.date_start = _date_start(config.get("date_start_utc"), project.slice_duration)
        elif "date_start_utc" in config:
            raise ValueError("ISF date_start_utc is only used by shaders that read DATE")
        self.uniform_aliases = report["uniform_aliases"]
        self.image_rects = report["image_rects"]
        self.vertex = reviewed_vertex if reviewed_vertex is not None else (
            vertex_source(companion["profile"], report["varyings"]) if companion else VERTEX
        )
        self.vertices = 6 if companion else 3
        self.pcm, pcm_hash = None, None
        if self.samplers:
            try:
                from .sonic_scope import source_pcm
            except ImportError as exc:
                raise ValueError("ISF audio inputs require framerudiments[gpu,scope]") from exc
            self.pcm, pcm_hash = source_pcm(project)
        self.samples = project.end_sample - project.start_sample
        self.size, self.rate, self.start = size, project.sample_rate, project.start_sample
        self.fps = project.fps
        self.ctx = None
        self.resources = []
        self.feedback_index = -1
        self.cached_frame = None
        self.saved = OrderedDict()
        self.checkpoint_size = sum(
            p["size"][0] * p["size"][1] * (16 if p["dtype"] == "f4" else 4)
            for p in self.passes
            if p["persistent"]
        )
        self.checkpoint_count = min(12, MAX_CHECKPOINT_BYTES // max(self.checkpoint_size, 1))
        self.evidence = dict(
            shader=ref,
            explicit_trust=True,
            vertex_companion=companion,
            guard=report,
            controls=self.controls,
            input_counts=dict(counts, sampler_slots=counts["input_samplers"] + sum(
                row["target"] is not None for row in self.passes
            )),
            textures=self.samplers,
            isf_kind=meta["kind"],
            isf_version=meta["isf_version"],
            isf_version_declared=meta["isf_version_declared"],
            input_image=self.images["inputImage"].evidence if "inputImage" in self.images else None,
            image_bindings={name: image.evidence for name, image in self.images.items()},
            imported_textures=[dict(row, **self.images[row["name"]].evidence) for row in imports],
            passes=self.passes,
            working_texture_bytes=_working_texture_bytes(self.passes, size, bound_bytes),
            history="source-frame replay with bounded in-memory checkpoints" if self.persistent else "none",
            source_pcm_sha256=pcm_hash,
            clock="source slice; TIME relative to slice; FRAMEINDEX at project FPS",
            fft="Hann amplitude, linear bins, DC through below Nyquist, peak pooling",
        )
        invalid_defaults = {c["name"]: c["invalid_default"] for c in inputs if "invalid_default" in c}
        if invalid_defaults:
            self.evidence["overridden_invalid_defaults"] = invalid_defaults

        if "legacy_radial_size" in meta:
            self.evidence["legacy_radial_size"] = meta["legacy_radial_size"]

        if self.date_start is not None:
            self.evidence["date_start_utc"] = config["date_start_utc"]
        if self.events:
            self.evidence["event_frames"] = {name: sorted(frames) for name, frames in self.events.items()}
        if self.timing is not None:
            self.evidence["transition"] = dict(
                start_seconds=self.timing[0],
                duration_seconds=self.timing[1],
                images={name: source.evidence for name, source in self.images.items()},
            )

    def _progress(self, elapsed):
        begin, duration = self.timing
        if elapsed >= begin + duration:
            return 1.0
        return max(0.0, (elapsed - begin) / duration)

    def _init_gl(self):
        try:
            import moderngl
        except ImportError as exc:
            raise ValueError("ISF audio requires framerudiments[gpu,scope]") from exc
        from .effect_graph_gpu import GLMatteBackend

        self.ctx = GLMatteBackend._make_context(moderngl, None)
        self.evidence["gl_renderer"] = self.ctx.info.get("GL_RENDERER", "unknown")
        with self.ctx:
            self.program = self._keep(
                self.ctx.program(vertex_shader=self.vertex, fragment_shader=self.source)
            )
            self.vao = self._keep(self.ctx.vertex_array(self.program, []))
            colour = self._keep(self.ctx.renderbuffer(self.size, components=4, dtype="f1"))
            self.target = self._keep(self.ctx.framebuffer(color_attachments=[colour]))
            self.textures = {}
            for item in self.samplers:
                name = item["name"]
                if name not in self.program:
                    continue
                tex = self._keep(self.ctx.texture((item["texture_width"], 2), 1, dtype="f4"))
                tex.filter = (moderngl.LINEAR, moderngl.NEAREST)
                tex.repeat_x = tex.repeat_y = False
                tex.swizzle = "RRR1"
                self.textures[name] = tex
            # Set dimensions even when only the rectangle survives GLSL
            # optimisation and the corresponding sampler is not active.
            for alias, name in self.image_rects.items():
                if alias in self.program:
                    self.program[alias].value = (0.0, 0.0, *self.images[name].size)
            self.image_textures = {}
            for unit, (name, source) in enumerate(self.images.items(), len(self.samplers)):
                if name not in self.program:
                    continue
                texture = self._keep(self.ctx.texture(source.size, 4, dtype="f1"))
                texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
                texture.repeat_x = texture.repeat_y = False
                self.image_textures[name] = (unit, texture)
                self.program[name].value = unit
            self.targets, pool = {}, {}

            def surface(item):
                tex = self._keep(self.ctx.texture(item["size"], 4, dtype=item["dtype"]))
                tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
                tex.repeat_x = tex.repeat_y = False
                fbo = self._keep(self.ctx.framebuffer(color_attachments=[tex]))
                fbo.clear(0, 0, 0, 0)
                return tex, fbo

            for item in self.passes:
                name = item["target"]
                if name is None:
                    continue
                if "pool_slot" in item:
                    slot = item["pool_slot"]
                    if slot not in pool:
                        pool[slot] = surface(item)
                    self.targets[name] = [pool[slot]]
                else:
                    self.targets[name] = [surface(item), surface(item)]
            self.inactive_sampler = self._keep(self.ctx.texture((1, 1), 4, bytes(4), dtype="f1")) if pool else None
            self.read_slots = dict.fromkeys(self.targets, 0)
            final = self.passes[-1]
            self.float_output = None
            if final["target"] is None and final["dtype"] == "f4":
                self.float_output = surface(final)
                # This is a one-to-one format conversion, not rescaling.
                self.float_output[0].filter = (moderngl.NEAREST, moderngl.NEAREST)
            if final["target"] is not None or self.float_output is not None:
                display = self._keep(self.ctx.program(vertex_shader=VERTEX, fragment_shader=DISPLAY))
                self.display = self._keep(self.ctx.vertex_array(display, []))
                display["final_surface"].value = 0

    def _keep(self, thing):
        self.resources.append(thing)
        return thing

    def _step(self, elapsed, end, index, *, capture):
        pulses = {name: index in frames for name, frames in self.events.items()}
        date = _date_at(self.date_start, elapsed) if self.date_start is not None else None
        for unit, item in enumerate(self.samplers):
            name = item["name"]
            if name in self.textures:
                self.textures[name].write(
                    audio_texture(self.pcm, end, item["type"], item["texture_width"]).tobytes()
                )
                self.textures[name].use(unit)
                self.program[name].value = unit
        for name, (unit, texture) in self.image_textures.items():
            source = self.images[name]
            frame = source.frame_number(elapsed)
            if frame != self.image_indices.get(name):
                texture.write(source.bytes(frame))
                self.image_indices[name] = frame
            texture.use(unit)
        # Transient buffers have a transparent read slot until their pass runs.
        for item in self.passes:
            name = item["target"]
            if name is not None and not item["persistent"] and "pool_slot" not in item:
                self.targets[name][self.read_slots[name]][1].clear(0, 0, 0, 0)
        for pass_index, item in enumerate(self.passes):
            name, size = item["target"], item["size"]
            if name is None:
                destination = self.float_output[1] if self.float_output is not None else self.target
            else:
                write_slot = 0 if "pool_slot" in item else 1 - self.read_slots[name]
                destination = self.targets[name][write_slot][1]
            destination.use()
            self.ctx.viewport = (0, 0, *size)
            self.ctx.enable_only(0)
            destination.clear(0, 0, 0, 0)
            for unit, (key, surfaces) in enumerate(
                self.targets.items(), len(self.samplers) + len(self.images)
            ):
                if key in self.program:
                    # Never bind the attachment being written as an active
                    # sampler, even through another name for its pool slot.
                    texture = (
                        self.inactive_sampler if self.inactive_sampler is not None and key not in self.pass_reads[pass_index]
                        else surfaces[self.read_slots[key]][0]
                    )
                    texture.use(unit)
                    self.program[key].value = unit
            settings = dict(
                self.controls,
                **pulses,
                TIME=elapsed,
                TIMEDELTA=0 if index == 0 else 1 / self.fps,
                RENDERSIZE=size,
                FRAMEINDEX=index,
                PASSINDEX=pass_index,
            )
            if date is not None:
                settings["DATE"] = date
            if self.timing is not None:
                settings["progress"] = self._progress(elapsed)
            for key, value in settings.items():
                key = self.uniform_aliases.get(key, key)
                if key in self.program:
                    self.program[key].value = value
            self.vao.render(vertices=self.vertices)
            if name is not None:
                self.read_slots[name] = write_slot
        if capture:
            final = self.passes[-1]["target"]
            if final is not None or self.float_output is not None:
                self.target.use()
                self.ctx.viewport = (0, 0, *self.size)
                texture = self.targets[final][self.read_slots[final]][0] if final is not None else self.float_output[0]
                texture.use(0)
                self.display.render(vertices=3)
            return self.target.read(components=4, alignment=1)
        return None

    def _restore(self, target):
        # Restore strictly before the target, then draw it exactly once.
        below = max((i for i in self.saved if i < target), default=-1)
        for name in self.persistent:
            tex, fbo = self.targets[name][0]
            if below < 0:
                fbo.clear(0, 0, 0, 0)
            else:
                tex.write(self.saved[below][name])
            self.read_slots[name] = 0
        self.feedback_index = below
        self.cached_frame = None

    def _feedback(self, index):
        if index == self.feedback_index and self.cached_frame is not None:
            return self.cached_frame
        if index <= self.feedback_index:
            self._restore(index)
        for step in range(self.feedback_index + 1, index + 1):
            self.cached_frame = self._step(
                step / self.fps,
                min(self.samples, step * self.rate // self.fps),
                step,
                capture=(step == index),
            )
            self.feedback_index = step
            if self.checkpoint_count and step > 0 and step % (2 * self.fps) == 0 and step not in self.saved:
                self.saved[step] = {
                    name: self.targets[name][self.read_slots[name]][0].read() for name in self.persistent
                }
                if len(self.saved) > self.checkpoint_count:
                    self.saved.popitem(last=False)
        return self.cached_frame

    def draw(self, image, ctx):
        if self.ctx is None:
            try:
                self._init_gl()
            except BaseException:
                self.close()
                raise
        elapsed = max(0, ctx.source_seconds - self.start / self.rate)
        end = min(self.samples, max(0, math.floor(ctx.source_seconds * self.rate + 1e-7) - self.start))
        index = math.floor(elapsed * self.fps + 1e-7)
        if self.persistent:
            elapsed = index / self.fps
            end = min(self.samples, index * self.rate // self.fps)
        with self.ctx:
            raw = self._feedback(index) if self.persistent else self._step(elapsed, end, index, capture=True)
        image.alpha_composite(
            Image.frombytes("RGBA", self.size, raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        )
        frames = {name: source.frame_number(elapsed) for name, source in self.images.items()}
        report = dict(
            source_sample=self.start + end,
            consumed_samples=end,
            elapsed_seconds=elapsed,
            feedback_index=index if self.persistent else None,
            passes=len(self.passes),
            input_image_frame=frames.get("inputImage"),
            image_frames=frames,
        )
        if self.events:
            report["active_events"] = [name for name, frames in self.events.items() if index in frames]
        if self.timing is not None:
            report.update(progress=self._progress(elapsed), transition_image_frames=frames)
        return report

    def close(self):
        if self.ctx is not None:
            with self.ctx:
                for resource in reversed(self.resources):
                    resource.release()
            self.ctx.release()
            self.resources.clear()
            self.saved.clear()
            self.cached_frame = None
            self.feedback_index = -1
            self.image_indices.clear()
            self.ctx = None
