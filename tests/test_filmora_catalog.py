import json
import sqlite3

import pytest
from PIL import Image, ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import (
    BUILTIN_OPTICS, BUILTIN_TRANSITION_NAMES, BUILTIN_TRANSITIONS,
    annotate_native_comparisons, catalog_preview_graph, resource_comparisons,
    scan_installed_catalog,
)
from framerudiments.project_importers.filmora_transitions import _optical_style, _is_optical


def fixture_catalog(tmp_path):
    root=tmp_path/"profile"
    root.mkdir()
    database=root/"resInfo.db"
    with sqlite3.connect(database) as db:
        for table in ("onlineCloudResourceInfo","cloudResourceInfo"):
            db.execute(f"CREATE TABLE {table}(res_id TEXT,res_slug TEXT,res_titles TEXT,res_type INT,res_sub_type INT,res_is_custom INT)")
        data=[("39136","Cross_Zoom",'{"en":"Cross Zoom"}',2,0,0),
              ("1668922","2_Fast_Zoom",'{"en":"Fast Zoom"}',2,0,0),
              ("999","Unknown",'{"en":"Unknown"}',2,0,0),
              ("9","private",'{"en":"Private custom"}',3,0,1),
              ("10","SomeFilter",'{"en":"Some Filter"}',3,0,0)]
        db.executemany("INSERT INTO onlineCloudResourceInfo VALUES(?,?,?,?,?,?)",data)
        db.executemany("INSERT INTO cloudResourceInfo VALUES(?,?,?,?,?,?)",data[:2])
    pkg=root/"Download"/"Filmora"/"transition"/"2_Fast_Zoom"
    (pkg/"Data").mkdir(parents=True)
    (pkg/"Data"/"payload-placeholder").write_bytes(b"not read by scanner")
    (pkg/"resinfo.json").write_text(json.dumps({"id":1668922,"type":2,"slug":"2_Fast_Zoom","titles":{"en":"Fast Zoom"},"secret_key":"never reported"}))
    installed=tmp_path/"15.7.20.21613"
    path=installed/"resources"/"wfx_effect"/"Transition"/"CrossZoom"
    path.mkdir(parents=True)
    (path/"CrossZoom.conf").write_text(json.dumps({"GUID":"A679E80D-8647-4028-A366-6BFFEE34715A","TRANSITION":1}))
    boris=installed/"resources"/"ofx_effect"/"Boris"/"BCC Pencil Sketch"
    boris.mkdir(parents=True)
    return root,installed,database


def test_inventory_separates_builtin_downloaded_metadata_and_online(tmp_path):
    root,install,db=fixture_catalog(tmp_path)
    original=db.read_bytes()
    report=annotate_native_comparisons(scan_installed_catalog(install,root))
    assert db.read_bytes()==original
    entries={row["key"]:row for row in report["entries"]}
    assert report["filmora_version"]=="15.7.20.21613"
    assert entries["resource:2:39136"]["availability"]=="metadata-only"
    assert entries["resource:2:1668922"]["availability"]=="downloaded-payload"
    assert entries["resource:2:1668922"]["wfp_binding"]=="not-observed"
    assert entries["resource:2:39136"]["wfp_binding"]=="catalog-identity-comparison"
    assert entries["resource:2:999"]["native_status"]=="unmapped"
    assert entries["builtin:video-transition:CrossZoom"]["wfp_binding"]=="catalog-identity-comparison"
    assert "private" not in json.dumps(report) and "secret_key" not in json.dumps(report)
    assert report["output_parity"]=="unverified"


def test_existing_transition_and_optic_implementations_render_exact_endpoints():
    a=Image.new("RGBA",(80,64),"#23456a")
    b=Image.new("RGBA",(80,64),"#b15832")
    ImageDraw.Draw(a).rectangle((6,7,45,42),fill="#eeffee")
    ImageDraw.Draw(b).ellipse((48,15,70,56),fill="#ffc32e")
    styles={v[0] for v in resource_comparisons().values() if not v[2]}|set(BUILTIN_TRANSITION_NAMES.values())
    for style in styles:
        row={"key":"test","native_status":"native-comparison","native_kind":"transition","native_style":style}
        for progress,endpoint in ((0,a),(.5,None),(1,b)):
            graph=EffectGraph(catalog_preview_graph({"entries":[row]},"test",progress))
            with graph.render({"a":a,"b":b}) as out:
                assert out.size==a.size
                if endpoint is not None:
                    assert out.tobytes()==endpoint.tobytes()
    for style in set(BUILTIN_OPTICS.values()):
        row={"key":"test","native_status":"native-comparison","native_kind":"optical","native_style":style}
        with EffectGraph(catalog_preview_graph({"entries":[row]},"test")).render({"a":a}) as out:
            assert out.size==a.size
    with pytest.raises(ValueError,match="No asset-independent"):
        catalog_preview_graph({"entries":[{"key":"test","native_status":"requires-pinned-assets"}]},"test")


def _builtin_q(guid,rid,slug,display,direction=3):
    import base64
    resource={"id":rid,"name":slug,"infoType":7,"is_custom":0,"smart_resource":0,
              "sale_mode":0,"res_sub_type":0,"res_type":2,"related_slug":"",
              "resourceRate":-1,"user_string":{}}
    values={3:b"{544708E1-2937-4e06-8B2A-2A56BE383860}".ljust(64,b"\0"),
            8:direction.to_bytes(4,"little"),12:json.dumps(resource).encode(),80:b"\1\0\0\0"}
    return {"id":guid,"virtualTransitionId":guid,"display":display,"includeTrimFrames":False,
            "placeholder":False,"placeholderStatus":0,"thisUId":"fca4bcb4-b6d1-49e4-a38e-aed62fa75398",
            "tlBegin":950,"tlEnd":1050,"type":5,"userData":[
                {"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in values.items()]}


def test_builtin_catalog_wfp_metadata_uses_current_validation():
    from framerudiments.project_importers.filmora_transitions import transition_candidate,OPTICAL_PROFILE
    for guid,(rid,slug,name,style) in BUILTIN_TRANSITIONS.items():
        q=_builtin_q(guid,rid,slug,name)
        assert _is_optical(q)
        assert _optical_style(q,3)==style
        receipt=transition_candidate({"tlBegin":0,"tlEnd":1000,"postTransition":q},OPTICAL_PROFILE,10_000_000)
        assert receipt["centered"]["style"]==style
        assert receipt["output_parity"]=="unverified"
        wrong=_builtin_q(guid,rid+1,slug,name)
        with pytest.raises(ValueError,match="identity"):
            _optical_style(wrong,3)
        bad=dict(q,paramList=[])
        with pytest.raises(ValueError):
            _optical_style(bad,3)


def test_builtin_video_and_audio_comparisons_use_existing_native_graphs():
    from framerudiments.project_importers.filmora_catalog import (
        BUILTIN_VIDEO_OPTICS,BUILTIN_VIDEO_CHAINS,BUILTIN_AUDIO)
    from framerudiments.audio_effect_graph import AudioEffectGraph
    a=Image.new("RGBA",(80,64),"#23456a")
    ImageDraw.Draw(a).rectangle((6,7,45,42),fill="#eeffee")
    for kind,items in (("optical",BUILTIN_VIDEO_OPTICS),("optical-chain",BUILTIN_VIDEO_CHAINS),("audio-dag",BUILTIN_AUDIO)):
        for name,style in items.items():
            row={"key":"test","name":name,"native_status":"native-comparison","native_kind":kind}
            row["native_style" if kind=="optical" else "native_chain"]=style if kind=="optical" else list(style)
            graph=catalog_preview_graph({"entries":[row]},"test")
            if kind=="audio-dag":
                audio=AudioEffectGraph(graph,2,rate=48000)
                pcm=[0,0,100000,100000]+[0]*2044
                assert len(audio.process(pcm,first=0,offset=0,rate=48000))==len(pcm)
            else:
                with EffectGraph(graph).render({"a":a}) as out:
                    assert out.size==a.size


def test_catalog_asset_binding_reuses_native_overlay_and_lut(tmp_path):
    from test_project_importers import paired_overlay_videos
    from framerudiments.project_importers.filmora_catalog_assets import inspect_asset_recipe
    root,install,_=fixture_catalog(tmp_path)
    overlay=root/"Download"/"Filmora"/"overlay"/"4_Abstract_Overlay"
    data=overlay/"Data"
    data.mkdir(parents=True)
    (overlay/"resinfo.json").write_text(json.dumps({"type":4,"id":12345,"slug":"Abstract_Overlay","titles":{"en":"Abstract Overlay"}}))
    color,alpha=paired_overlay_videos(data)
    xml=('<Filter><GUID>d3d7a0b1-b8ed-ee11-9d96-d8bbc1e12cbf</GUID><Name>Abstract Overlay</Name>'
         '<Transition>0</Transition><VideoOverlay><VideoFile>'+color.name+
         '</VideoFile><BlendType>0</BlendType><MultiLayer>layers.ml</MultiLayer></VideoOverlay></Filter>')
    (data/"filter.xml").write_text(xml)
    layers='<Layers><Layer File="'+alpha.name+'" AlphaLayer="1" BlendType="0"/></Layers>'
    (data/"layers.ml").write_text(layers)
    lutroot=install/"configs"/"ColorAnd3dLutPreset"/"CubeLUTFiles"
    lutroot.mkdir(parents=True)
    cube=lutroot/"identity.cube"
    cube.write_text("LUT_3D_SIZE 2\n"+"\n".join(f"{r} {g} {b}" for b in (0,1) for g in (0,1) for r in (0,1))+"\n")
    catalog=annotate_native_comparisons(scan_installed_catalog(install,root))
    row=next(r for r in catalog["entries"] if r["key"]=="resource:4:12345")
    assert row["native_status"]=="requires-local-asset-validation"
    assert row["asset_recipe"]["kind"]=="paired-overlay"
    with pytest.raises(ValueError,match="root"):
        catalog_preview_graph(catalog,row["key"])
    a=Image.new("RGBA",(32,32),(128,57,20,127))
    g0=EffectGraph(catalog_preview_graph(catalog,row["key"],0,profile_root=root))
    g1=EffectGraph(catalog_preview_graph(catalog,row["key"],.25,profile_root=root))
    with g0.render({"a":a}) as first,g1.render({"a":a}) as second:
        assert first.tobytes()==a.tobytes()
        assert second.tobytes()!=a.tobytes()
        assert second.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    lut=EffectGraph(catalog_preview_graph(catalog,"builtin:colour-lut-file:identity",install_root=install))
    with lut.render({"a":a}) as graded:
        assert graded.tobytes()==a.tobytes()
    (data/"layers.ml").write_text(layers.replace('BlendType="0"','BlendType="6"'))
    assert inspect_asset_recipe(data) is None
    with pytest.raises(ValueError,match="descriptor changed"):
        catalog_preview_graph(catalog,row["key"],.25,profile_root=root)


def test_downloaded_comparisons_route_dag_and_matte_without_silent_approximation():
    from framerudiments.project_importers.filmora_catalog_effects import DOWNLOAD_COMPARISONS
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.audio_effect_graph import AudioEffectGraph
    entries=[{"key":str(rid),"resource_id":rid,"resource_type":typ,"slug":slug,"kind":"filter",
              "name":slug,"availability":"downloaded-payload"} for typ,rid,slug in DOWNLOAD_COMPARISONS]
    catalog=annotate_native_comparisons({"entries":entries})
    a=Image.new("RGBA",(80,64),"#23456a")
    mask=Image.new("RGBA",a.size,"black")
    ImageDraw.Draw(mask).ellipse((7,7,60,49),fill="white")
    for row in entries:
        if row["native_status"]=="existing-wfp-candidate":
            continue
        if row["native_status"]=="requires-source-matte":
            with pytest.raises(ValueError,match="source matte"):
                catalog_preview_graph(catalog,row["key"])
        graph=catalog_preview_graph(catalog,row["key"],source_matte=True)
        if graph.get("kind")=="native-audio-linked-clip-optics":
            stack=ClipOpticalStack(graph["clip_optics"],(80,64))
            assert stack.stages and graph["audio_effect_graph"]["visual_outputs"]
            audio=AudioEffectGraph(graph["audio_effect_graph"],2,rate=48000)
            pcm=[20000,10000]*1024
            assert audio.process(pcm,first=0,offset=0,rate=48000)==pcm
        else:
            inputs={"a":a,**({"source-matte":mask} if row["native_kind"]=="matte-optical-chain" else {})}
            with EffectGraph(graph).render(inputs) as out:
                assert out.size==a.size
