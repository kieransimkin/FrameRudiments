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


@pytest.mark.parametrize("kind,params",[
    ("modulated_delay",{"duration":{"samples":8},"depth":{"samples":3},"period":{"samples":32},"feedback":"1/3","stereo_phase":True}),
    ("modulation",{"mode":"ring","period":{"samples":8},"depth":"3/4"}),
    ("modulation",{"mode":"tremolo","period":{"samples":32},"depth":"3/4"}),
    ("modulation",{"mode":"pan","period":{"samples":32},"depth":"3/4"}),
    ("expander",{"threshold_db":-24,"ratio":3}),
    ("limiter",{"threshold_db":-6,"ratio":20}),
    ("delay",{"duration":{"samples":2},"channel":"right"}),
    ("channel_map",{"mode":"swap"}),
])
def test_new_native_audio_operators_are_chunk_and_array_exact(kind,params):
    import numpy as np
    spec=graph([node("fx",kind,["input"],**params)])
    rate=8000
    samples=[(i%11-5)*3*10**8 for i in range(256)]
    full=AudioEffectGraph(spec,2,rate=rate).process(samples,first=0,offset=0,rate=rate)
    partial=AudioEffectGraph(spec,2,rate=rate)
    got=[]
    for first,stop in [(0,19),(19,73),(73,128)]:
        part=np.array(samples[first*2:stop*2],dtype=np.int64).reshape(-1,2)
        got.extend(partial.process(part,first=first,offset=first,rate=rate,numpy=np).ravel().tolist())
    assert full==got
    assert full!=samples


def test_stereo_haas_and_limiter_have_real_channel_semantics():
    rate=8000
    a=AudioEffectGraph(graph([node("fx","delay",["input"],duration={"samples":2},channel="right")]),2,rate=rate)
    assert a.process([6,10,0,0,0,0],first=0,offset=0,rate=rate)==[6,0,0,0,0,10]
    ceiling=10**(-6/20)*2**31
    limiter=AudioEffectGraph(graph([node("fx","limiter",["input"],threshold_db=-6)]),2,rate=rate)
    got=limiter.process([2**31-1,2**30]*8,first=0,offset=0,rate=rate)
    assert max(got)<=math.ceil(ceiling)
    assert abs(got[0]-2*got[1])<=2


def test_modulation_uses_musical_units_and_bounded_minimum_delay():
    spec=graph([node("fx","modulation",["input"],mode="tremolo",period={"beats":1})],
               beat_clock={"bpm":120,"zero_sample":0})
    a=AudioEffectGraph(spec,1,rate=8)
    assert a.process([100]*5,first=0,offset=0,rate=8)==[50,100,50,0,50]
    with pytest.raises(ValueError,match="minimum"):
        AudioEffectGraph(graph([node("fx","modulated_delay",["input"],duration={"samples":1},
                                     depth={"samples":1},period={"samples":3})]),1,rate=8000)


@pytest.mark.parametrize("semitones",[-12,-5,4,12])
def test_granular_pitch_shift_preserves_length_and_measured_frequency(semitones):
    import numpy as np
    rate=8000
    settings=graph([node("pitch","pitch_shift",["input"],semitones=semitones)])
    signal=np.round(np.sin(np.arange(rate*2)*2*np.pi*440/rate)*10**8).astype(np.int64)
    fx=AudioEffectGraph(settings,1,rate=rate)
    out=np.array(fx.process(signal.tolist(),first=0,offset=0,rate=rate))
    assert len(out)==len(signal)
    segment=out[rate:]
    got=np.fft.rfftfreq(len(segment),1/rate)[np.argmax(abs(np.fft.rfft(segment*np.hanning(len(segment)))))]
    assert got==pytest.approx(440*2**(semitones/12),abs=2)
    split=AudioEffectGraph(settings,1,rate=rate)
    result=[]
    for start in range(0,len(signal),397):
        block=signal[start:start+397].reshape(-1,1)
        result.extend(split.process(block,first=start,offset=start,rate=rate,numpy=np).ravel())
    assert np.array_equal(out,result)


def test_zero_pitch_is_exact_and_transient_declick_is_causal():
    rate=8000
    raw=[10000]*32+[10**8]+[10000]*32
    fx=AudioEffectGraph(graph([node("pitch","pitch_shift",["input"],semitones=0)]),1,rate=rate)
    assert fx.process(raw,first=0,offset=0,rate=rate)==raw
    settings=graph([node("clean","declick",["input"],detection_multiplier=8,window_samples=10)])
    fx=AudioEffectGraph(settings,1,rate=rate)
    got=fx.process(raw,first=0,offset=0,rate=rate)
    assert got==[10000]*len(raw)
    # A sustained transition cannot trap the causal predictor in an endless
    # replacement loop; the first isolated candidate is followed by real data.
    step=[0]*32+[10**8]*32
    fx=AudioEffectGraph(settings,1,rate=rate)
    got=fx.process(step,first=0,offset=0,rate=rate)
    assert got[-1]==10**8
    split=AudioEffectGraph(settings,1,rate=rate)
    assert split.process(raw[:32],first=0,offset=0,rate=rate)+split.process(raw[32:],first=32,offset=32,rate=rate)==[10000]*len(raw)


def test_sidechain_can_branch_from_any_upstream_audio_node():
    rate=8000
    spec=graph([node("detector","gain",["input"],gain=2),
                node("duck","sidechain_duck",["input","detector"],threshold_db=-40,depth="1/2",
                     attack={"samples":1},release={"samples":4})])
    x=[10**8]*20+[0]*20
    fx=AudioEffectGraph(spec,1,rate=rate)
    got=fx.process(x,first=0,offset=0,rate=rate)
    assert got[15]<6*10**7
    assert got[20:]==[0]*20


def test_master_sidechain_named_clip_branches_and_real_pcm_mix(tmp_path,monkeypatch):
    rate=8000
    a=pcm16(tmp_path/"programme.wav",[10000]*40,rate=rate)
    b=pcm16(tmp_path/"detector.wav",[8000]*10,rate=rate)
    spec=graph([node("duck","sidechain_duck",["clip:programme","clip:detector"],
                     threshold_db=-40,depth="1/2",attack={"samples":1},release={"samples":2}),
                node("out","sum",["duck","clip:detector"])],inputs=["clip:programme","clip:detector"])
    plan=mix_plan(40,[clip("programme",a,0,0,40),clip("detector",b,10,0,10)],rate=rate)
    plan["effect_graph"]=spec
    monkeypatch.setattr(audio_mix,"CHUNK",7)
    path=tmp_path/"duck.wav"
    audio_mix.render_mix(plan,path,base=tmp_path)
    data=read32(path)
    assert data[:10]==(10000<<16,)*10
    assert 8000<<16 < data[19] < 14000<<16
    assert data[-1]==10000<<16 or abs(data[-1]-(10000<<16))<50000
    monkeypatch.setattr(audio_mix,"CHUNK",13)
    monkeypatch.setattr(audio_mix,"np",None)
    out=tmp_path/"duck-portable.wav"
    audio_mix.render_mix(plan,out,base=tmp_path)
    assert path.read_bytes()==out.read_bytes()
    # Missing graph port, unknown clip and unreachable declared input fail.
    with pytest.raises(ValueError,match="master"):
        AudioEffectGraph(spec,1,rate=rate)
    fx=AudioEffectGraph(spec,1,rate=rate,master=True)
    with pytest.raises(ValueError,match="declared clip"):
        fx.process([1],first=0,offset=0,rate=rate)
    bad=graph([node("duck","sidechain_duck",["clip:programme","clip:missing"])],
              inputs=["clip:programme","clip:missing"])
    plan["effect_graph"]=bad
    with pytest.raises(ValueError,match="unknown clip"):
        audio_mix.validate_mix(plan,tmp_path)
