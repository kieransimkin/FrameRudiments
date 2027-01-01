import wave

import pytest
from PIL import Image
from framerudiments.project import Project
from framerudiments.compositor import Compositor
from framerudiments.io import sha256


def asset(path):
    return {"path":str(path),"sha256":sha256(path)}


def native_document(tmp_path):
    sound=tmp_path/"silence.wav"
    with wave.open(str(sound),"wb") as f:
        f.setparams((1,2,48000,0,"NONE","not compressed"))
        f.writeframes(bytes(2*3840))
    return {"schema":"framerudiments.project.v1","purpose":"visualiser","width":32,"height":32,
            "fps":25,"fps_reason":"synthetic group fixture",
            "audio":{"source":asset(sound),"sample_rate":48000,"end_sample":3840,"fade_seconds":0},
            "clock":{"bpm":60,"status":"synthetic","authority":"test grid"},
            "render_quality":{"enabled":False},"background":{"colour":"#000000"},"layers":[]}


def still(tmp_path,ident,colour,begin,end):
    img=tmp_path/f"{ident}.png"
    Image.new("RGBA",(32,32),colour).save(img)
    return {"id":ident,"type":"image-clip","asset":asset(img),"ticks_per_second":1000,
            "timeline_start":begin,"timeline_end":end,"source_in":0,"source_out":end-begin}


def group(layers,**overrides):
    return {"id":"compound","type":"timeline-group","ticks_per_second":1000,
            "timeline_start":10,"timeline_end":70,"source_in":15,"source_out":75,
            "source_duration_ticks":80,"source_size":[32,32],"layers":layers,**overrides}


def test_nested_fractional_source_position_no_frame_rounding(tmp_path):
    doc=native_document(tmp_path)
    doc["layers"]=[group([still(tmp_path,"red","red",0,45),still(tmp_path,"blue","blue",45,80)])]
    project=Project(doc,tmp_path)
    comp=Compositor(project,layer_cache=False)
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((16,16))[:3]==(0,0,0)
        for frame in (1,0,1):
            with comp.frame(frame)[0] as image:
                if frame==1:
                    assert image.getpixel((16,16))[:3]==(0,0,255)
                    report=comp.frame_reports()["compound"]
                    assert report["source_time"]=="9/200"
                    assert report["source_frame_position"]=="9/8"
                    assert report["children"]["blue"]["source_time"]=="0"
                    assert "red" not in report["children"]
                else:
                    assert image.getpixel((16,16))[:3]==(0,0,0)
                    assert "compound" not in comp.frame_reports()
    finally:
        comp.close()


def test_nested_group_opacity_after_child_composition(tmp_path):
    doc=native_document(tmp_path)
    inner=group([still(tmp_path,"a","red",0,80),still(tmp_path,"b","blue",0,80)],
                id="inner",timeline_start=0,timeline_end=80,source_in=0,source_out=80)
    doc["layers"]=[group([inner],geometry={"opacity":.5})]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((16,16))[:3] in ((0,0,127),(0,0,128))
            assert comp.frame_reports()["compound"]["children"]["inner"]["source_time"]=="9/200"
    finally:
        comp.close()


@pytest.mark.parametrize("change",[{"source_out":90},{"source_size":[9999,32]},{"blend_mode":"multiply"},
                                  {"source_duration_ticks":40}])
def test_invalid_group_contract(tmp_path,change):
    doc=native_document(tmp_path)
    doc["layers"]=[group([still(tmp_path,"r","red",0,80)],**change)]
    with pytest.raises(ValueError):
        Compositor(Project(doc,tmp_path),layer_cache=False)



def test_nested_video_uses_fractional_source_clock(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    try:
        ffmpeg,_=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    doc=native_document(tmp_path)
    path=tmp_path/"two.mkv"
    with Image.new("RGB",(32,32),"red") as a,Image.new("RGB",(32,32),(0,255,0)) as b:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
            "-r","10","-i","pipe:0","-c:v","ffv1","-threads","1",str(path)],
            input=a.tobytes()+b.tobytes()*2,check=True,timeout=30)
    child={"id":"video","type":"video-clip","asset":asset(path),"ticks_per_second":1000,
           "timeline_start":0,"timeline_end":200,"source_in":0,"source_out":200}
    doc["layers"]=[group([child],source_in=70,source_out=130,source_duration_ticks=200)]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((16,16))[:3]==(0,255,0)
            report=comp.frame_reports()["compound"]["children"]["video"]
            assert report["source_time"]=="1/10"
            assert report["source_frame"]==1
    finally:
        comp.close()


def test_group_matte_is_applied_after_child_composition(tmp_path):
    doc=native_document(tmp_path)
    doc["background"]["colour"]="#ffffff"
    doc["layers"]=[group([still(tmp_path,"red","red",0,80),still(tmp_path,"green","#00ff00",0,80)],
                         chroma_key={"key_color":"#00ff00","tolerance":0,"softness":0})]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((16,16))[:3]==(255,255,255)
            assert comp.frame_reports()["compound"]["source_chroma_key"]["key_color"]=="#00ff00"
    finally:
        comp.close()


def test_group_source_grade_animation_before_parent_opacity(tmp_path):
    doc=native_document(tmp_path)
    doc["layers"]=[group([still(tmp_path,"grey",(100,100,100,255),0,80)],
        geometry={"opacity":.5},color_animation={"clock":"source","channels":{"brightness":{
            "keys":[{"time":"3/200","value":"0"},{"time":"9/200","value":"1/2"}]}}})]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        for frame in (1,0,1):
            with comp.frame(frame)[0] as image:
                assert image.getpixel((16,16))[:3]==((89,89,89) if frame else (0,0,0))
                if frame:
                    report=comp.frame_reports()["compound"]
                    assert report["color_animation_time"]=="9/200"
                    assert report["source_color_correction"]=={"brightness":.5}
    finally:
        comp.close()
