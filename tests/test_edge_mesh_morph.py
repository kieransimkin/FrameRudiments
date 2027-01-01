"""One shared nonfolding edge-fitted topology, no generated keyframes."""
import numpy as np
from PIL import Image,ImageDraw
import pytest

from framerudiments.edge_mesh_morph import EdgeMeshMorph,MIN_AREA_RATIO
from framerudiments.effect_graph import EffectGraph


def sources():
    a=Image.new("RGBA",(181,127),"#131d37")
    b=Image.new("RGBA",(181,127),"#33201a")
    d,e=ImageDraw.Draw(a),ImageDraw.Draw(b)
    d.polygon([(0,105),(54,20),(88,68),(112,11),(179,96)],fill="#daa56e",outline="white",width=4)
    d.line([(0,112),(125,100),(180,119)],fill="#55c8e6",width=6)
    e.ellipse((25,14,147,111),fill="#c36a54",outline="white",width=3)
    e.polygon([(25,53),(3,75),(59,66)],fill="#eec656",outline="black",width=2)
    e.ellipse((65,39,76,50),fill="black")
    return a,b


def test_edge_fit_fixed_topology_and_continuous_proof():
    a,b=sources()
    p=EdgeMeshMorph(a,b)
    report=p.report()
    assert report["handle_count"]==len(p.base)==len(p.vertices_a)==len(p.vertices_b)
    assert report["triangle_count"]==len(p.triangles)
    assert report["continuous_minimum_area_ratio"]>=MIN_AREA_RATIO
    assert report["max_handle_motion_analysis_px"]>2
    assert not report["intermediate_generation"] and not report["center_reveal"]
    for prefix in ("source","target"):
        assert report["fit"][prefix+"_edge_distance_after"]<report["fit"][prefix+"_edge_distance_before"]
    assert np.allclose(p.vertices(.25),.75*p.vertices(0)+.25*p.vertices(1))
    assert np.allclose(p.vertices(.75)-p.vertices(.5),p.vertices(.5)-p.vertices(.25))
    with p.render(0) as first,p.render(1) as last:
        assert first.tobytes()==a.tobytes() and last.tobytes()==b.tobytes()
    with p.render(.5) as first,p.render(.17) as other,p.render(.5) as second:
        assert first.tobytes()==second.tobytes()
        assert first.tobytes()!=other.tobytes()
        assert first.getchannel("A").getextrema()==(255,255)
        with Image.blend(a,b,.5) as dissolve:
            assert np.abs(np.asarray(first,dtype=int)-np.asarray(dissolve,dtype=int)).mean()>1
        graph=EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
            {"id":"t","type":"transition","transition_style":"edge_mesh_morph","inputs":["a","b"],"progress":.5}],"output":"t"})
        with graph.render({"a":a,"b":b}) as actual:
            assert actual.tobytes()==first.tobytes()


def test_mesh_flat_and_transparent_endpoints_are_bounded():
    with Image.new("RGBA",(64,32),(255,0,0,128)) as a,Image.new("RGBA",(64,32),(0,0,255,0)) as b:
        p=EdgeMeshMorph(a,b)
        with p.render(.5) as out:
            assert out.getchannel("A").getextrema()==(64,64)
            assert out.getpixel((30,16))==(255,0,0,64)
        assert p.report()["continuous_minimum_area_ratio"]>=MIN_AREA_RATIO
        with pytest.raises(ValueError):
            p.render(1.1)

def test_sparse_contours_allow_shared_handles_and_occlusion():
    a=Image.new("RGBA",(160,160),"#17293f")
    b=Image.new("RGBA",(160,160),"#344015")
    ImageDraw.Draw(a).line((20,80,140,80),fill="white",width=2)
    d=ImageDraw.Draw(b)
    d.line((20,32,140,42),fill="white",width=2)
    d.line((20,125,140,115),fill="#ffcc66",width=2)
    plan=EdgeMeshMorph(a,b,cells=10)
    assert max(plan.report()["expanded_search_handles"])>10
    assert min(plan.report()["max_handles_assigned_same_contour"])>2
    assert plan.minimum_area_ratio>=MIN_AREA_RATIO
    assert plan.report()["visibility"]=="warped-material-blend"
    with plan.render(.5) as mid:
        assert mid.getchannel("A").getextrema()==(255,255)
        assert plan.last_blended_fraction==1.
    with plan.render(.01) as early,plan.render(.99) as late:
        assert early.tobytes()!=late.tobytes()
    graph=EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
        {"id":"t","type":"transition","transition_style":"edge_mesh_morph","inputs":["a","b"],
         "progress":.5,"mesh_cells":10,"mesh_occlusion":False}],"output":"t"})
    plain=EdgeMeshMorph(a,b,cells=10,occlusion=False)
    with graph.render({"a":a,"b":b}) as actual,plain.render(.5) as expected:
        assert actual.tobytes()==expected.tobytes()
        assert plain.last_blended_fraction==1.
    with pytest.raises(ValueError,match="mesh controls"):
        EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
            {"id":"t","type":"transition","transition_style":"dissolve","inputs":["a","b"],"mesh_cells":10}],"output":"t"})


def test_explicit_normalized_contour_matches_refine_shared_grid():
    a=Image.new("RGBA",(128,128),"#18251f")
    b=a.copy()
    ImageDraw.Draw(a).rectangle((25,25,58,58),outline="white",width=4)
    ImageDraw.Draw(b).rectangle((43,28,76,61),outline="white",width=4)
    anchors=[{"from":[25/127,25/127],"to":[43/127,28/127]},
             {"from":[58/127,58/127],"to":[76/127,61/127]}]
    plan=EdgeMeshMorph(a,b,landmarks=anchors)
    fit=plan.report()["landmarks"]
    assert fit["count"]==2
    assert fit["mean_residual_after"]<=fit["mean_residual_before"]
    assert plan.minimum_area_ratio>=MIN_AREA_RATIO
    with pytest.raises(ValueError,match="normalized"):
        EdgeMeshMorph(a,b,landmarks=[{"from":[2,0],"to":[.2,.3]}])


def test_narrow_canvas_prior_size_matches_analysis_mesh():
    with Image.new("RGBA",(16,1024),"#162732") as a,Image.new("RGBA",(16,1024),"#302716") as b:
        ImageDraw.Draw(a).line((3,5,12,1000),fill="white",width=2)
        ImageDraw.Draw(b).line((12,5,3,1000),fill="white",width=2)
        mesh=EdgeMeshMorph(a,b,cells=4)
        with mesh.render(.5) as frame:
            assert frame.size==a.size
            assert frame.getchannel("A").getextrema()==(255,255)

def test_masked_occlusion_follows_coherent_warped_contours():
    a,b=sources()
    ma=Image.new("L",a.size)
    mb=Image.new("L",b.size)
    ImageDraw.Draw(ma).polygon([(0,105),(54,20),(88,68),(112,11),(179,96)],fill=255)
    ImageDraw.Draw(mb).ellipse((25,14,147,111),fill=255)
    p=EdgeMeshMorph(a,b,occlusion=True,source_mask=ma,target_mask=mb)
    assert p.report()["visibility"]=="signed-distance-region-occlusion"
    assert p.report()["mask_boundary_landmarks"]>0
    with p.render(.5) as expected:
        assert expected.getchannel("A").getextrema()==(255,255)
        assert p.last_blended_fraction<.8
        nodes=[{"id":k,"type":"source"} for k in ("a","b","ma","mb")]
        nodes.append({"id":"t","type":"transition","transition_style":"edge_mesh_region_morph",
                      "inputs":["a","b","ma","mb"],"progress":.5})
        graph=EffectGraph({"nodes":nodes,"output":"t"})
        with graph.render({"a":a,"b":b,"ma":ma.convert("RGBA"),"mb":mb.convert("RGBA")}) as actual:
            assert actual.tobytes()==expected.tobytes()
    with p.render(0) as first,p.render(1) as last:
        assert first.tobytes()==a.tobytes() and last.tobytes()==b.tobytes()
    with pytest.raises(ValueError,match="both reviewed"):
        EdgeMeshMorph(a,b,occlusion=True)


def test_network_matches_every_detected_edge_bidirectionally():
    a,b=sources()
    p=EdgeMeshMorph(a,b,match_mode="network")
    r=p.report()["edge_network"]
    assert r["all_detected_edges_assigned"]
    assert r["matched_pairs"]==r["representatives"]
    assert r["source_points_matched"]==r["source"]["edge_pixels"]
    assert r["target_points_matched"]==r["target"]["edge_pixels"]
    assert r["pixel_pair_constraints"]==r["source_points_matched"]+r["target_points_matched"]
    assert r["applied"]
    assert r["mean_pair_fit_residual_after"]<=r["mean_pair_fit_residual_before"]
    assert p.minimum_area_ratio>=MIN_AREA_RATIO
    local=EdgeMeshMorph(a,b,match_mode="local")
    assert local.report()["edge_network"] is None
    assert local.report()["match_mode"]=="local"
    with pytest.raises(ValueError,match="mesh_match_mode"):
        EdgeMeshMorph(a,b,match_mode="unknown")


def test_network_assignment_is_bijective_and_minimum_cost():
    from itertools import permutations
    from framerudiments.edge_network_matching import _hungarian
    cost=np.array([[4.,3.,1.,2.],[2.,8.,6.,4.],[9.,5.,4.,6.],[7.,2.,5.,9.]])
    assignment=_hungarian(cost)
    assert sorted(assignment)==list(range(len(cost)))
    assert cost[np.arange(len(cost)),assignment].sum()==min(
        cost[np.arange(len(cost)),candidate].sum()
        for candidate in permutations(range(len(cost))))


def test_major_structure_transport_tracks_substantial_displacement():
    a=Image.new("RGBA",(256,256),"#1c2842")
    b=a.copy()
    ImageDraw.Draw(a).ellipse((14,45,108,183),fill="#efe9bb",outline="#b6b5b2",width=4)
    ImageDraw.Draw(b).ellipse((139,61,235,199),fill="#ecd9a3",outline="#b6b5b2",width=4)
    p=EdgeMeshMorph(a,b,match_mode="strong")
    r=p.report()["edge_network"]
    assert r["coarse_structure_motion_px"]>60
    assert r["mean_pair_distance_analysis_px"]>110
    assert r["mean_pair_fit_residual_after"]<2
    assert r["pixel_pair_constraints"]==r["source_points_matched"]+r["target_points_matched"]
    assert p.minimum_area_ratio>=MIN_AREA_RATIO
    with p.render(.5) as midpoint:
        # The bright, moving object should be centered at the halfway point,
        # rather than leaving two bright ghosts at the old endpoint positions.
        pixels=np.asarray(midpoint)
        y,x=np.where(pixels[:,:,0]>180)
        assert 95<x.mean()<155
        assert x.std()<40


def test_strong_is_a_separate_native_effect_and_network_is_preserved():
    a,b=sources()
    ordinary=EdgeMeshMorph(a,b)
    strong=EdgeMeshMorph(a,b,match_mode="strong")
    assert ordinary.report()["match_mode"]=="network"
    assert "coarse_structure_motion_px" not in ordinary.report()["edge_network"]
    assert "coarse_structure_motion_px" in strong.report()["edge_network"]
    nodes=[{"id":"a","type":"source"},{"id":"b","type":"source"},
           {"id":"t","type":"transition","transition_style":"edge_mesh_strong_morph",
            "inputs":["a","b"],"progress":.5}]
    graph=EffectGraph({"nodes":nodes,"output":"t"})
    with graph.render({"a":a,"b":b}) as actual,strong.render(.5) as expected:
        assert actual.tobytes()==expected.tobytes()
    with ordinary.render(.5) as old,strong.render(.5) as updated:
        assert old.tobytes()!=updated.tobytes()
