import json
from hashlib import sha256
import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers import filmora_downloaded_sequence as seq
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph


def row(tmp_path,identity,directory):
    recipe=seq.inspect_sequence(directory,identity)
    assert recipe is not None
    return annotate_native_comparisons({"entries":[{
        "key":"fixture","resource_type":identity[0],"resource_id":identity[1],"slug":identity[2],
        "kind":"fixture","availability":"downloaded-payload","local_package":"pkg",
        "download_sequence_recipe":{**recipe,"data_directory":"Data"}
    }]})


def test_pinned_pose_selected_first_cycle(tmp_path):
    d=tmp_path/"pkg"/"Data"
    d.mkdir(parents=True)
    (d/"filter.xml").write_text(f"<Filter><GUID>{seq.GUID}</GUID><Name>{seq.TITLE}</Name><Transition>0</Transition><GPUFilter><ConfigFile>{seq.TITLE}.conf</ConfigFile></GPUFilter></Filter>")
    (d/"data.xml").write_text('<TimeLine><Properties><Property key="Render.RangeFrameNumber" value="Start:0, End:124"/><Property key="Render.Framerate" value="[25, 1]: 25.0000000 "/></Properties></TimeLine>')
    fields=[{"NAME":k,"TYPE":"float","DEFAULT":25 if k=="frame_rate" else .5 if k in seq.POSE else 0,"MIN":-1,"MAX":360} for k in sorted(seq.PARAMS)]
    conf=d/(seq.TITLE+".conf")
    conf.write_text(json.dumps({"GUID":"time-"+seq.GUID,"NAME":seq.TITLE,"TEXTURES":[{"TYPE":"image","FILE":"Music Player 05[125].png"}],"PARAMS":fields}))
    for i in range(250):
        a=Image.new("RGBA",(24,16))
        ImageDraw.Draw(a).rectangle((4,3,19,12),fill=(i,255-i,40,255))
        a.save(d/f"Music player 05{i:04}.png")
    report=row(tmp_path,seq.PLAYER,d)
    a=Image.new("RGBA",(64,48),(10,20,30,173))
    def graph(p,controls=None):
        return catalog_preview_graph(report,"fixture",p,profile_root=tmp_path,visual_controls=controls)
    for p,n in [(0,0),(.5,62),(1,124)]:
        spec=graph(p)
        assert spec["nodes"][-1]["overlay_asset"]["path"].endswith(f"{n:04}.png")
        out=EffectGraph(spec).render({"a":a})
        assert out.tobytes()!=a.tobytes()
        assert out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
        assert out.getpixel((0,0))==a.getpixel((0,0))
    assert EffectGraph(graph(0,{"General_scale":0})).render({"a":a}).tobytes()==a.tobytes()
    with pytest.raises(ValueError,match="pose controls"):
        graph(.5,{"rect_width":.4})
    stale=graph(.5)
    Image.new("RGBA",(24,16)).save(d/"Music player 050062.png")
    with pytest.raises(ValueError,match="hash mismatch"):
        EffectGraph(stale)
    conf.write_bytes(conf.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        graph(.5)


@pytest.mark.parametrize("identity",list(seq.AI))
def test_external_boundary_and_morph(tmp_path,monkeypatch,identity):
    d=tmp_path/"pkg"/"Data"
    d.mkdir(parents=True)
    workflow,slots,_=seq.AI[identity]
    doc=[{"workflow_id":workflow,"required_image_count":len(slots),"params":[{"paraslist":[
        *[{"pramas_name":k,"params_limit_type":"image","user_change":True} for k in slots],
        {"pramas_name":"duration_string","params_limit_type":"string","user_change":False,"default":"5"}
    ]}]}]
    raw=json.dumps(doc).encode()
    (d/"config.json").write_bytes(raw)
    monkeypatch.setitem(seq.AI,identity,(workflow,slots,sha256(raw).hexdigest()))
    report=row(tmp_path,identity,d)
    if identity[0]==173:
        assert report["entries"][0]["native_status"]=="inventory-container"
        with pytest.raises(ValueError):
            catalog_preview_graph(report,"fixture",profile_root=tmp_path)
    else:
        a,b=Image.new("RGBA",(96,64),"navy"), Image.new("RGBA",(96,64),"teal")
        ImageDraw.Draw(a).rectangle((8,12,50,45),fill="yellow")
        ImageDraw.Draw(b).ellipse((36,12,88,58),fill="orange")
        for p in (0,.5,1):
            spec=catalog_preview_graph(report,"fixture",p,profile_root=tmp_path)
            output=EffectGraph(spec).render({"a":a,"b":b})
            assert output.size==a.size
            if p==0:
                assert output.tobytes()==a.tobytes()
            elif p==1:
                assert output.tobytes()==b.tobytes()
            else:
                assert output.tobytes() not in (a.tobytes(),b.tobytes())
