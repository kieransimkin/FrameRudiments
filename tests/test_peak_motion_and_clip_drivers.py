from fractions import Fraction
from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments.peak_motion import PeakEnvelope,MotionPeaks
from framerudiments.timeline import BeatClock
from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_modulation import EffectGraphControls
from framerudiments.video_clip import ClipClock


def test_explicit_peak_beats_ticks_pips_and_seek():
    clock=BeatClock(bpm=120)
    cfg={"kind":"peak-envelope","events":[{"at":{"pips":64}},{"at":{"ticks":32},"strength":.5}],
         "hold":{"pips":8},"release":{"beats":"1/4"}}
    signal=PeakEnvelope(cfg,clock)
    assert signal.values(.2,continuous_beat=0)==(-1.,)
    assert signal.values(.5,continuous_beat=1)==(1.,)
    assert signal.values(1,continuous_beat=2)==(0.,)
    assert signal.values(1.25,continuous_beat=2.5)==(-1.,)
    assert signal.values(.5,continuous_beat=1)==(1.,)
    source=PeakEnvelope({**cfg,"repeat_clock":"source"},clock)
    assert source.values(.5,continuous_beat=19)==(1.,)
    with pytest.raises(ValueError,match="strictly increasing"):
        PeakEnvelope({**cfg,"events":[{"at":{"beats":1}},{"at":{"pips":64}}]},clock)


def test_peak_from_native_pip_samples_is_causal(monkeypatch,tmp_path):
    # Exercise only the peak adapter: native implementation tested separately.
    class NativeMotion:
        kind="named"
        value_dimensions=("x","y","z")
        recording=None
        rate=1
        origin=phase=0
        config={"repeat_clock":"continuous"}
        files=[]
        evidence={}
        def _named(self,pip):
            return ((0,.5,1,1,.5,0,0,0)[pip%8],0,0)
    monkeypatch.setattr("framerudiments.motion.Motion",lambda *args:NativeMotion())
    clock=BeatClock(bpm=120)
    m=MotionPeaks({"kind":"motion-peaks","motion":{"kind":"named","pattern":"fixture"},"axis":"x",
                   "hold":{"pips":1},"release":{"pips":2}},tmp_path,clock)
    assert m.values(0,continuous_beat=Fraction(3,64))==(-1.,)
    assert m.values(0,continuous_beat=Fraction(4,64))==(1.,)
    assert m.values(0,continuous_beat=Fraction(5,64))==(1.,)
    assert m.values(0,continuous_beat=Fraction(7,64))==(-1.,)
    assert m.values(0,continuous_beat=Fraction(4,64))==(1.,)


def context(frame):
    return SimpleNamespace(frame=frame,source_seconds=frame/128,output_seconds=frame/128,
                           beat=Fraction(frame,64))


def test_named_motion_and_authored_peaks_drive_clip_and_graph(tmp_path):
    dr=pytest.importorskip("dancerudiments")
    clock=BeatClock(bpm=120)
    project=SimpleNamespace(base=tmp_path,clock=clock,ref=lambda x:x)
    motion={"kind":"named","pattern":"circle"}
    peaks={"kind":"peak-envelope","events":[{"at":{"pips":16}}],"hold":{"pips":2},"release":{"pips":8}}
    stack=ClipOpticalStack([
        {"optic":"pulse_blur","optic_amount":0,"audio_drive":{"clock":"motion","motion":motion,"axis":"x",
             "channels":{"optic_amount":[0,1]}}},
        {"optic":"highlight","optic_amount":0,"audio_drive":{"clock":"motion","motion":peaks,"axis":"peak",
             "channels":{"optic_amount":[0,1]}}},
    ],(64,64),project)
    clip=ClipClock(1,0,2,0,2)
    for pip in (0,16,30,16):
        stages,_=stack.sample(clip,Fraction(pip,128),context(pip))
        assert stages[0]["optic_amount"]==pytest.approx((dr.sample("circle",pip).x+1)/2)
        assert stages[1]["optic_amount"]==(1 if pip==16 else 0)
        a=Image.new("RGBA",(64,64),"blue")
        with clip_optical_graph(stages).render({"source":a}) as out:
            assert out.size==a.size
    graph=EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"a","type":"opacity","inputs":["s"],"opacity":0}],
                       "output":"a"})
    controls=EffectGraphControls(project,graph,[{"node":"a","property":"opacity","motion":peaks,
                                                "axis":"peak","range":[0,1]}],context)
    assert controls.values(context(0),graph)[("a","opacity")]==0
    assert controls.values(context(16),graph)[("a","opacity")]==1
    assert controls.values(context(30),graph)[("a","opacity")]==0
    from framerudiments.motion import Motion
    peak=Motion({"kind":"motion-peaks","motion":motion,"axis":"x","release":{"pips":4}},tmp_path,clock)
    series=[peak.values(i/128,continuous_beat=Fraction(i,64))[0] for i in range(129)]
    assert max(series)>0 and min(series)==-1
    assert all(peak.values(i/128,continuous_beat=Fraction(i,64))[0]==series[i] for i in reversed(range(129)))


def test_audio_binding_clock_mismatch_rejected():
    bad={"optic":"pulse_blur","audio_drive":{"clock":"motion","motion":{"kind":"audio-graph","node":"a"},
                                             "axis":"rms","channels":{"optic_amount":[0,1]}}}
    with pytest.raises(ValueError,match="programme clock"):
        ClipOpticalStack([bad],(32,32))
