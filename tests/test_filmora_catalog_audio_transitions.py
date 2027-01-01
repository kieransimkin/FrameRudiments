import json
import math
from fractions import Fraction

import pytest

from framerudiments.audio_effect_graph import AudioEffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph, _builtin_groups
from framerudiments.project_importers.filmora_catalog_audio_transitions import IDENTITIES


@pytest.mark.parametrize("name",sorted(IDENTITIES))
@pytest.mark.parametrize("beats",[True,False])
def test_native_audio_transitions(tmp_path,name,beats):
    identity,curve=IDENTITIES[name]
    p=tmp_path/"resources/transition"/name/"description.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"type":"audio_transition","unique_name":identity}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=report["entries"][0]
    assert row["native_status"]=="requires-local-audio-transition-descriptor"
    duration={"bpm":120,"duration_beats":"2","start_beat":"4"} if beats else {"duration_seconds":"1"}
    rate=8000
    spec=catalog_preview_graph(report,row["key"],install_root=tmp_path,sample_rate=rate,audio_channels=1,**duration)
    graph=AudioEffectGraph(spec,1,master=True,rate=rate)
    amplitude=1000000
    start=2*rate if beats else 0
    def sample(at,a,b):
        inputs={uid:[a if uid=="clip:a" else b] for uid in spec["inputs"]}
        return graph.process([0],first=start+at,offset=at,rate=rate,source_values=inputs)[0]
    if curve=="sum":
        assert sample(0,amplitude,amplitude)==2*amplitude
    elif curve=="fade":
        assert sample(0,amplitude,amplitude)==0
        assert sample(rate//2,amplitude,amplitude)==amplitude//2
        assert sample(rate,amplitude,amplitude)==amplitude
    else:
        assert sample(0,amplitude,0)==amplitude and sample(0,0,amplitude)==0
        assert sample(rate,amplitude,0)==0 and sample(rate,0,amplitude)==amplitude
        a,b=sample(rate//2,amplitude,0),sample(rate//2,0,amplitude)
        assert a==b
        if curve=="constant-gain":
            assert a+b==amplitude
        elif curve=="constant-power":
            assert abs(math.hypot(a,b)-amplitude)<2
        elif curve=="exponential":
            assert a+b<amplitude
        else:
            assert a+b>amplitude
        for i in range(10):
            assert sample(rate*i//10,amplitude,0)>=sample(rate*(i+1)//10,amplitude,0)
        assert Fraction(0)<=Fraction(a,amplitude)<=1
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,**duration)
