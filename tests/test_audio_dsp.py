"""Synthetic DSP regression: no copyrighted or private audio."""
import math

import pytest

from framerudiments import audio_mix
from framerudiments.audio_effect_graph import AudioEffectGraph
from test_audio_mix import pcm16, mix_plan, clip, read32
from test_audio_effect_graph import graph, node


@pytest.mark.parametrize("kind,low_gain,high_gain",[
    ("lowpass",1,0),("highpass",0,1),("bandpass",0,0),("notch",1,1),
    ("peaking_eq",1,1),("low_shelf",2,1),("high_shelf",1,2),
])
def test_biquad_frequency_response(kind,low_gain,high_gain):
    rate=8000
    settings={"frequency_hz":1000}
    if kind in ("peaking_eq","low_shelf","high_shelf"):
        settings["gain_db"]=6
    # Separate fresh states per frequency. Measured steady-state RMS.
    for freq,expected in ((20,low_gain),(3800,high_gain)):
        fx=AudioEffectGraph(graph([node("filter",kind,["input"],**settings)]),1,rate=rate)
        source=[round(10**7*math.sin(2*math.pi*freq*i/rate)) for i in range(rate)]
        result=fx.process(source,first=0,offset=0,rate=rate)
        ratio=math.sqrt(sum(x*x for x in result[rate//2:])/sum(x*x for x in source[rate//2:]))
        if kind == "bandpass":
            # Bilinear prewarped analog bandpass response is not zero at a finite stopband frequency.
            x=math.tan(math.pi*freq/rate)/math.tan(math.pi*1000/rate)
            q=.707107
            expected=(x/q)/math.sqrt((1-x*x)**2+(x/q)**2)
            assert ratio==pytest.approx(expected,abs=1e-6)
        else:
            assert ratio==pytest.approx(expected,abs=.035)
    if kind in ("bandpass","notch","peaking_eq"):
        fx=AudioEffectGraph(graph([node("filter",kind,["input"],**settings)]),1,rate=rate)
        source=[round(10**7*math.sin(2*math.pi*1000*i/rate)) for i in range(rate)]
        result=fx.process(source,first=0,offset=0,rate=rate)
        ratio=math.sqrt(sum(x*x for x in result[rate//2:])/sum(x*x for x in source[rate//2:]))
        assert ratio==pytest.approx({"bandpass":1,"notch":0,"peaking_eq":2}[kind],abs=.015)


@pytest.mark.parametrize("duration,beat_clock",[
    ({"samples":2},None),({"seconds":"1/4"},None),
    ({"beats":"1/2"},{"bpm":120,"zero_sample":0}),
    ({"ticks":8},{"bpm":120,"zero_sample":0}),({"pips":32},{"bpm":120,"zero_sample":0}),
])
def test_delay_impulse_and_declared_tail_across_chunks(tmp_path,monkeypatch,duration,beat_clock):
    rate=8
    source=pcm16(tmp_path/"impulse.wav",[1000],rate=rate)
    spec=graph([node("echo","delay",["input"],duration=duration,feedback="1/2")],
               **({"beat_clock":beat_clock} if beat_clock else {}))
    plan=mix_plan(8,[clip("impulse",source,0,0,7,source_tail_silence=True,effect_graph=spec)],rate=rate)
    monkeypatch.setattr(audio_mix,"CHUNK",2)
    fast=tmp_path/"fast.wav"
    audio_mix.render_mix(plan,fast,base=tmp_path)
    assert read32(fast)==tuple(v<<16 for v in (0,0,1000,0,500,0,250,0))
    monkeypatch.setattr(audio_mix,"CHUNK",3)
    monkeypatch.setattr(audio_mix,"np",None)
    portable=tmp_path/"portable.wav"
    audio_mix.render_mix(plan,portable,base=tmp_path)
    assert fast.read_bytes()==portable.read_bytes()


def test_stateful_chain_chunk_parity_and_compressor_stereo_link(tmp_path,monkeypatch):
    rate=8000
    source=pcm16(tmp_path/"tone.wav",[20000 if i%8<4 else -20000 for i in range(300)],rate=rate)
    fx=graph([node("eq","peaking_eq",["input"],frequency_hz=1000,gain_db=-3),
              node("compress","compressor",["eq"],threshold_db=-18,ratio=4,
                   attack={"seconds":"1/1000"},release={"seconds":"1/100"})])
    plan=mix_plan(300,[clip("source",source,0,0,300,effect_graph=fx)],rate=rate)
    monkeypatch.setattr(audio_mix,"CHUNK",17)
    fast=tmp_path/"fast.wav"
    audio_mix.render_mix(plan,fast,base=tmp_path)
    monkeypatch.setattr(audio_mix,"CHUNK",83)
    monkeypatch.setattr(audio_mix,"np",None)
    portable=tmp_path/"portable.wav"
    audio_mix.render_mix(plan,portable,base=tmp_path)
    assert fast.read_bytes()==portable.read_bytes()
    assert max(abs(x) for x in read32(fast)[150:]) < 20000*65536
    linked=AudioEffectGraph(graph([node("c","compressor",["input"],threshold_db=-20,ratio=4,
                   attack={"samples":1},release={"samples":10})]),2,rate=rate)
    got=linked.process([10**9,10**8]*100,first=0,offset=0,rate=rate)
    assert abs(got[-2]-10*got[-1])<=5
    assert got[-2]<10**9


def test_discontinuous_dsp_and_invalid_parameters():
    fx=AudioEffectGraph(graph([node("a","delay",["input"],duration={"samples":1})]),1,rate=48000)
    fx.process([10],first=10,offset=0,rate=48000)
    with pytest.raises(ValueError,match="contiguous"):
        fx.process([10],first=12,offset=2,rate=48000)
    for spec,msg in (
        (graph([node("a","lowpass",["input"],frequency_hz=24000)]),"Nyquist"),
        (graph([node("a","delay",["input"],duration={"beats":1})]),"beat clock"),
        (graph([node("a","delay",["input"],duration={"seconds":1},feedback=1)]),"bounds"),
        (graph([node("a","peaking_eq",["input"],frequency_hz=1000,q=0)]),"bounds"),
        (graph([node("a","delay",["input"],duration={"frames":1})]),"video frame"),
    ):
        with pytest.raises(ValueError,match=msg):
            AudioEffectGraph(spec,1,rate=48000)


def test_large_delay_state_rejected_before_allocation():
    spec=graph([node("a","delay",["input"],duration={"seconds":10}),
                node("b","delay",["a"],duration={"seconds":10}),
                node("c","delay",["b"],duration={"seconds":10})])
    with pytest.raises(ValueError,match="memory budget"):
        AudioEffectGraph(spec,2,rate=192000)
