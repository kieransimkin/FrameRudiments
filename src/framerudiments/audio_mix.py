"""Checksum-pinned, sample-clock PCM mix preparation for native projects.

No resampling, normalization, lossy clipping, implicit padding or channel
conversion. A deterministic integer PCM32 WAV and editable source manifest
are materialized once, in bounded chunks, and reused by the ordinary renderer.
"""
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path
import json
import shutil
import struct
import wave

try:
    import numpy as np
except ImportError:  # core installation has no optional numerical dependency
    np = None

from .io import file_ref, fields, sha256, read_json

SCHEMA = "framerudiments.audio-mix.v1"
RECEIPT_SCHEMA = "framerudiments.audio-mix-receipt.v1"
MAX_OUTPUT_BYTES = 1024 * 1024 * 1024
CHUNK = 8192


def _int(value, label, *, minimum=0, maximum=2**31 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Invalid {label}")
    return value


def _gain(raw):
    if type(raw) is int or isinstance(raw, str) and len(raw) <= 64:
        v = Fraction(raw)
    elif isinstance(raw, (tuple, list)) and len(raw) == 2 and all(type(x) is int for x in raw):
        v = Fraction(*raw)
    else:
        raise ValueError("Audio gain must be an exact rational, not a float")
    if not 0 <= v <= 16 or v.denominator > 1_000_000:
        raise ValueError("Audio gain is outside bounded rational range")
    return v


def sample_position(ticks, ticks_per_second, sample_rate):
    """Strict exact sample boundary; no silent quantization or resampling."""
    if (type(ticks) is not int or type(ticks_per_second) is not int or type(sample_rate) is not int
            or ticks < 0 or ticks_per_second <= 0 or sample_rate <= 0):
        raise ValueError("Audio timeline requires nonnegative integer ticks")
    value = Fraction(ticks * sample_rate, ticks_per_second)
    if value.denominator != 1:
        raise ValueError("Audio clip boundary is not exactly on the sample grid")
    return int(value)


def _header(path):
    with wave.open(str(path), "rb") as wav:
        if wav.getcomptype() != "NONE" or wav.getsampwidth() not in (2, 3, 4):
            raise ValueError("Only uncompressed signed PCM16/24/32 WAV is supported")
        return wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()


def validate_mix(document, base):
    fields(document, {"schema", "sample_rate", "channels", "sample_count", "clips"}, "audio mix")
    if document.get("schema") != SCHEMA:
        raise ValueError("Expected native audio mix v1")
    rate = _int(document["sample_rate"], "mix sample rate", minimum=1, maximum=192000)
    channels = _int(document["channels"], "mix channels", minimum=1, maximum=2)
    count = _int(document["sample_count"], "programme sample count", minimum=1)
    if count * channels * 4 + 44 > MAX_OUTPUT_BYTES:
        raise ValueError("Audio mix exceeds bounded prepared WAV size")
    clips = document["clips"]
    if not isinstance(clips, list) or not 1 <= len(clips) <= 4096:
        raise ValueError("Audio mix requires a bounded array of clips")
    sources, ids, result = {}, set(), []
    for clip in clips:
        fields(clip, {"id", "source", "timeline_start_sample", "source_start_sample", "sample_count",
                      "gain", "mute", "fade_in_samples", "fade_out_samples"}, "audio clip")
        uid = clip.get("id")
        if not isinstance(uid, str) or not uid or uid in ids:
            raise ValueError("Missing or duplicate audio clip identifier")
        ids.add(uid)
        ref = clip["source"]
        fields(ref, {"path", "sha256"}, "audio source reference")
        key = (str((Path(base) / ref["path"]).resolve()), ref["sha256"])
        if key not in sources:
            if len(sources) >= 128:
                raise ValueError("Too many distinct PCM sources in one mix")
            pinned = file_ref(ref, base)
            sr, ch, width, frames = _header(pinned["path"])
            if (sr, ch) != (rate, channels):
                raise ValueError("Audio source rate/channel layout differs; explicit conversion required")
            sources[key] = (pinned, width, frames)
        pinned, width, frames = sources[key]
        start = _int(clip["timeline_start_sample"], "timeline start sample")
        source = _int(clip["source_start_sample"], "source start sample")
        length = _int(clip["sample_count"], "clip sample count", minimum=1)
        if start + length > count or source + length > frames:
            raise ValueError("Audio trim exceeds programme or actual source samples; no implicit padding")
        gain = _gain(clip.get("gain", 1))
        mute = clip.get("mute", False)
        if type(mute) is not bool:
            raise ValueError("Audio mute must be boolean")
        fi = _int(clip.get("fade_in_samples", 0), "fade in", maximum=rate * 120)
        fo = _int(clip.get("fade_out_samples", 0), "fade out", maximum=rate * 120)
        if fi + fo > length:
            raise ValueError("Overlapping audio fades require an explicit curve")
        result.append({"id": uid, "source": {"path": pinned["path"], "sha256": pinned["sha256"]},
                       "timeline_start_sample": start, "source_start_sample": source, "sample_count": length,
                       "gain": [gain.numerator, gain.denominator], "mute": mute,
                       "fade_in_samples": fi, "fade_out_samples": fo})
    return {"schema": SCHEMA, "sample_rate": rate, "channels": channels, "sample_count": count,
            "clips": result}, sources


def _pcm32(raw, width, count, channels):
    if len(raw) != width * count * channels:
        raise ValueError("PCM source ended before declared sample extent")
    if width == 2:
        values = np.frombuffer(raw, dtype="<i2").astype(np.int64) << 16
    elif width == 4:
        values = np.frombuffer(raw, dtype="<i4").astype(np.int64)
    else:
        octets = np.frombuffer(raw, dtype=np.uint8).astype(np.int64).reshape(-1, 3)
        packed = octets[:, 0] | (octets[:, 1] << 8) | (octets[:, 2] << 16)
        values = np.where(packed & (1 << 23), packed - (1 << 24), packed) << 8
    return values.reshape(count, channels)


def _scale(values, numerator, denominator):
    # Integer gain/fade math with symmetric nearest rounding, ties away from 0.
    product = values * numerator
    return np.sign(product) * ((np.abs(product) + denominator // 2) // denominator)



def _pcm32_python(raw, width, count, channels):
    n = count * channels
    if len(raw) != width * n:
        raise ValueError("PCM source ended before declared sample extent")
    if width == 2:
        return [value << 16 for value in struct.unpack(f"<{n}h", raw)]
    if width == 4:
        return list(struct.unpack(f"<{n}i", raw))
    return [int.from_bytes(raw[i:i + 3], "little", signed=True) << 8 for i in range(0, len(raw), 3)]


def _scale_python(value, numerator, denominator):
    product = value * numerator
    rounded = (abs(product) + denominator // 2) // denominator
    return -rounded if product < 0 else rounded


def _mix_block_python(plan, opened, first, stop):
    channels = plan["channels"]
    result = [0] * ((stop - first) * channels)
    for clip in plan["clips"]:
        begin, length = clip["timeline_start_sample"], clip["sample_count"]
        a, b = max(begin, first), min(begin + length, stop)
        if clip["mute"] or a >= b:
            continue
        wav = opened[clip["source"]["path"]]
        offset = a - begin
        wav.setpos(clip["source_start_sample"] + offset)
        values = _pcm32_python(wav.readframes(b - a), wav.getsampwidth(), b - a, channels)
        numerator, denominator = clip["gain"]
        fi, fo = clip["fade_in_samples"], clip["fade_out_samples"]
        dest = (a - first) * channels
        for i, sample in enumerate(values):
            position = offset + i // channels
            v = _scale_python(sample, numerator, denominator)
            if fi:
                v = _scale_python(v, min(position, fi), fi)
            if fo:
                v = _scale_python(v, min(length - 1 - position, fo), fo)
            result[dest + i] += v
    if min(result) < -(2**31) or max(result) > 2**31 - 1:
        raise ValueError("Audio mix would clip; explicit gain required, no normalization applied")
    return struct.pack(f"<{len(result)}i", *result)

def _mix_block(plan, opened, first, stop):
    if np is None:
        return _mix_block_python(plan, opened, first, stop)
    result = np.zeros((stop - first, plan["channels"]), dtype=np.int64)
    for clip in plan["clips"]:
        begin = clip["timeline_start_sample"]
        length = clip["sample_count"]
        a, b = max(begin, first), min(begin + length, stop)
        if clip["mute"] or a >= b:
            continue
        wav = opened[clip["source"]["path"]]
        offset = a - begin
        wav.setpos(clip["source_start_sample"] + offset)
        raw = wav.readframes(b - a)
        values = _pcm32(raw, wav.getsampwidth(), b - a, plan["channels"])
        numerator, denominator = clip["gain"]
        values = _scale(values, numerator, denominator)
        positions = np.arange(offset, offset + b - a, dtype=np.int64).reshape(-1, 1)
        fi, fo = clip["fade_in_samples"], clip["fade_out_samples"]
        if fi:
            values = _scale(values, np.minimum(positions, fi), fi)
        if fo:
            values = _scale(values, np.minimum(length - 1 - positions, fo), fo)
        result[a - first:b - first] += values
    if np.any(result > (2**31 - 1)) or np.any(result < -(2**31)):
        raise ValueError("Audio mix would clip; explicit gain required, no normalization applied")
    return result.astype("<i4", copy=False).tobytes()


def render_mix(document, output, *, base):
    plan, sources = validate_mix(document, base)
    requested = Path(output).absolute()
    if requested.is_symlink():
        raise ValueError("Audio output must not be a symlink")
    output = requested.resolve()
    receipt_path = output.with_name(output.name + ".mix.json")
    if receipt_path.is_symlink():
        raise ValueError("Audio mix receipt must not be a symlink")
    if output.exists() or receipt_path.exists() or output.suffix.lower() != ".wav":
        raise ValueError("Audio mix needs new WAV and receipt filenames")
    needed = plan["sample_count"] * plan["channels"] * 4 + 44
    if shutil.disk_usage(output.parent).free < needed + 64 * 1024 * 1024:
        raise ValueError("Insufficient space for the bounded mix artifact")
    created = []
    try:
        with ExitStack() as stack:
            opened = {pinned["path"]: stack.enter_context(wave.open(pinned["path"], "rb"))
                      for pinned, _, _ in sources.values()}
            stream = stack.enter_context(output.open("xb"))
            created.append(output)
            wav = stack.enter_context(wave.open(stream, "wb"))
            wav.setparams((plan["channels"], 4, plan["sample_rate"], plan["sample_count"], "NONE", "not compressed"))
            for first in range(0, plan["sample_count"], CHUNK):
                wav.writeframesraw(_mix_block(plan, opened, first, min(first + CHUNK, plan["sample_count"])))
        for pinned, _, _ in sources.values():
            if sha256(pinned["path"]) != pinned["sha256"]:
                raise ValueError("Audio source changed while materializing the mix")
        if _header(output) != (plan["sample_rate"], plan["channels"], 4, plan["sample_count"]):
            raise ValueError("Prepared audio mix failed exact PCM header readback")
        receipt = {"schema": RECEIPT_SCHEMA, "plan": plan,
                   "output": {"sha256": sha256(output), "sample_rate": plan["sample_rate"],
                              "channels": plan["channels"], "sample_count": plan["sample_count"], "sample_width": 4},
                   "policy": "pcm32-exact-grid-nearest-away-from-zero-no-clipping", "output_parity": "unverified"}
        with receipt_path.open("x", encoding="utf-8") as handle:
            created.append(receipt_path)
            json.dump(receipt, handle, indent=2, allow_nan=False)
            handle.write("\n")
        return receipt, receipt_path
    except BaseException:
        # Remove only the output files this invocation itself created.
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


def verify_mix_reference(project, reference, audio_ref):
    manifest = project.ref(reference)
    receipt = read_json(manifest["path"])
    if receipt.get("schema") != RECEIPT_SCHEMA or receipt.get("output", {}).get("sha256") != audio_ref["sha256"]:
        raise ValueError("Audio mix receipt does not bind the prepared project audio source")
    plan = receipt.get("plan", {})
    if plan.get("schema") != SCHEMA or plan.get("sample_rate") != project.audio["sample_rate"]:
        raise ValueError("Audio mix receipt differs from project sample rate")
    if plan.get("sample_count") != project.audio.get("end_sample") or project.audio.get("start_sample", 0) != 0:
        raise ValueError("Audio mix receipt differs from the native programme sample extent")
    plan, sources = validate_mix(plan, Path(manifest["path"]).parent)
    expected = (plan["sample_rate"], plan["channels"], 4, plan["sample_count"])
    if _header(audio_ref["path"]) != expected:
        raise ValueError("Prepared mix PCM header differs from receipt")
    if not sources:
        raise ValueError("Audio mix receipt has no pinned source clips")
    # Preserve verified source identities in the canonical plan without setting
    # them up as live renderer paths (which would stage redundant large WAVs).
    project.provenance_inputs.extend(pinned for pinned, _, _ in sources.values())
    return manifest
