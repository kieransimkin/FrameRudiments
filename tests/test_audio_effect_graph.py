"""Sample-accurate audio DAG integrated with ordinary native WAV preparation."""
import pytest

from framerudiments.audio_effect_graph import AudioEffectGraph, SCHEMA
from framerudiments import audio_mix
from test_audio_mix import pcm16, mix_plan, clip, read32


def graph(nodes, output=None, **kwargs):
    return {"schema": SCHEMA, "nodes": nodes, "output": output or nodes[-1]["id"], **kwargs}


def node(uid, kind, inputs, **kwargs):
    return {"id": uid, "type": kind, "inputs": inputs, **kwargs}


def test_parallel_dry_wet_graph_and_master_bus(tmp_path, monkeypatch):
    source = pcm16(tmp_path / "source.wav", [1000, -2000, 3000, -4000])
    clip_graph = graph([
        node("wet", "gain", ["input"], gain="3/2"),
        node("blend", "crossfade", ["input", "wet"], mix="1/2"),
    ])
    master = graph([node("invert", "polarity", ["input"]), node("level", "gain", ["invert"], gain="2/5")])
    plan = mix_plan(6, [clip("a", source, 1, 0, 4, effect_graph=clip_graph)])
    plan["effect_graph"] = master
    fast = tmp_path / "fast.wav"
    receipt, _ = audio_mix.render_mix(plan, fast, base=tmp_path)
    assert read32(fast) == tuple(v << 16 for v in (0, -500, 1000, -1500, 2000, 0))
    assert receipt["plan"]["effect_graph"]["schema"] == SCHEMA
    assert receipt["plan"]["clips"][0]["effect_graph"]["nodes"][0]["gain"] == "3/2"
    monkeypatch.setattr(audio_mix, "np", None)
    portable = tmp_path / "portable.wav"
    audio_mix.render_mix(plan, portable, base=tmp_path)
    assert fast.read_bytes() == portable.read_bytes()


@pytest.mark.parametrize("clock,endpoint", [("clip", "1/2"), ("timeline", "1/2"),
                                            ("beats", 1), ("ticks", 16), ("pips", 64)])
def test_automation_exact_clocks_and_chunk_boundaries(tmp_path, monkeypatch, clock, endpoint):
    # One beat at 120 BPM is exactly four samples at this synthetic rate.
    source = pcm16(tmp_path / "constant.wav", [1000] * 5, rate=8)
    animation = {"clock": clock, "keys": [{"time": 0, "value": 0},
                                         {"time": endpoint, "value": 1}]}
    fx = graph([node("gain", "gain", ["input"], animation=animation)],
               beat_clock={"bpm": 120, "zero_sample": 0})
    plan = mix_plan(5, [clip("a", source, 0, 0, 5, effect_graph=fx)], rate=8)
    monkeypatch.setattr(audio_mix, "CHUNK", 2)
    first = tmp_path / "first.wav"
    audio_mix.render_mix(plan, first, base=tmp_path)
    assert read32(first) == tuple(v << 16 for v in (0, 250, 500, 750, 1000))
    monkeypatch.setattr(audio_mix, "CHUNK", 7)
    monkeypatch.setattr(audio_mix, "np", None)
    second = tmp_path / "second.wav"
    audio_mix.render_mix(plan, second, base=tmp_path)
    assert first.read_bytes() == second.read_bytes()


def test_stereo_balance_and_combining_branches():
    fx = AudioEffectGraph(graph([node("balance", "balance", ["input"], balance="-1/2"),
                                 node("inverse", "polarity", ["balance"]),
                                 node("mixed", "sum", ["input", "inverse"])]), 2)
    assert fx.process([100, -100, 200, -200], first=0, offset=0, rate=48000) == [0,-50,0,-100]


def test_master_reduces_mix_before_final_clipping(tmp_path):
    source = pcm16(tmp_path / "full.wav", [32767] * 4)
    plan = mix_plan(4, [clip("a", source, 0, 0, 4), clip("b", source, 0, 0, 4)])
    plan["effect_graph"] = graph([node("gain", "gain", ["input"], gain="1/2")])
    output = tmp_path / "out.wav"
    audio_mix.render_mix(plan, output, base=tmp_path)
    assert read32(output) == (32767 << 16,) * 4


@pytest.mark.parametrize("spec,match", [
    (graph([node("a", "copy", ["a"])]), "cycle"),
    (graph([node("a", "copy", ["missing"])]), "unknown input"),
    (graph([node("a", "copy", ["input"]), node("b", "copy", ["input"])]), "unreachable"),
    (graph([node("a", "balance", ["input"])]), "stereo"),
    (graph([node("a", "gain", ["input"], gain=17)]), "bounds"),
    (graph([node("a", "gain", ["input"], animation={"clock":"beats","keys":[{"time":0,"value":1}]})]), "beat clock"),
])
def test_invalid_graphs_fail_before_render(spec, match):
    with pytest.raises(ValueError, match=match):
        AudioEffectGraph(spec, 1)
