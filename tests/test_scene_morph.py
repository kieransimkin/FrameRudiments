"""Prepared semantic bridges reuse the native beat-timed effect DAG."""
from fractions import Fraction
from types import SimpleNamespace

from PIL import Image,ImageDraw
import pytest

from framerudiments.scene_morph import SceneMorph,scene_morph_graph
from framerudiments.effect_graph import EffectGraph


def frames():
    images=[]
    for stage in range(4):
        im=Image.new("RGBA",(96,64),"#101827")
        d=ImageDraw.Draw(im)
        d.polygon([(10+stage*4,45),(30+stage*4,14),(65,25+stage*3),(80,45)],
                  fill=("#9bd7f7","#bad5ce","#e2b45b","#f5884f")[stage])
        images.append(im)
    return images


def test_prepared_scene_morph_exact_keys_and_native_graph():
    a,b,c,d=frames()
    images=[a,b,c,d]
    positions=[0,Fraction(1,4),Fraction(3,4),1]
    ids=["start","bridge-a","bridge-b","end"]
    plan=SceneMorph(images,positions)
    graph=EffectGraph(scene_morph_graph(ids,start_beat=8,duration_beats=4,positions=positions))
    try:
        for p in (Fraction(0),Fraction(1,8),Fraction(1,4),Fraction(1,2),
                  Fraction(3,4),Fraction(7,8),Fraction(1),Fraction(1,8)):
            with plan.render(p) as expected,graph.render(dict(zip(ids,images)),
                 context=SimpleNamespace(beat=float(8+4*p))) as actual:
                assert actual.tobytes()==expected.tobytes()
                if p in positions:
                    assert expected.tobytes()==images[positions.index(p)].tobytes()
        assert set(plan.reports)=={0,1,2}
        assert plan.active_index==0
    finally:
        plan.close()
        for im in images:
            im.close()


@pytest.mark.parametrize("ids,positions",[
    (["a","b"],None),(["a","b","c"],[0,0,1]),
    (["a","a","c"],None),(["a","b","scene-morph"],None),
    (["a","b","c"],[0,.5,.9]),
])
def test_scene_morph_invalid_recipe(ids,positions):
    with pytest.raises(ValueError):
        scene_morph_graph(ids,start_beat=0,duration_beats=4,positions=positions)


def test_structure_handoff_remains_explicit_native_effect():
    a,b,*_=frames()
    graph=EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
        {"id":"t","type":"transition","transition_style":"structure_handoff","inputs":["a","b"],"progress":.5}],"output":"t"})
    with graph.render({"a":a,"b":b}) as mid:
        assert mid.size==a.size
        assert mid.getchannel("A").getextrema()==(255,255)
