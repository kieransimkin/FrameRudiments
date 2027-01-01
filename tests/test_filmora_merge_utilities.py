import json
import numpy as np
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_raster import render_raster_with_alpha
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS
from framerudiments.project_importers.filmora_catalog_services import MERGE_UTILITY_IDENTITIES


@pytest.mark.parametrize("channel",["red","green","blue","alpha"])
@pytest.mark.parametrize("output",["grayscale","matte"])
def test_channel_extract_exact_and_hidden_safe(channel,output):
    a=Image.new("RGBA",(3,1))
    a.putdata([(200,100,50,128),(220,10,200,0),(60,80,120,255)])
    cfg={"raster_type":"channel_extract","channel_select":channel,"channel_output":output}
    b,lineage=render_raster_with_alpha(a,cfg,original_alpha=a.getchannel("A"))
    idx={"red":0,"green":1,"blue":2,"alpha":3}[channel]
    v=128 if channel=="alpha" else round(a.getpixel((0,0))[idx]*128/255)
    assert b.getpixel((0,0))==((v,v,v,255) if output=="grayscale" else (255,255,255,v))
    assert b.getpixel((1,0))==((0,0,0,255) if output=="grayscale" else (0,0,0,0))
    assert lineage.tobytes()==b.getchannel("A").tobytes()


@pytest.mark.parametrize("grid",[(2,3),(4,5),(11,9),(1,1)])
def test_nearest_grid_exact_reference_and_lineage(grid):
    source=Image.fromarray(np.random.default_rng(42).integers(1,256,(8,7,4),dtype=np.uint8))
    cfg={"raster_type":"nearest_grid","nearest_grid_size":list(grid)}
    # Exact integer pixel-centre convention, no hidden upscale interpolation.
    xs=[((2*((2*x+1)*grid[0]//(2*source.width))+1)*source.width)//(2*grid[0]) for x in range(source.width)]
    ys=[((2*((2*y+1)*grid[1]//(2*source.height))+1)*source.height)//(2*grid[1]) for y in range(source.height)]
    expected=np.asarray(source)[np.asarray(ys)[:,None],np.asarray(xs)[None,:]]
    out,alpha=render_raster_with_alpha(source,cfg,original_alpha=source.getchannel("A"))
    assert np.array_equal(np.asarray(out),expected)
    assert np.array_equal(np.asarray(alpha),expected[...,3])
    assert render_raster_with_alpha(source,cfg,tile_rows=1)[0].tobytes()==out.tobytes()
    assert render_raster_with_alpha(source,dict(cfg,raster_mix=0))[0].tobytes()==source.tobytes()


@pytest.mark.parametrize("kind,name",sorted(MERGE_UTILITY_IDENTITIES))
def test_installed_merge_comparisons(tmp_path,kind,name):
    filename,guid=MERGE_UTILITY_IDENTITIES[kind,name]
    path=tmp_path/BUILTIN_GROUPS[kind]/name/filename
    path.parent.mkdir(parents=True)
    defaults={"channel":3} if name=="channelControl" else {"reSizeType":1}
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in defaults.items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(v for v in r["entries"] if v["name"]==name)
    assert row["native_status"]=="requires-local-service-descriptor"
    assert row["service_recipe"]["comparison_scope"]=="explicit-channel-or-nearest-grid"
    with pytest.raises(ValueError,match="Explicit"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    a=Image.fromarray(np.random.default_rng(19).integers(0,256,(64,96,4),dtype=np.uint8))
    controls={"channel":"alpha","output":"grayscale"} if name=="channelControl" else {"grid_width":12,"grid_height":9}
    graph=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls))
    with graph.render({"a":a}) as b:
        assert b.size==a.size and b.tobytes()!=a.tobytes()
    if name=="channelControl":
        assert set(graph.control_descriptors("effect")["channel_select"]["choices"])=={"red","green","blue","alpha","luminance"}
    else:
        with graph.render({"a":a},parameter_values={("effect","nearest_grid_size.x"):24}) as c:
            assert c.tobytes()!=graph.render({"a":a}).tobytes()
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)
