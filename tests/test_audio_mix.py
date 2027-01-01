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


def float32_wav(path, values, *, rate=44100):
    data = struct.pack(f"<{len(values)}f", *values)
    fmt = struct.pack("<HHIIHH", 3, 1, rate, rate * 4, 4, 32)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def test_explicit_float_quantization_mono_mapping_tail_and_fallback(tmp_path, monkeypatch):
    import framerudiments.audio_mix as module

    a = float32_wav(tmp_path / "mono.wav", [0.125, -0.25, 2**-32, -2**-32])
    spec = mix_plan(8, [clip("float", a, 1, 0, 6, channel_mapping="mono_duplicate",
                             float_quantization="pcm32_nearest_away", source_tail_silence=True)], rate=44100)
    spec["channels"] = 2
    fast = tmp_path / "fast.wav"
    receipt, _ = render_mix(spec, fast, base=tmp_path)
    with wave.open(str(fast), "rb") as wav:
        assert wav.getnchannels() == 2
        assert struct.unpack("<16i", wav.readframes(8)) == (
            0, 0, 2**28, 2**28, -2**29, -2**29, 1, 1, -1, -1, 0, 0, 0, 0, 0, 0)
    assert receipt["plan"]["clips"][0]["source_tail_silence"] is True
    monkeypatch.setattr(module, "np", None)
    portable = tmp_path / "portable.wav"
    render_mix(spec, portable, base=tmp_path)
    assert portable.read_bytes() == fast.read_bytes()


def test_source_conversion_policies_are_explicit(tmp_path):
    a = float32_wav(tmp_path / "mono.wav", [0.5, 0.25])
    target = tmp_path / "mix.wav"
    spec = mix_plan(3, [clip("float", a, 0, 0, 3)], rate=44100)
    with pytest.raises(ValueError, match="explicit PCM32 quantization"):
        render_mix(spec, target, base=tmp_path)
    item = spec["clips"][0]
    item["float_quantization"] = "pcm32_nearest_away"
    with pytest.raises(ValueError, match="no implicit padding"):
        render_mix(spec, target, base=tmp_path)
    item["source_tail_silence"] = True
    spec["channels"] = 2
    with pytest.raises(ValueError, match="explicit conversion"):
        render_mix(spec, target, base=tmp_path)
    item["channel_mapping"] = "mono_duplicate"
    render_mix(spec, target, base=tmp_path)
    assert target.exists()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -16.25, 17.0])
def test_float_quantization_rejects_invalid_unmuted_samples(tmp_path, value):
    a = float32_wav(tmp_path / "bad.wav", [0.5, value])
    target = tmp_path / "mix.wav"
    spec = mix_plan(2, [clip("float", a, 0, 0, 2, float_quantization="pcm32_nearest_away")], rate=44100)
    with pytest.raises(ValueError, match="nonfinite or out-of-range"):
        render_mix(spec, target, base=tmp_path)
    assert not target.exists()


def test_float_headroom_is_attenuated_before_output_clipping(tmp_path):
    a = float32_wav(tmp_path / "headroom.wav", [1.5, -1.25, 1.0])
    target = tmp_path / "mix.wav"
    spec = mix_plan(3, [clip("float", a, 0, 0, 3, float_quantization="pcm32_nearest_away")], rate=44100)
    with pytest.raises(ValueError, match="would clip"):
        render_mix(spec, target, base=tmp_path)
    assert not target.exists()
    spec["clips"][0]["gain"] = [1, 2]
    render_mix(spec, target, base=tmp_path)
    assert read32(target) == (3 * 2**29, -5 * 2**28, 2**30)


def test_serialized_clock_candidates_do_not_change_authoritative_ticks():
    from framerudiments.audio_mix import sample_grid_candidate

    assert sample_grid_candidate(400000, 10000000, 48000) == {
        "sample": 1920, "alignment": "exact", "tick_error": "0"}
    assert sample_grid_candidate(227, 10000000, 44100) == {
        "sample": 1, "alignment": "rounded_tick", "tick_error": "107/441"}
    assert sample_grid_candidate(200, 10000000, 44100)["sample"] is None
    with pytest.raises(ValueError, match="exactly on the sample grid"):
        sample_position(227, 10000000, 44100)


def test_accelerated_large_headroom_and_long_fades_do_not_overflow():
    from framerudiments.audio_mix import _scale, _scale_python, np

    if np is None:
        pytest.skip("optional accelerated path not installed")
    values = np.asarray([2**39, -(2**39), 2**39 - 1], dtype=np.int64)
    denomin = 192000 * 120
    numer = np.asarray([denomin, denomin - 1, denomin - 2], dtype=np.int64)
    assert _scale(values, numer, denomin).tolist() == [
        _scale_python(int(v), int(n), denomin) for v, n in zip(values, numer, strict=True)]

def varispeed(a,b,direction="forward"):
    return {"mode":"varispeed","source_start":str(a),"source_end":str(b),"direction":direction}


def test_native_pcm_exact_unit_reverse_portable(tmp_path,monkeypatch):
    import framerudiments.audio_mix as module
    src=pcm16(tmp_path/"reverse.wav",[100,200,-300,400,500])
    spec=mix_plan(4,[clip("reverse",src,1,1,3,retime=varispeed(1,4,"reverse"))])
    target=tmp_path/"mix.wav"
    receipt,_=module.render_mix(spec,target,base=tmp_path)
    assert read32(target)==tuple(v<<16 for v in (0,400,-300,200))
    assert receipt["retime_policy"]=="sample-center-windowed-sinc-varispeed-edge-extension-v1"
    assert receipt["plan"]["clips"][0]["retime"]==varispeed(1,4,"reverse")
    monkeypatch.setattr(module,"np",None)
    portable=tmp_path/"portable-reverse.wav"
    module.render_mix(spec,portable,base=tmp_path)
    assert portable.read_bytes()==target.read_bytes()


def test_native_pcm_varispeed_exact_count_and_antialias(tmp_path):
    pytest.importorskip("numpy")
    src=pcm16(tmp_path/"constant.wav",[1000]*32)
    out=tmp_path/"fast.wav"
    receipt,_=render_mix(mix_plan(8,[clip("faster",src,0,1,8,retime=varispeed("3/2","35/2"))]),out,base=tmp_path)
    assert read32(out)==(1000<<16,)*8
    assert receipt["output"]["sample_count"]==8
    alt=pcm16(tmp_path/"alternating.wav",[32767,-32767]*128)
    filtered=tmp_path/"lowpass.wav"
    render_mix(mix_plan(128,[clip("downsample",alt,0,0,128,retime=varispeed(0,256))]),filtered,base=tmp_path)
    assert len(read32(filtered))==128
    assert max(abs(v) for v in read32(filtered)[20:-20])<2**24


@pytest.mark.parametrize("retime,tail",[(varispeed(0,5),False),(varispeed(0,4),True),
    ({"mode":"pitch-preserving","direction":"forward","source_start":"0","source_end":"4"},False)])
def test_invalid_pcm_retime_blocks(tmp_path,retime,tail):
    src=pcm16(tmp_path/"source.wav",[1,2,3,4])
    with pytest.raises(ValueError):
        render_mix(mix_plan(4,[clip("bad",src,0,0,4,retime=retime,source_tail_silence=tail)]),
                   tmp_path/"blocked.wav",base=tmp_path)
    assert not (tmp_path/"blocked.wav").exists()
