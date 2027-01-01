"""Actual native sample graph comparisons on synthetic nonmusical audio."""
import math
import pytest
from framerudiments.audio_effect_graph import AudioEffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_audio import AUDIO_COMPARISONS,STEREO_ONLY


@pytest.mark.parametrize("name",sorted(AUDIO_COMPARISONS))
def test_audio_catalogue_graphs_reuse_native_processors(name):
    row={"key":"a","kind":"audio-effect","name":name,"availability":"installed-builtin"}
    report=annotate_native_comparisons({"entries":[row]})
    assert row["native_kind"]=="audio-dag-recipe"
    rate=8000
    sample=[round(10**7*math.sin(i*.519)) for i in range(800)]
    source=[s for i in range(800) for s in (sample[i],sample[799-i])]
    graph=catalog_preview_graph(report,"a",sample_rate=rate,bpm="142")
    fx=AudioEffectGraph(graph,2,rate=rate,master=bool(graph.get("inputs")))
    branches={uid:source if uid=="clip:programme" else list(reversed(source)) for uid in graph.get("inputs",[])}
    got=fx.process(source,first=0,offset=0,rate=rate,source_values=branches)
    assert len(got)==len(source)
    if name in STEREO_ONLY:
        with pytest.raises(ValueError,match="stereo"):
            catalog_preview_graph(report,"a",sample_rate=rate,audio_channels=1)
    else:
        mono=catalog_preview_graph(report,"a",sample_rate=rate,audio_channels=1)
        assert AudioEffectGraph(mono,1,rate=rate,master=bool(mono.get("inputs")))


def test_room_uses_real_dry_and_delayed_branches_and_musical_fade():
    row={"key":"a","kind":"audio-effect","name":"audio_cave","availability":"installed-builtin"}
    report=annotate_native_comparisons({"entries":[row]})
    spec=catalog_preview_graph(report,"a",sample_rate=8000,audio_channels=1)
    fx=AudioEffectGraph(spec,1,rate=8000)
    out=fx.process([10**7]+[0]*3000,first=0,offset=0,rate=8000)
    assert out[0]==7000000
    assert any(out[376:])
    row={"key":"a","kind":"audio-effect","name":"fade","availability":"installed-builtin"}
    report=annotate_native_comparisons({"entries":[row]})
    spec=catalog_preview_graph(report,"a",sample_rate=8000,bpm="120",duration_beats="2",start_beat="4")
    assert spec["nodes"][0]["animation"]["clock"]=="beats"
    assert spec["nodes"][0]["animation"]["keys"][-1]["time"]=="6"
