import json
from copy import deepcopy
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.path_mattes import trimmed_segments,validate_path_spec
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS
from framerudiments.project_importers.filmora_catalog_services import PATH_STAGE_IDENTITIES,PATH_INFRASTRUCTURE

DEFAULTS = {'path': {}, 'path_bind': {}, 'path_clear': {}, 'path_render': {'type': 0}, 'path_trim': {'direction': 0, 'start': 0, 'end': 100, 'offset': 0, 'scope': 0, 'mode': 1, 'auto_rotation': 1}, 'shape_render': {'auto_rotation': 1, 'show_line': 1, 'start_shape': 0, 'end_shape': 0, 'is_shape_inclose': 0}}
SPEC={"points":[[.1,.5],[.9,.5],[.9,.8]],"closed":False}


def test_trim_is_physical_arc_length_not_vertex_index():
    segments=trimmed_segments(SPEC,(100,100),0,.5)
    assert len(segments)==1
    assert segments[0][0]==(10,50)
    assert segments[0][1]==pytest.approx((65,50))
    assert trimmed_segments(SPEC,(100,100),.5,.5)==[]
    reversed_segments=trimmed_segments(SPEC,(100,100),0,.5,reverse=True)
    assert reversed_segments[0][0]==(90,80)
    assert reversed_segments[-1][1]==pytest.approx((65,50))


def test_closed_path_wrap_and_offset():
    square={"points":[[.1,.1],[.9,.1],[.9,.9],[.1,.9]],"closed":True}
    segments=trimmed_segments(square,(100,100),.75,.25)
    assert len(segments)==2
    assert segments[0][0]==(10,10) and segments[0][1]==(90,10)
    assert segments[1][0]==(10,90) and segments[1][1]==(10,10)
    assert trimmed_segments(square,(100,100),0,1,offset=.3)==trimmed_segments(square,(100,100),0,1)


@pytest.mark.parametrize("spec",[{},{"points":[[0,0],[1,1]],"closed":True},
    {"points":[[0,0],[0,0]],"closed":False},{"points":[[0,0],[2,1]],"closed":False}])
def test_invalid_geometry(spec):
    with pytest.raises(ValueError):
        validate_path_spec(spec)


@pytest.mark.parametrize("kind,name", sorted(PATH_STAGE_IDENTITIES))
def test_installed_path_stage(tmp_path,kind,name):
    file,identity=PATH_STAGE_IDENTITIES[kind,name]
    path=tmp_path/BUILTIN_GROUPS[kind]/name/file
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"unique_name":identity,"params":[{"name":k,"default_value":v} for k,v in DEFAULTS[name].items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(v for v in r["entries"] if v["name"]==name)
    if name in PATH_INFRASTRUCTURE:
        assert row["native_status"]=="inventory-container"
        with pytest.raises(ValueError,match="No asset-independent"):
            catalog_preview_graph(r,row["key"],install_root=tmp_path)
        return
    assert row["native_status"]=="requires-local-service-descriptor"
    with pytest.raises(ValueError,match="Explicit path_spec"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    a=Image.new("RGBA",(100,100),"red")
    graph=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,
                      visual_controls={"path_spec":SPEC,"stroke_width":8,"end":.5}))
    before=deepcopy(graph.nodes["stroke"].config)
    with graph.render({"a":a}) as out:
        assert out.getpixel((20,50))[3]==255
        assert out.getpixel((84,50))[3]==0 and out.getpixel((90,75))[3]==0
    outputs=[]
    for end in (.5,1,0,.5):
        with graph.render({"a":a},parameter_values={("stroke","optic_path_trim_end"):end}) as out:
            outputs.append(out.tobytes())
            if end==1:
                assert out.getpixel((90,75))[3]==255
            elif end==0:
                assert out.getbbox() is None
    assert outputs[0]==outputs[-1] and len(set(outputs))==3
    assert before==graph.nodes["stroke"].config
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls={"path_spec":SPEC})
