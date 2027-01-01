"""Exact integer PCM timeline mix tests; no private media fixtures."""
import hashlib
import struct
import wave

import pytest

from framerudiments.audio_mix import render_mix, sample_position, SCHEMA, _pcm32


def pcm16(path, values, *, rate=48000):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, len(values), "NONE", "not compressed"))
        wav.writeframes(struct.pack(f"<{len(values)}h", *values))
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def mix_plan(count, clips, *, rate=48000):
    return {"schema": SCHEMA, "sample_rate": rate, "channels": 1, "sample_count": count, "clips": clips}


def clip(uid, source, start, trim, count, **settings):
    return {"id": uid, "source": source, "timeline_start_sample": start,
            "source_start_sample": trim, "sample_count": count, **settings}


def read32(path):
    with wave.open(str(path), "rb") as wav:
        assert wav.getsampwidth() == 4
        return struct.unpack(f"<{wav.getnframes()}i", wav.readframes(wav.getnframes()))


def test_sample_exact_mix_with_trim_overlap_gain_mute_and_silence(tmp_path):
    a = pcm16(tmp_path / "a.wav", [1, 2, 3, 4])
    b = pcm16(tmp_path / "b.wav", [4, 8, 12, 16])
    c = pcm16(tmp_path / "muted.wav", [32767] * 6)
    spec = mix_plan(6, [clip("a", a, 0, 0, 4), clip("b", b, 1, 1, 2, gain=[1, 2]),
                        clip("mute", c, 0, 0, 6, mute=True)])
    target = tmp_path / "mix.wav"
    receipt, path = render_mix(spec, target, base=tmp_path)
    assert read32(target) == tuple(x << 16 for x in (1, 6, 9, 4, 0, 0))
    assert path.is_file() and receipt["output"]["sample_count"] == 6
    assert receipt["output_parity"] == "unverified"
    assert receipt["output"]["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    before = target.read_bytes()
    with pytest.raises(ValueError, match="new WAV"):
        render_mix(spec, target, base=tmp_path)
    assert target.read_bytes() == before


def test_explicit_fade_and_exact_signed_pcm_unpacking(tmp_path):
    a = pcm16(tmp_path / "fade.wav", [1000] * 5)
    target = tmp_path / "fade-out.wav"
    render_mix(mix_plan(5, [clip("fade", a, 0, 0, 5, fade_in_samples=2, fade_out_samples=2)]),
               target, base=tmp_path)
    assert read32(target) == tuple(x << 16 for x in (0, 500, 1000, 500, 0))
    raw24 = bytes.fromhex("000080ffffff000000ffff7f")
    assert _pcm32(raw24, 3, 4, 1).ravel().tolist() == [-2147483648, -256, 0, 2147483392]
    raw32 = struct.pack("<4i", -2147483648, -1, 0, 2147483647)
    assert _pcm32(raw32, 4, 4, 1).ravel().tolist() == [-2147483648, -1, 0, 2147483647]


def test_reject_clipping_short_source_offgrid_and_rate_mismatch(tmp_path):
    a = pcm16(tmp_path / "a.wav", [32767] * 4)
    target = tmp_path / "no-clipping.wav"
    with pytest.raises(ValueError, match="would clip"):
        render_mix(mix_plan(4, [clip("a", a, 0, 0, 4), clip("b", a, 0, 0, 4)]), target, base=tmp_path)
    assert not target.exists() and not target.with_name(target.name + ".mix.json").exists()
    with pytest.raises(ValueError, match="no implicit padding"):
        render_mix(mix_plan(5, [clip("short", a, 0, 0, 5)]), target, base=tmp_path)
    assert not target.exists()
    with pytest.raises(ValueError, match="rate/channel"):
        render_mix(mix_plan(4, [clip("rate", a, 0, 0, 4)], rate=44100), target, base=tmp_path)
    with pytest.raises(ValueError, match="exactly on the sample grid"):
        sample_position(1, 10000000, 48000)
    assert sample_position(400000, 10000000, 48000) == 1920


def test_standard_library_fallback_matches_accelerated_mix_byte_for_byte(tmp_path, monkeypatch):
    import framerudiments.audio_mix as module

    source = pcm16(tmp_path / "fallback.wav", [700, -800, 300, -400, 766, -22])
    spec = mix_plan(8, [clip("a", source, 0, 0, 6, gain=[7, 13], fade_in_samples=2, fade_out_samples=2),
                        clip("b", source, 2, 2, 4, gain=[5, 17])])
    fast = tmp_path / "fast.wav"
    module.render_mix(spec, fast, base=tmp_path)
    monkeypatch.setattr(module, "np", None)
    portable = tmp_path / "portable.wav"
    module.render_mix(spec, portable, base=tmp_path)
    assert fast.read_bytes() == portable.read_bytes()


def test_float_wav_audit_preserves_raw_sample_bits_and_rejects_partial_frame(tmp_path):
    from framerudiments.wav_float_audit import FloatWav

    data = struct.pack("<4f", -1.25, 0.0, 0.125, 1.75)
    fmt = struct.pack("<HHIIHH", 3, 1, 44100, 44100 * 4, 4, 32)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    p = tmp_path / "float.wav"
    p.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    wav = FloatWav.open(p)
    assert (wav.rate, wav.channels, wav.width, wav.frames) == (44100, 1, 4, 4)
    assert wav.read_block(1, 2) == data[4:12]
    with pytest.raises(ValueError, match="outside"):
        wav.read_block(3, 2)
    with p.open("r+b") as stream:
        stream.seek(40)
        stream.write(struct.pack("<I", len(data) - 1))
    with pytest.raises(ValueError, match="sample alignment"):
        FloatWav.open(p)
