"""Checksum-pinned, sample-clock PCM mix preparation for native projects.

No implicit resampling, normalization, clipping or padding/channel
conversion. Explicit affine PCM varispeed, mono duplication, source-tail silence and float32-to-PCM32
quantization with bounded internal headroom are supported. A deterministic
integer PCM32 WAV and editable source manifest are materialized once, in bounded chunks, and reused by the ordinary renderer.
"""
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path
import json
import math
import shutil
import struct
import wave

try:
    import numpy as np
except ImportError:  # core installation has no optional numerical dependency
    np = None

from .io import file_ref, fields, sha256, read_json
from .wav_float_audit import FloatWav
from .video_clip import media_offset_rational
from .audio_effect_graph import AudioEffectGraph
from .audio_dsp import MAX_STATE_BYTES
from .audio_graph_visual import VisualCapture, declarations, validate_ports
from .audio_decode import verify_decoded_audio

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


def sample_grid_candidate(ticks, ticks_per_second, sample_rate):
    """Classify a serialized tick boundary without silently snapping it."""
    if (type(ticks) is not int or type(ticks_per_second) is not int or type(sample_rate) is not int
            or ticks < 0 or ticks_per_second <= 0 or sample_rate <= 0):
        raise ValueError("Audio timeline requires nonnegative integer ticks")
    value = Fraction(ticks * sample_rate, ticks_per_second)
    nearest = (2 * value.numerator + value.denominator) // (2 * value.denominator)
    error = Fraction(ticks) - Fraction(nearest * ticks_per_second, sample_rate)
    alignment = ("exact" if not error else "rounded_tick" if abs(error) <= Fraction(1, 2) else "off_grid")
    return {"sample": nearest if alignment != "off_grid" else None,
            "alignment": alignment, "tick_error": str(error)}


def _header(path):
    with wave.open(str(path), "rb") as wav:
        if wav.getcomptype() != "NONE" or wav.getsampwidth() not in (2, 3, 4):
            raise ValueError("Only uncompressed signed PCM16/24/32 WAV is supported")
        return wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()


def _source_header(path):
    try:
        return (*_header(path), "integer")
    except wave.Error:
        wav = FloatWav.open(path)
        if wav.width != 4:
            raise ValueError("Only explicit float32 source quantization is supported")
        return wav.rate, wav.channels, wav.width, wav.frames, "float32"


def _open_source(stack, pinned, sample_format):
    if sample_format == "float32":
        return FloatWav.open(pinned["path"])
    return stack.enter_context(wave.open(pinned["path"], "rb"))


def _source_block(wav, start, count):
    if isinstance(wav, FloatWav):
        return wav.read_block(start, count), wav.width, wav.channels, "float32"
    wav.setpos(start)
    return wav.readframes(count), wav.getsampwidth(), wav.getnchannels(), "integer"


def _float_to_pcm32(raw, count):
    if len(raw) != count * 4:
        raise ValueError("Float source ended before declared sample extent")
    result = []
    for value in struct.unpack(f"<{count}f", raw):
        if not math.isfinite(value) or abs(value) > 16:
            raise ValueError("Float source has nonfinite or out-of-range samples; explicit preprocessing required")
        v = value * 2**31
        rounded = math.floor(abs(v) + 0.5)
        result.append(-rounded if v < 0 else rounded)
    return result


def validate_mix(document, base):
    fields(document, {"schema", "sample_rate", "channels", "sample_count", "clips", "effect_graph"}, "audio mix")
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
    state_bytes = 0
    decode_refs={}
    source_rates={}
    for clip in clips:
        fields(clip, {"id", "source", "timeline_start_sample", "source_start_sample", "sample_count",
                      "gain", "mute", "fade_in_samples", "fade_out_samples",
                      "channel_mapping", "source_tail_silence", "float_quantization", "retime", "effect_graph", "decode_receipt"}, "audio clip")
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
            sr, ch, width, frames, sample_format = _source_header(pinned["path"])
            source_rates[key]=sr
            sources[key] = (pinned, width, frames, ch, sample_format)
        pinned, width, frames, ch, sample_format = sources[key]
        sr=source_rates[key]
        decoded=None
        if "decode_receipt" in clip:
            ref=clip["decode_receipt"]
            fields(ref,{"path","sha256"},"decode receipt reference")
            identity=(str((Path(base)/ref["path"]).resolve()),ref["sha256"],pinned["sha256"])
            if identity not in decode_refs:
                decode_refs[identity]=verify_decoded_audio(ref,base,prepared=pinned)[0]
            decoded=decode_refs[identity]
        mapping = clip.get("channel_mapping", "identity")
        if not ((mapping == "identity" and ch == channels)
                or (mapping == "mono_duplicate" and ch == 1 and channels == 2)):
            raise ValueError("Audio source rate/channel layout differs; explicit conversion required")
        quantization = clip.get("float_quantization", "none")
        if (sample_format, quantization) not in (("integer", "none"), ("float32", "pcm32_nearest_away")):
            raise ValueError("Float32 requires explicit PCM32 quantization; integer sources must not select it")
        tail = clip.get("source_tail_silence", False)
        if type(tail) is not bool:
            raise ValueError("Source tail silence must be boolean")
        start = _int(clip["timeline_start_sample"], "timeline start sample")
        source = _int(clip["source_start_sample"], "source start sample")
        length = _int(clip["sample_count"], "clip sample count", minimum=1)
        retime=clip.get("retime")
        if sr!=rate and (not isinstance(retime,dict) or retime.get("source_rate")!=sr
                         or type(retime.get("source_rate")) is not int):
            raise ValueError("Audio source rate/channel layout differs; explicit conversion required")
        if retime is not None:
            expected={"mode","direction","source_start","source_end"}|({"source_rate"} if sr!=rate else set())
            if (not isinstance(retime,dict) or set(retime)!=expected
                    or retime["mode"] not in ("varispeed","sample-rate-conversion")
                    or retime["direction"] not in ("forward","reverse") or tail):
                raise ValueError("PCM retime requires explicit varispeed or rate conversion direction and no source-tail padding")
            lo,hi=(media_offset_rational(retime[k],k) for k in ("source_start","source_end"))
            if not 0<=lo<hi<=frames or source!=math.floor(lo):
                raise ValueError("Retimed PCM source interval exceeds actual samples or disagrees with source start")
            if retime["mode"]=="sample-rate-conversion":
                speed=Fraction(sr,rate)
                if sr==rate or retime["direction"]!="forward" or abs((hi-lo)/speed-length)>1:
                    raise ValueError("PCM rate conversion must preserve nominal duration within one output sample")
            else:
                speed=(hi-lo)/length
            if not Fraction(1,128)<=speed<=128 or hi-lo<1:
                raise ValueError("Retimed PCM rate/extent outside bounded range")
            if (speed!=1 or lo.denominator!=1) and np is None:
                raise ValueError("Fractional PCM varispeed or sample-rate conversion requires NumPy")
            retime={"mode":retime["mode"],"direction":retime["direction"],"source_start":str(lo),"source_end":str(hi),
                    **({"source_rate":sr} if sr!=rate else {})}
        if start + length > count or source >= frames or (retime is None and source + length > frames and not tail):
            raise ValueError("Audio trim exceeds programme or actual source samples; no implicit padding")
        gain = _gain(clip.get("gain", 1))
        mute = clip.get("mute", False)
        if type(mute) is not bool:
            raise ValueError("Audio mute must be boolean")
        fi = _int(clip.get("fade_in_samples", 0), "fade in", maximum=rate * 120)
        fo = _int(clip.get("fade_out_samples", 0), "fade out", maximum=rate * 120)
        if fi + fo > length:
            raise ValueError("Overlapping audio fades require an explicit curve")
        graph = None
        if "effect_graph" in clip:
            compiled = AudioEffectGraph(clip["effect_graph"], channels, rate=rate)
            graph = compiled.config
            state_bytes += compiled.state_bytes
            if state_bytes > MAX_STATE_BYTES:
                raise ValueError("Audio DSP state exceeds mix memory budget")
        result.append({"id": uid, "source": {"path": pinned["path"], "sha256": pinned["sha256"]},
                       "timeline_start_sample": start, "source_start_sample": source, "sample_count": length,
                       "gain": [gain.numerator, gain.denominator], "mute": mute,
                       "fade_in_samples": fi, "fade_out_samples": fo, "channel_mapping": mapping,
                       "source_tail_silence": tail, "float_quantization": quantization,
                       **({"retime":retime} if retime is not None else {}),
                       **({"effect_graph":graph} if graph is not None else {}),
                       **({"decode_receipt":decoded} if decoded is not None else {})})
    master = None
    if "effect_graph" in document:
        compiled = AudioEffectGraph(document["effect_graph"], channels, master=True, rate=rate)
        master = compiled.config
        if any(uid[5:] not in ids for uid in compiled.external_inputs):
            raise ValueError("Master audio graph references unknown clip input branch")
        if state_bytes + compiled.state_bytes > MAX_STATE_BYTES:
            raise ValueError("Audio DSP state exceeds mix memory budget")
    plan={"schema": SCHEMA, "sample_rate": rate, "channels": channels, "sample_count": count,
          "clips": result, **({"effect_graph":master} if master is not None else {})}
    declarations(plan)
    return plan,sources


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
    # Divide before multiplying: float headroom, gain and long fades can
    # otherwise overflow int64 in the intermediate product even when the
    # resulting sample is representable.
    whole, remainder = np.divmod(np.abs(values), denominator)
    return np.sign(values) * (whole * numerator + (remainder * numerator + denominator // 2) // denominator)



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


def _available_stop(clip, wav, b):
    if clip.get("retime") is not None:
        return b
    frames = wav.frames if isinstance(wav, FloatWav) else wav.getnframes()
    return min(b, clip["timeline_start_sample"] + frames - clip["source_start_sample"])


def _samples_python(wav, start, count, mapping):
    raw, width, channels, fmt = _source_block(wav, start, count)
    values = (_float_to_pcm32(raw, count * channels) if fmt == "float32"
              else _pcm32_python(raw, width, count, channels))
    if mapping == "mono_duplicate":
        values = [v for value in values for v in (value, value)]
    return values


def _retime_parameters(clip,output_rate):
    r=clip["retime"]
    lo,hi=Fraction(r["source_start"]),Fraction(r["source_end"])
    speed=Fraction(r["source_rate"],output_rate) if r["mode"]=="sample-rate-conversion" else (hi-lo)/clip["sample_count"]
    return lo,hi,speed,r["direction"]=="reverse"


def _unit_retime_window(clip,offset,count,output_rate):
    lo,hi,rate,reverse=_retime_parameters(clip,output_rate)
    if rate!=1 or lo.denominator!=1:
        return None
    return (int(hi)-offset-count if reverse else int(lo)+offset,reverse)


def _retimed_samples_numpy(wav,clip,offset,count,output_rate):
    """Band-limited source-center mapping with bounded per-block working set.

    Only the exact selected trim is read, using edge extension of the
    intersecting source sample cells at the trim boundary. No implicit
    silence or pitch-preserving stretch. Integer unit-rate is lossless.
    """
    channels=wav.channels if isinstance(wav,FloatWav) else wav.getnchannels()
    def read(start,n):
        raw,width,ch,fmt=_source_block(wav,start,n)
        return (np.asarray(_float_to_pcm32(raw,n*ch),dtype=np.int64).reshape(n,ch)
                if fmt=="float32" else _pcm32(raw,width,n,ch))
    unit=_unit_retime_window(clip,offset,count,output_rate)
    if unit is not None:
        start,reverse=unit
        values=read(start,count)
        return values[::-1] if reverse else values
    lo,hi,rate,reverse=_retime_parameters(clip,output_rate)
    ratio=float(rate)
    cutoff=min(1.0,1.0/ratio)
    radius=math.ceil(16/cutoff)
    low,high=math.floor(lo),math.ceil(hi)-1
    out=np.empty((count,channels),dtype=np.int64)
    taps=np.arange(-radius+1,radius+1,dtype=np.int64)
    # 64 outputs x at most 4096 taps bounds memory even at 128x.
    for first in range(0,count,64):
        stop=min(first+64,count)
        ordinal=np.arange(offset+first,offset+stop,dtype=np.float64)+.5
        position=(float(hi)-ordinal*ratio if reverse else float(lo)+ordinal*ratio)-.5
        index=np.floor(position).astype(np.int64)[:,None]+taps[None,:]
        delta=position[:,None]-index
        window=np.where(np.abs(delta)<radius,.5+.5*np.cos(np.pi*delta/radius),0.0)
        weights=cutoff*np.sinc(cutoff*delta)*window
        weights/=weights.sum(axis=1,keepdims=True)
        bounded=np.clip(index,low,high)
        start,end=int(bounded.min()),int(bounded.max())+1
        data=read(start,end-start)
        values=np.einsum("ij,ijc->ic",weights,data[bounded-start],optimize=False)
        out[first:stop]=np.sign(values)*np.floor(np.abs(values)+.5)
    return out


def _mix_block_python(plan, opened, first, stop, graphs=None, master=None, visual=None):
    channels = plan["channels"]
    result = [0] * ((stop - first) * channels)
    branches={uid:[0]*len(result) for uid in master.external_inputs} if master is not None else {}
    for clip in plan["clips"]:
        begin, length = clip["timeline_start_sample"], clip["sample_count"]
        a, b = max(begin, first), min(begin + length, stop)
        if clip["mute"] or a >= b:
            continue
        wav = opened[clip["source"]["path"]]
        offset = a - begin
        declared_stop = b
        b = max(a, _available_stop(clip, wav, b))
        fx = graphs.get(clip["id"]) if graphs else None
        if a >= b and fx is None:
            continue
        if a >= b:
            values = []
        elif clip.get("retime") is not None:
            unit=_unit_retime_window(clip,offset,b-a,plan["sample_rate"])
            if unit is None:
                raise ValueError("Fractional PCM varispeed requires NumPy")
            start,reverse=unit
            values=_samples_python(wav,start,b-a,clip["channel_mapping"])
            if reverse:
                values=[v for i in range(b-a-1,-1,-1) for v in values[i*channels:(i+1)*channels]]
        else:
            values = _samples_python(wav, clip["source_start_sample"] + offset, b - a, clip["channel_mapping"])
        numerator, denominator = clip["gain"]
        fi, fo = clip["fade_in_samples"], clip["fade_out_samples"]
        dest = (a - first) * channels
        scaled = []
        for i, sample in enumerate(values):
            position = offset + i // channels
            v = _scale_python(sample, numerator, denominator)
            if fi:
                v = _scale_python(v, min(position, fi), fi)
            if fo:
                v = _scale_python(v, min(length - 1 - position, fo), fo)
            scaled.append(v)
        if fx is not None:
            scaled.extend([0]*((declared_stop-b)*channels))
            scaled = fx.process(scaled, first=a, offset=offset, rate=plan["sample_rate"],visual_sink=visual.sink("clip",clip["id"]) if visual else None)
        for i, v in enumerate(scaled):
            result[dest + i] += v
        uid="clip:"+clip["id"]
        if uid in branches:
            branches[uid][dest:dest+len(scaled)]=scaled
    if master is not None:
        result = master.process(result, first=first, offset=first, rate=plan["sample_rate"],visual_sink=visual.sink("master") if visual else None,source_values=branches)
    if min(result) < -(2**31) or max(result) > 2**31 - 1:
        raise ValueError("Audio mix would clip; explicit gain required, no normalization applied")
    return struct.pack(f"<{len(result)}i", *result)

def _mix_block(plan, opened, first, stop, graphs=None, master=None, visual=None):
    if np is None:
        return _mix_block_python(plan, opened, first, stop, graphs, master, visual)
    result = np.zeros((stop - first, plan["channels"]), dtype=np.int64)
    branches={uid:np.zeros_like(result) for uid in master.external_inputs} if master is not None else {}
    for clip in plan["clips"]:
        begin = clip["timeline_start_sample"]
        length = clip["sample_count"]
        a, b = max(begin, first), min(begin + length, stop)
        if clip["mute"] or a >= b:
            continue
        wav = opened[clip["source"]["path"]]
        offset = a - begin
        declared_stop = b
        b = max(a, _available_stop(clip, wav, b))
        fx = graphs.get(clip["id"]) if graphs else None
        if a >= b and fx is None:
            continue
        if a >= b:
            channels = 1 if clip["channel_mapping"] == "mono_duplicate" else plan["channels"]
            values = np.empty((0,channels),dtype=np.int64)
        elif clip.get("retime") is not None:
            values=_retimed_samples_numpy(wav,clip,offset,b-a,plan["sample_rate"])
        else:
            raw, width, channels, fmt = _source_block(wav, clip["source_start_sample"] + offset, b - a)
            if fmt == "float32":
                values = np.asarray(_float_to_pcm32(raw, (b - a) * channels), dtype=np.int64).reshape(-1, channels)
            else:
                values = _pcm32(raw, width, b - a, channels)
        if clip["channel_mapping"] == "mono_duplicate":
            values = np.repeat(values, 2, axis=1)
        numerator, denominator = clip["gain"]
        values = _scale(values, numerator, denominator)
        positions = np.arange(offset, offset + b - a, dtype=np.int64).reshape(-1, 1)
        fi, fo = clip["fade_in_samples"], clip["fade_out_samples"]
        if fi:
            values = _scale(values, np.minimum(positions, fi), fi)
        if fo:
            values = _scale(values, np.minimum(length - 1 - positions, fo), fo)
        if fx is not None:
            if declared_stop > b:
                values = np.concatenate((values,np.zeros((declared_stop-b,plan["channels"]),dtype=np.int64)))
                b = declared_stop
            values = fx.process(values, first=a, offset=offset, rate=plan["sample_rate"], numpy=np,visual_sink=visual.sink("clip",clip["id"]) if visual else None)
        result[a - first:b - first] += values
        uid="clip:"+clip["id"]
        if uid in branches:
            branches[uid][a-first:b-first]=values
    if master is not None:
        result = master.process(result, first=first, offset=first, rate=plan["sample_rate"], numpy=np,visual_sink=visual.sink("master") if visual else None,source_values=branches)
    if np.any(result > (2**31 - 1)) or np.any(result < -(2**31)):
        raise ValueError("Audio mix would clip; explicit gain required, no normalization applied")
    return result.astype("<i4", copy=False).tobytes()


def render_mix(document, output, *, base):
    plan, sources = validate_mix(document, base)
    graphs = {clip["id"]: AudioEffectGraph(clip["effect_graph"], plan["channels"], rate=plan["sample_rate"])
              for clip in plan["clips"] if "effect_graph" in clip}
    master = AudioEffectGraph(plan["effect_graph"], plan["channels"], master=True, rate=plan["sample_rate"]) if "effect_graph" in plan else None
    visual=VisualCapture(plan) if declarations(plan) else None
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
            opened = {pinned["path"]: _open_source(stack, pinned, fmt)
                      for pinned, _, _, _, fmt in sources.values()}
            stream = stack.enter_context(output.open("xb"))
            created.append(output)
            wav = stack.enter_context(wave.open(stream, "wb"))
            wav.setparams((plan["channels"], 4, plan["sample_rate"], plan["sample_count"], "NONE", "not compressed"))
            for first in range(0, plan["sample_count"], CHUNK):
                wav.writeframesraw(_mix_block(plan, opened, first, min(first + CHUNK, plan["sample_count"]), graphs, master, visual))
        for pinned, _, _, _, _ in sources.values():
            if sha256(pinned["path"]) != pinned["sha256"]:
                raise ValueError("Audio source changed while materializing the mix")
        verified=set()
        for clip in plan["clips"]:
            if "decode_receipt" in clip and clip["decode_receipt"]["sha256"] not in verified:
                verify_decoded_audio(clip["decode_receipt"],base,prepared=clip["source"])
                verified.add(clip["decode_receipt"]["sha256"])
        if _header(output) != (plan["sample_rate"], plan["channels"], 4, plan["sample_count"]):
            raise ValueError("Prepared audio mix failed exact PCM header readback")
        receipt = {"schema": RECEIPT_SCHEMA, "plan": plan,
                   "output": {"sha256": sha256(output), "sample_rate": plan["sample_rate"],
                              "channels": plan["channels"], "sample_count": plan["sample_count"], "sample_width": 4},
                   "policy": "pcm32-exact-grid-nearest-away-from-zero-no-clipping-explicit-source-policies", "output_parity": "unverified",
                   **({"retime_policy":"sample-center-windowed-sinc-varispeed-edge-extension-v1"}
                       if any(c.get("retime",{}).get("mode")=="varispeed" for c in plan["clips"]) else {}),
                   **({"sample_rate_conversion_policy":"native-source-rate-windowed-sinc-edge-extension-v1"}
                       if any(c.get("retime",{}).get("source_rate") for c in plan["clips"]) else {})}
        if visual is not None:
            receipt["visual_outputs"]=visual.document()
            validate_ports(receipt,plan)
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
    project.audio_graph_visual_outputs=validate_ports(receipt,plan)
    expected = (plan["sample_rate"], plan["channels"], 4, plan["sample_count"])
    if _header(audio_ref["path"]) != expected:
        raise ValueError("Prepared mix PCM header differs from receipt")
    if not sources:
        raise ValueError("Audio mix receipt has no pinned source clips")
    # Preserve verified source identities in the canonical plan without setting
    # them up as live renderer paths (which would stage redundant large WAVs).
    project.provenance_inputs.extend(pinned for pinned, _, _, _, _ in sources.values())
    verified=set()
    for clip in plan["clips"]:
        if "decode_receipt" in clip and clip["decode_receipt"]["sha256"] not in verified:
            ref,origin,_,_=verify_decoded_audio(clip["decode_receipt"],Path(manifest["path"]).parent,prepared=clip["source"])
            project.provenance_inputs.extend((ref,origin))
            verified.add(clip["decode_receipt"]["sha256"])
    return manifest
