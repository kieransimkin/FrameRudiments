"""Exact sample-rate conversion tests using synthetic signals."""
import math
import pytest

from framerudiments import audio_mix
from test_audio_mix import pcm16,mix_plan,clip,read32


def conversion(lo,hi,source_rate):
    return {"mode":"sample-rate-conversion","direction":"forward","source_start":str(lo),
            "source_end":str(hi),"source_rate":source_rate}


def test_nominal_conversion_duration_and_chunk_invariance(tmp_path,monkeypatch):
    sr,rate=48000,44100
    values=[round(12000*math.sin(2*math.pi*1000*(i+.5)/sr)) for i in range(480)]
    source=pcm16(tmp_path/"source.wav",values,rate=sr)
    spec=mix_plan(441,[clip("tone",source,0,0,441,retime=conversion(0,480,sr))],rate=rate)
    monkeypatch.setattr(audio_mix,"CHUNK",67)
    target=tmp_path/"down.wav"
    receipt,_=audio_mix.render_mix(spec,target,base=tmp_path)
    actual=read32(target)
    assert len(actual)==441
    assert receipt["plan"]["clips"][0]["retime"]["source_rate"]==48000
    assert receipt["sample_rate_conversion_policy"]
    expected=[12000*65536*math.sin(2*math.pi*1000*(i+.5)/rate) for i in range(441)]
    err=math.sqrt(sum((a-b)**2 for a,b in zip(actual[20:-20],expected[20:-20]))/401)
    assert err<12000*65536*.001
    monkeypatch.setattr(audio_mix,"CHUNK",19)
    other=tmp_path/"other.wav"
    audio_mix.render_mix(spec,other,base=tmp_path)
    assert target.read_bytes()==other.read_bytes()


def test_downsample_rejects_alias_and_keeps_constant(tmp_path):
    sr,rate=96000,44100
    samples=[round(12000*math.sin(2*math.pi*35000*(i+.5)/sr)) for i in range(960)]
    src=pcm16(tmp_path/"high.wav",samples,rate=sr)
    target=tmp_path/"low.wav"
    audio_mix.render_mix(mix_plan(441,[clip("high",src,0,0,441,retime=conversion(0,960,sr))],rate=rate),target,base=tmp_path)
    actual=read32(target)
    assert max(abs(x) for x in actual[30:-30])<12000*65536*.005
    const=pcm16(tmp_path/"const.wav",[1000]*480,rate=48000)
    output=tmp_path/"const-out.wav"
    audio_mix.render_mix(mix_plan(440,[clip("constant",const,0,0,440,retime=conversion("1/4","479/1",48000))],rate=44100),output,base=tmp_path)
    assert read32(output)==(1000<<16,)*440


@pytest.mark.parametrize("retime",[
    None,conversion(0,480,44100),conversion(0,470,48000),
    {**conversion(0,480,48000),"direction":"reverse"},
])
def test_rate_conversion_invalid_or_implicit_rejected(tmp_path,retime):
    source=pcm16(tmp_path/"source.wav",[2]*480,rate=48000)
    spec=mix_plan(441,[clip("bad",source,0,0,441,**({"retime":retime} if retime else {}))],rate=44100)
    with pytest.raises(ValueError):
        audio_mix.render_mix(spec,tmp_path/"blocked.wav",base=tmp_path)
    assert not (tmp_path/"blocked.wav").exists()
