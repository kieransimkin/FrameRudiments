import json
import numpy as np
from PIL import Image,ImageDraw
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_filter import render_filter,filter_capabilities
from framerudiments.effect_graph_backend_contract import gpu_requirements
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_nested import DEPTH_FILTER_IDENTITIES

DEFAULTS = {'Bilateral Filter': {'uEclosion': 9}, 'CinematicFocus': {'aperture': 0.5, 'focus_disparity': 5, 'focus_center_x': 0.478128761, 'focus_center_y': 0.466749638, 'focus_width': 0.147834331, 'focus_height': 0.23839885, 'indicator_opacity': 1}, 'Compare Depth': {}, 'Human Segmentation GL Effect': {'Edge Thickness': 0, 'Edge Feather': 0, 'need gray Image': 0}, 'HumanSegmentationHairEffect': {'isHaveHumanSegmentationHairCache': 0}, 'Orientation Aligned Bilateral': {'iteration': 0, 'sigma_d': 30, 'sigma_r': 4.25, 'pass': 0}, 'SegmentPostProcess': {'spp_type': 0, 'spp_invert': 0, 'spp_color': 0, 'spp_pattern': '', 'spp_opacity': 100, 'spp_blankmask': 0}}


def noisy():
    rng=np.random.default_rng(2)
    rgb=rng.integers(20,65,(64,96,3),dtype=np.uint8)
    rgb[:,48:,:]+=170
    return Image.fromarray(np.concatenate([rgb,np.full((64,96,1),255,dtype=np.uint8)],axis=-1))


@pytest.mark.parametrize("kind",["bilateral","oriented_bilateral"])
def test_native_bilateral_is_alpha_safe_deterministic_and_edge_aware(kind):
    a=noisy()
    cfg={"filter_type":kind,"filter_radius":3,"filter_range_sigma":.12}
    copy=a.copy()
    with render_filter(a,cfg) as b,render_filter(a,cfg) as c:
        assert b.tobytes()==c.tobytes() and a.tobytes()==copy.tobytes()
        assert np.asarray(b)[:,5:43,:3].std()<np.asarray(a)[:,5:43,:3].std()
        assert np.asarray(b)[:,47,:3].max()<90 and np.asarray(b)[:,48,:3].min()>150
    a=Image.new("RGBA",(24,24),(255,0,255,0))
    ImageDraw.Draw(a).rectangle((6,6,18,18),fill=(80,40,20,180))
    hidden=Image.new("RGBA",a.size,(0,255,0,0))
    ImageDraw.Draw(hidden).rectangle((6,6,18,18),fill=(80,40,20,180))
    with render_filter(a,cfg) as b,render_filter(hidden,cfg) as c:
        assert b.tobytes()==c.tobytes() and b.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    assert render_filter(a,dict(cfg,filter_mix=0)).tobytes()==a.tobytes()
    assert not filter_capabilities(cfg)["gpu_native"]
    assert not gpu_requirements("filter",cfg,1).supported


@pytest.mark.parametrize("name",sorted(DEPTH_FILTER_IDENTITIES))
def test_installed_depth_filter_recipe(tmp_path,name):
    rel,guid=DEPTH_FILTER_IDENTITIES[name]
    path=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-bilateral-or-explicit-matte-depth-reference"
    a=noisy()
    if name in ("Bilateral Filter","Orientation Aligned Bilateral"):
        graph=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size))
        with graph.render({"a":a}) as out:
            assert out.tobytes()!=a.tobytes() and out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    else:
        with pytest.raises(ValueError,match="Explicit"):
            catalog_preview_graph(report,row["key"],install_root=tmp_path)
        kwargs={"visual_controls":{"focus_plane":0}} if name=="CinematicFocus" else {}
        graph=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,source_matte=True,canvas=a.size,**kwargs))
        m=Image.new("RGBA",a.size,"black")
        ImageDraw.Draw(m).rectangle((24,12,70,52),fill="white")
        if name=="Compare Depth":
            with graph.render({"a":m,"source-depth":m}) as out:
                assert out.getpixel((40,30))[:3]==(0,0,0)
        elif name=="CinematicFocus":
            with graph.render({"a":a,"source-depth":Image.new("RGBA",a.size,"white")}) as blurred,graph.render({"a":a,"source-depth":Image.new("RGBA",a.size,"black")}) as focused:
                assert focused.tobytes()==a.tobytes() and blurred.tobytes()!=a.tobytes()
        else:
            with graph.render({"a":a,"source-matte":m}) as out:
                assert out.getpixel((0,0))[3]==0 and out.getpixel((40,30))[3]==255
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,source_matte=True)
