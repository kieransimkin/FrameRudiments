from hashlib import sha256
from pathlib import Path
import base64
import json

from PIL import Image
import pytest

from framerudiments.project_importers import filmora_local_assets as local
from framerudiments.project_importers import filmora_effects as fx
from framerudiments.project_importers import filmora_transitions as tr
from framerudiments.project_importers import pin
from framerudiments.project_importers import importer_for
from test_project_importers import fixture, stacked_overlay_video, zoom_family_effect


def test_installed_asset_resolution_exact_reference_profile_and_explicit_override(tmp_path, monkeypatch):
    root=tmp_path/"installed"
    root.mkdir()
    bounded=root/"known.dat"
    bounded.write_bytes(b"exact plate")
    key=f"transition-mask:{tr.VLOG_MASK_ID}"
    monkeypatch.setattr(local,"COMPONENTS",{tr.VLOG_MASK_ID:{key:("known.dat",sha256(b"exact plate").hexdigest())}})
    timeline=[{"nested":[{"id":tr.VLOG_MASK_ID,"enable":True}]}]
    original={"ordinary":Path("user-path")}
    result,evidence=local.bind_installed_assets(timeline,original,root=root,transition_profile=tr.OPTICAL_PROFILE)
    assert result[key]==bounded.resolve() and key not in original
    assert evidence[key]["status"]=="pinned-installed"
    override={**original,key:Path("explicit")}
    assert local.bind_installed_assets(timeline,override,root=root,transition_profile=tr.OPTICAL_PROFILE)==(override,{})
    assert local.bind_installed_assets(timeline,original,root=root)==(original,{})
    assert local.bind_installed_assets([{"id":tr.VLOG_MASK_ID,"enable":False}],original,root=root,
                                       transition_profile=tr.OPTICAL_PROFILE)==(original,{})
    bounded.write_bytes(b"wrong plate")
    result,evidence=local.bind_installed_assets(timeline,original,root=root,transition_profile=tr.OPTICAL_PROFILE)
    assert result==original and evidence[key]["status"]=="fingerprint-mismatch"
    monkeypatch.setattr(local,"COMPONENTS",{tr.VLOG_MASK_ID:{key:("../escape.dat",sha256(b"exact").hexdigest())}})
    (tmp_path/"escape.dat").write_bytes(b"exact")
    result,evidence=local.bind_installed_assets(timeline,original,root=root,transition_profile=tr.OPTICAL_PROFILE)
    assert result==original and evidence[key]["status"]=="unavailable-local-asset"


def test_sfx_requires_existing_decode_receipt(tmp_path,monkeypatch):
    path=tmp_path/"sound.dat"
    path.write_bytes(b"synthetic sound metadata")
    eid=tr.SFX_GLITCH_ID
    key=f"transition-audio:{eid}"
    receipt=f"transition-audio-decode:{eid}"
    monkeypatch.setattr(local,"COMPONENTS",{eid:{key:("sound.dat",pin(path)["sha256"])}})
    timeline=[{"id":eid}]
    assert local.bind_installed_assets(timeline,{},root=tmp_path,transition_profile=tr.OPTICAL_PROFILE)==({},{})
    result,evidence=local.bind_installed_assets(timeline,{receipt:"already supplied"},root=tmp_path,transition_profile=tr.OPTICAL_PROFILE)
    assert result[key]==path and evidence[key]["status"]=="pinned-installed"


def test_installed_root_compile_inventory(tmp_path):
    source,media=fixture(tmp_path)
    plan=importer_for(source).compile(source,media,installed_asset_root=tmp_path)
    assert plan.inventory["installed_asset_resolution"]=={}


def test_default_film_glow_leak_uses_installed_filter_80(tmp_path,monkeypatch):
    import numpy as np
    stacked=stacked_overlay_video(tmp_path)
    lut=tmp_path/"tiled.png"
    Image.fromarray(np.zeros((512,512,3),dtype=np.uint8)).save(lut)
    graph=tmp_path/"project.json"
    graph.write_text('{"nodes":[],"connections":[]}',encoding="utf-8")
    monkeypatch.setattr(fx,"GLOW_GRAPH_SHA",pin(graph)["sha256"])
    eid=fx.FILM_GLOW_ID
    info={"id":63533854,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1,"source":1,
          "res_sub_type":302,"res_type":3,"related_slug":"","smart_res_relative_path":"",
          "name":"Film_Glow_Leak","resourceRate":-1,"user_string":{}}
    blend={"id":34544702,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
           "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":"Allpurpose_BlendMode","resourceRate":-1}
    aux=[{**blend,"id":59474354,"sale_mode":1,"name":"AR_Lut_Color_Filter"},blend,
         {**blend,"id":61420282,"sale_mode":1,"source":5,"resourceState":0,"name":"Resolution_Adaptation","user_string":{}}]
    e=zoom_family_effect(eid,info["name"],[],info,b"{B778FF5D-4599-4bdf-8D39-1BC4B0743753}",b"Film Glow Leak")
    raw=json.dumps(aux).encode()
    e["userData"].append({"key":2002,"size":len(raw),"data":base64.b64encode(raw).decode()})
    assets={f"effect-graph:{eid}":graph,f"effect-overlay:{eid}:color":stacked,f"effect-lut:{eid}":lut}
    result=fx.effect_candidate(e,(32,32),profile=fx.ASSET_PROFILE,assets=assets)
    assert result["native"]["stages"][1]["optic_mix"]==.8
    e["paramList"]=[{"name":"Filter","fxParam":{"paramType":5,"unValue":40}}]
    with pytest.raises(ValueError,match="composite resource"):
        fx.effect_candidate(e,(32,32),profile=fx.ASSET_PROFILE,assets=assets)
