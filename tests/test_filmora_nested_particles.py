import json

import numpy as np
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.fragment_drift import fragment_cell_size
from framerudiments.layer_transitions import render_layer_transition
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_particles import IDENTITIES

DEFAULTS=json.loads(r'''{"Base Particle Dissolve":{"uDuration":2,"uParticleSize":10},"Beam Particle Converge":{"uRadius":15,"uZoomStartNode":1,"uZoomEndNode":0,"uAlphaStartNode":0.5,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":50,"uLineCount":1,"uShowRatio":1,"uAmount":50,"uLifetime":50,"uReverse":0,"uDuration":4,"uBoundLeftX":-1,"uBoundRightX":1},"Beam Particle Dissipate":{"uRadius":15,"uZoomStartNode":1,"uZoomEndNode":0,"uAlphaStartNode":0.5,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":50,"uLineCount":1,"uShowRatio":1,"uAmount":50,"uLifetime":50,"uReverse":0,"uDuration":2,"uBoundLeftX":-1,"uBoundRightX":1},"Particle Emit":{"uCount":500000,"duration":2.5,"uTimeDifference":0,"uParticleSize":1,"uWindDirectionX":0.6,"uWindDirectionY":0.4,"uTextEditIsUpdated":1},"Sandstorm Text":{"uCount":150000,"duration":4,"dissolveDuration":4,"uEclosion":16,"uParticleSize":1,"uWindDirectionX":0.6,"uWindDirectionY":0.4,"uTextEditIsUpdated":1}}''')
PATH={"points":[[.15,.5],[.85,.5]],"closed":False}


def plate():
    a=Image.new("RGBA",(112,80))
    ImageDraw.Draw(a).rectangle((25,20,87,59),fill=(255,128,20,255))
    ImageDraw.Draw(a).rectangle((42,29,70,50),fill=(35,200,255,180))
    return a


def test_particle_drift_exact_endpoints_and_seek():
    a=plate()
    cfg={"transition_style":"particle_drift","fragment_size":4,"fragment_budget":128,"fragment_seed":44,
         "fragment_wind_x":.5,"fragment_wind_y":0,"fragment_scatter":0,"fragment_stagger":0,"fragment_shrink":0}
    frames=[render_layer_transition(a,dict(cfg,progress=p)) for p in (0,.3,.55,1,.3)]
    assert frames[0].tobytes()==a.tobytes() and frames[3].getbbox() is None
    assert frames[1].getbbox()[0]>a.getbbox()[0]
    assert frames[1].tobytes()==frames[4].tobytes() and frames[1].tobytes()!=frames[2].tobytes()
    assert fragment_cell_size((0,0,7680,4320),1,1024)>1
    cell=fragment_cell_size((0,0,7680,4320),1,1024)
    assert ((7680+cell-1)//cell)*((4320+cell-1)//cell)<=1024
    with pytest.raises(ValueError,match="fragment_budget"):
        render_layer_transition(a,dict(cfg,progress=.5,fragment_budget=500000))


def test_native_particle_graph_controls():
    a=plate()
    spec={"nodes":[{"id":"a","type":"source"},{"id":"particles","type":"layer_transition","inputs":["a"],
                  "transition_style":"particle_drift","progress":.4,"fragment_budget":64}],"output":"particles"}
    g=EffectGraph(spec)
    desc=g.control_descriptors("particles")
    assert desc["fragment_size"]["units"]=="pixels"
    assert "shard_gravity" not in desc and "tear_separation" not in desc
    x=g.render({"a":a},parameter_values={("particles","fragment_wind_x"):.6})
    y=g.render({"a":a},parameter_values={("particles","fragment_wind_x"):-.6})
    assert x.tobytes()!=y.tobytes()
    assert np.asarray(x)[...,3].max()>0


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_installed_particle_references(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in report["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-bounded-source-fragment-reference"
    controls={"budget":64}
    if name.startswith("Beam "):
        controls.update(path_spec=PATH,color="#42bbff")
    elif name!="Base Particle Dissolve":
        controls.update(unit_plate=True)
    if name!="Base Particle Dissolve":
        with pytest.raises(ValueError,match="Explicit"):
            catalog_preview_graph(report,row["key"],install_root=tmp_path)
    a=plate()
    outputs=[]
    for p in (0,.4,1):
        spec=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,progress=p,visual_controls=controls)
        g=EffectGraph(spec)
        outputs.append(g.render({"a":a}))
    if name.endswith("Converge"):
        assert outputs[0].getbbox() is None and outputs[-1].getbbox()
    else:
        assert outputs[-1].getbbox() is None and outputs[0].getbbox()
    assert outputs[1].getbbox() and outputs[1].tobytes()!=outputs[0].tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)
