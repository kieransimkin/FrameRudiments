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


@pytest.mark.parametrize("change",[{"source_out":90},{"source_size":[9999,32]},{"blend_mode":"unknown"},
                                  {"source_duration_ticks":40}])
def test_invalid_group_contract(tmp_path,change):
    doc=native_document(tmp_path)
    doc["layers"]=[group([still(tmp_path,"r","red",0,80)],**change)]
    with pytest.raises(ValueError):
        Compositor(Project(doc,tmp_path),layer_cache=False)


@pytest.mark.parametrize("layer_cache",[False,None])
def test_native_group_shared_backdrop_blend(tmp_path,layer_cache):
    doc=native_document(tmp_path)
    doc["background"]={"colour":"#808080"}
    doc["layers"]=[group([still(tmp_path,"r","red",0,80)],blend_mode="multiply")]
    comp=Compositor(Project(doc,tmp_path),layer_cache=layer_cache)
    try:
        for frame,expected in ((1,(128,0,0)),(0,(128,128,128)),(1,(128,0,0))):
            with comp.frame(frame)[0] as image:
                assert image.getpixel((16,16))[:3]==expected
    finally:
        comp.close()



@pytest.mark.parametrize("with_fill",[False,True])
def test_nested_video_uses_fractional_source_clock(tmp_path,with_fill):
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
    if with_fill:
        child.update(geometry={"scale":[.5,.5]},canvas_fill={"mode":"source-blur","radius":4,"matte":"#000000"})
    doc["layers"]=[group([child],source_in=70,source_out=130,source_duration_ticks=200)]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((16,16))[:3]==(0,255,0)
            if with_fill:
                assert image.getpixel((0,0))[:3]==(0,255,0)
                assert comp.frame_reports()["compound"]["children"]["video"]["canvas_fill"]["radius"]==4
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

@pytest.mark.parametrize("kind",["image","compound"])
def test_native_source_blur_fill_before_opacity(tmp_path,kind):
    doc=native_document(tmp_path)
    doc["background"]["colour"]="#ffffff"
    fill={"mode":"source-blur","radius":4,"matte":"#000000"}
    child=still(tmp_path,"red","red",0,80)
    geometry={"scale":[.5,.5],"opacity":.5}
    if kind=="compound":
        layer=group([child],canvas_fill=fill,geometry=geometry)
    else:
        layer={**child,"canvas_fill":fill,"geometry":geometry}
    doc["layers"]=[layer]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            for xy in ((0,0),(16,16),(31,31)):
                r,g,b=image.getpixel(xy)[:3]
                assert r==255 and 127<=g<=128 and g==b
            assert comp.frame_reports()[layer["id"]]["canvas_fill"]==fill
    finally:
        comp.close()


def test_native_blur_preserves_sharp_foreground_and_blurs_background():
    from framerudiments.clip_canvas_fill import ClipCanvasFill
    from framerudiments.video_clip import VideoPlacement
    with Image.new("RGBA",(32,32),"red") as source:
        source.paste("blue",(16,0,32,32))
        placement=VideoPlacement.from_spec({"scale":[.5,.5]},source.size,(32,32))
        fill=ClipCanvasFill({"mode":"source-blur","radius":5,"matte":"#000000"},source.size,(32,32))
        result,origin=fill.sample(placement,source)
        with result:
            assert origin==(0,0)
            assert result.getpixel((10,16))[:3]==(255,0,0)
            assert result.getpixel((21,16))[:3]==(0,0,255)
            # Native affine resampling is allowed at the foreground edge,
            # but adding the blur must not alter that sharp sampled tile.
            foreground,offset=placement.sample(source,(32,32))
            with foreground:
                for x in (15,16):
                    assert result.getpixel((x,16))==foreground.getpixel((x-offset[0],16-offset[1]))
            r,g,b,a=result.getpixel((15,0))
            assert 0<r<255 and g==0 and 0<b<255 and a==255


@pytest.mark.parametrize("fill",["#ffffff80",{"mode":"source-blur","radius":129,"matte":"#000000"},
    {"mode":"source-blur","radius":True,"matte":"#000000"},{"mode":"source-blur","radius":3},
    {"mode":"source-blur","radius":3,"matte":"#ffffff80"}])
def test_invalid_native_canvas_fill(fill):
    from framerudiments.clip_canvas_fill import ClipCanvasFill
    with pytest.raises(ValueError):
        ClipCanvasFill(fill,(32,32),(32,32))

def subtitle_font():
    from pathlib import Path
    import os
    paths=[Path(os.environ["FRAMERUDIMENTS_TEST_FONT"])] if "FRAMERUDIMENTS_TEST_FONT" in os.environ else [
        Path("C:/Windows/Fonts/arial.ttf"),Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
    font=next((p for p in paths if p.is_file()),None)
    if font is None:
        pytest.skip("Installed TTF required")
    return font


def subtitle_style(font,colour):
    return {"box":[0,0,32,32],"font_size":12,"stroke":0,"colour":colour,"font":asset(font)}


@pytest.mark.parametrize("nested",[False,True])
@pytest.mark.parametrize("cache",[False,None])
def test_timed_subtitle_exact_source_clock_reuses_lyric_renderer(tmp_path,nested,cache):
    font=subtitle_font()
    doc=native_document(tmp_path)
    layer={"id":"subtitles","type":"timed-subtitles","ticks_per_second":1000,
           "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
           "styles":{"white":subtitle_style(font,"#ffffff"),"yellow":subtitle_style(font,"#ffff00")},
           "cues":[{"start":0,"end":40,"layer":0,"style":"white","text":"X"},
                   {"start":40,"end":45,"layer":0,"style":"white","text":"Y"},
                   {"start":45,"end":46,"layer":1,"style":"yellow","text":"X"}]}
    doc["layers"]=[group([layer])] if nested else [layer]
    comp=Compositor(Project(doc,tmp_path),layer_cache=cache)
    try:
        for n in (1,0,1):
            with comp.frame(n)[0] as image:
                if nested:
                    if n==0:
                        assert not image.convert("RGB").getbbox()
                        assert "compound" not in comp.frame_reports()
                        continue
                    report=comp.frame_reports()["compound"]["children"]["subtitles"]
                    assert report["source_time"]=="9/200"
                    assert [c["index"] for c in report["active_cues"]]==[2]
                    assert any(image.getpixel((x,y))[0]>0 and image.getpixel((x,y))[1]>0
                               and image.getpixel((x,y))[2]==0 for x in range(32) for y in range(32))
                else:
                    report=comp.frame_reports()["subtitles"]
                    assert report["source_time"]==("1/25" if n else "0")
                    assert [c["index"] for c in report["active_cues"]]==([1] if n else [0])
                    assert image.convert("RGB").getbbox()
    finally:
        comp.close()


@pytest.mark.parametrize("cache_hit",[False,True])
def test_subtitle_font_mutation_blocks_even_cached_draw(tmp_path,monkeypatch,cache_hit):
    import shutil
    font=tmp_path/"font.ttf"
    shutil.copyfile(subtitle_font(),font)
    doc=native_document(tmp_path)
    doc["layers"]=[{"id":"subtitle","type":"timed-subtitles","ticks_per_second":1000,
        "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
        "styles":{"plain":subtitle_style(font,"white")},
        "cues":[{"start":0,"end":80,"layer":0,"style":"plain","text":"X"}]}]
    comp=Compositor(Project(doc,tmp_path))
    try:
        if cache_hit:
            with comp.frame(0)[0]:
                pass
            # Windows FreeType holds the opened font file against writes.
            # Simulate a changed stat identity to exercise cached-draw admission.
            from framerudiments import timed_subtitles
            original_identity=timed_subtitles._identity
            monkeypatch.setattr(timed_subtitles,"_identity",lambda path:(*original_identity(path)[:-1],-1))
        else:
            # Before the first draw the font has not been opened by FreeType.
            with font.open("ab") as f:
                f.write(b"test")
        with pytest.raises(ValueError,match="font changed"):
            comp.frame(0)
    finally:
        with pytest.raises(ValueError,match="font changed"):
            comp.close()

@pytest.mark.parametrize("cache",[False,None])
def test_adjustment_clip_exact_hour_clock_and_paint_order(tmp_path,cache):
    doc=native_document(tmp_path)
    bottom=still(tmp_path,"bottom","red",0,80)
    top=still(tmp_path,"top","blue",0,80)
    top["geometry"]={"scale":[.25,.25]}
    adjustment={"id":"adjust","type":"adjustment-clip","ticks_per_second":1000,
        "timeline_start":10,"timeline_end":70,"source_in":3600000,"source_out":3600060,
        "clip_optics":[{"optic":"hue_shift","optic_hue_turns":0,
            "animation":{"clock":"source","channels":{"optic_hue_turns":{"keys":[
                {"time":"3600","value":"0"},{"time":"360003/100","value":"1/2"}]}}}}]}
    doc["layers"]=[bottom,adjustment,top]
    comp=Compositor(Project(doc,tmp_path),layer_cache=cache)
    try:
        for n in (1,0,1):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==(0,0,255)
                assert image.getpixel((0,0))[:3]==((0,252,255) if n else (255,0,0))
                if n:
                    report=comp.frame_reports()["adjust"]
                    assert report["source_time"]=="360003/100"
                    assert report["clip_optics_times"]==["360003/100"]
                else:
                    assert "adjust" not in comp.frame_reports()
    finally:
        comp.close()


def test_nested_adjustment_replaces_transparent_backdrop_not_alpha_over(tmp_path):
    doc=native_document(tmp_path)
    child=still(tmp_path,"semi",(255,0,0,128),0,80)
    adjust={"id":"adjust","type":"adjustment-clip","ticks_per_second":1000,
        "timeline_start":0,"timeline_end":80,"source_in":3600000,"source_out":3600080,
        "clip_optics":[{"optic":"hue_shift","animation":{"clock":"source","channels":{"optic_hue_turns":{
            "keys":[{"time":"3600","value":"0"},{"time":"720009/200","value":"1/2"}]}}}}]}
    doc["layers"]=[group([child,adjust])]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            r,g,b=image.getpixel((16,16))[:3]
            assert r==0 and 125<=g<=128 and b==128
            report=comp.frame_reports()["compound"]["children"]["adjust"]
            assert report["source_time"]=="720009/200"
    finally:
        comp.close()


def test_adjustment_partial_opacity_preserves_associated_alpha(tmp_path):
    from framerudiments.adjustment_clip import AdjustmentClipLayer
    from types import SimpleNamespace
    project=Project(native_document(tmp_path),tmp_path)
    cfg={"id":"adjust","type":"adjustment-clip","ticks_per_second":1000,
         "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
         "clip_optics":[{"optic":"hue_shift","optic_hue_turns":.5}],"opacity":.5}
    with Image.new("RGBA",(32,32),(255,0,0,128)) as image:
        layer=AdjustmentClipLayer(project,cfg)
        layer.draw(image,SimpleNamespace(frame=0))
        r,g,b,a=image.getpixel((16,16))
        assert a==128 and all(124<=v<=129 for v in (r,g,b))
        layer.close()
    with Image.new("RGBA",(32,32),(255,0,0,128)) as image:
        layer=AdjustmentClipLayer(project,{**cfg,"opacity":0})
        before=image.tobytes()
        assert layer.draw(image,SimpleNamespace(frame=0)) is None
        assert image.tobytes()==before
        layer.close()

def test_native_affine_clock_separates_media_and_output_animation_time():
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.video_clip import ClipClock
    from framerudiments.keyframes import clip_animation_time
    clock=ClipClock(1000,100,200,0,100,retime={"mode":"affine-forward","source_start":"1/10","source_end":"3/10"})
    source=clock.source_time_at(Fraction(7,50))
    assert source==Fraction(9,50) and clock.rate==2
    assert clip_animation_time("source",clock,source,SimpleNamespace())==Fraction(9,50)
    assert clip_animation_time("clip",clock,source,SimpleNamespace())==Fraction(1,25)
    assert clip_animation_time("timeline",clock,source,SimpleNamespace())==Fraction(7,50)
    assert clock.source_time_at(Fraction(1,5)) is None
    with pytest.raises(ValueError):
        ClipClock(1000,100,200,0,150)


@pytest.mark.parametrize("nested",[False,True])
def test_native_affine_video_floor_pts_and_seek(tmp_path,nested):
    import subprocess
    from framerudiments.encoding import binaries
    try:
        ffmpeg,_=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    doc=native_document(tmp_path)
    path=tmp_path/"retime.mkv"
    with Image.new("RGB",(32,32),"red") as a,Image.new("RGB",(32,32),(0,255,0)) as b,Image.new("RGB",(32,32),"blue") as c:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
            "-r","10","-i","pipe:0","-c:v","ffv1","-threads","1",str(path)],
            input=a.tobytes()+b.tobytes()+c.tobytes(),check=True,timeout=30)
    child={"id":"retimed","type":"video-clip","asset":asset(path),"ticks_per_second":1000,
           "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
           "retime":{"mode":"affine-forward","source_start":"0","source_end":"6/25"}}
    doc["layers"]=[group([child])] if nested else [child]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        for n in (1,0,1):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==((0,255,0) if n else ((0,0,0) if nested else (255,0,0)))
                if n:
                    report=comp.frame_reports()["compound"]["children"]["retimed"] if nested else comp.frame_reports()["retimed"]
                    assert report["source_time"]==("27/200" if nested else "3/25")
                    assert report["source_frame"]==1
    finally:
        comp.close()

def test_reverse_clock_preserves_exact_boundary_side_and_hold():
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.video_clip import ClipClock
    from framerudiments.keyframes import ExactEnvelope,clip_animation_side,clip_animation_time
    clock=ClipClock(1000,0,80,0,80,retime={"mode":"affine-reverse","source_start":"1/10","source_end":"3/10"})
    assert clock.rate==Fraction(-5,2)
    assert clock.source_time_at(Fraction(0))==Fraction(3,10)
    assert clock.source_side()=="left"
    assert clock.source_side("left")=="right"
    assert clock.source_time_at(Fraction(2,25),side="left")==Fraction(1,10)
    assert clock.source_time_at(Fraction(2,25)) is None
    assert clock.source_time_at(Fraction(0),side="left") is None
    env=ExactEnvelope.from_spec({"keys":[{"time":"1/10","value":"0","ease":"hold"},
                                        {"time":"1/5","value":"1"}]},minimum=0,maximum=1)
    time=clock.source_time_at(Fraction(1,25))
    ctx=SimpleNamespace()
    assert time==Fraction(1,5)
    assert clip_animation_time("clip",clock,time,ctx)==Fraction(1,25)
    assert env.sample(time,side=clip_animation_side("source",clock,ctx))==0
    assert env.sample(time)==1


@pytest.mark.parametrize("cache",[False,None])
def test_reversed_group_inward_child_boundary(tmp_path,cache):
    doc=native_document(tmp_path)
    doc["layers"]=[group([still(tmp_path,"red","red",0,40),still(tmp_path,"blue","blue",40,80)],
        timeline_start=0,timeline_end=80,source_in=0,source_out=80,
        retime={"mode":"affine-reverse","source_start":"0","source_end":"2/25"})]
    comp=Compositor(Project(doc,tmp_path),layer_cache=cache)
    try:
        for n,expected in ((0,(0,0,255)),(1,(255,0,0)),(0,(0,0,255))):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==expected
                report=comp.frame_reports()["compound"]
                assert report["source_side"]=="left"
                assert list(report["children"])==(["blue"] if n==0 else ["red"])
    finally:
        comp.close()


def test_reverse_video_uses_left_limit_at_pts_and_exclusive_end(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    try:
        ffmpeg,_=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    doc=native_document(tmp_path)
    path=tmp_path/"reverse.mov"
    with Image.new("RGB",(32,32),"red") as a,Image.new("RGB",(32,32),(0,255,0)) as b,Image.new("RGB",(32,32),"blue") as c:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
            "-r","10","-i","pipe:0","-c:v","png","-threads","1",str(path)],
            input=a.tobytes()+b.tobytes()+c.tobytes(),check=True,timeout=30)
    doc["layers"]=[{"id":"reverse","type":"video-clip","asset":asset(path),"ticks_per_second":1000,
        "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
        "retime":{"mode":"affine-reverse","source_start":"1/10","source_end":"3/10"}}]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        for n,expected in ((0,(0,0,255)),(1,(0,255,0)),(0,(0,0,255))):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==expected
                report=comp.frame_reports()["reverse"]
                assert report["source_time"]==("3/10" if not n else "1/5")
                assert report["source_frame"]==(2 if not n else 1)
                assert report["source_side"]=="left"
    finally:
        comp.close()


def test_reversed_group_timed_subtitle_left_boundary(tmp_path):
    doc=native_document(tmp_path)
    layer={"id":"subtitles","type":"timed-subtitles","ticks_per_second":1000,
           "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
           "styles":{"plain":subtitle_style(subtitle_font(),"white")},
           "cues":[{"start":0,"end":40,"layer":0,"style":"plain","text":"X"},
                   {"start":40,"end":80,"layer":0,"style":"plain","text":"Y"}]}
    doc["layers"]=[group([layer],timeline_start=0,timeline_end=80,source_in=0,source_out=80,
        retime={"mode":"affine-reverse","source_start":"0","source_end":"2/25"})]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0]:
                report=comp.frame_reports()["compound"]["children"]["subtitles"]
                assert report["source_side"]=="left"
                assert report["active_cues"][0]["index"]==1-n
    finally:
        comp.close()


def test_timed_subtitle_unit_animation_is_native_and_seekable(tmp_path):
    font=subtitle_font()
    doc=native_document(tmp_path)
    style=subtitle_style(font,"white")
    style["unit_animation"]={"clock":"cue_seconds","duration":"2/25","scene":"in","stagger":.8,"opacity":0}
    doc["layers"]=[{"id":"subtitle","type":"timed-subtitles","ticks_per_second":1000,
        "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80,
        "styles":{"plain":style},"cues":[{"start":0,"end":80,"layer":0,"style":"plain","text":"AB"}]}]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(0)[0] as im:
            assert not im.convert("RGB").getbbox()
        with comp.frame(1)[0] as im:
            assert im.convert("RGB").getbbox()
            expected=im.tobytes()
        report=comp.frame_reports()["subtitle"]["active_cues"][0]["unit_animation"]
        assert report["progress"]==.5
        with comp.frame(1)[0] as im:
            assert im.tobytes()==expected
    finally:
        comp.close()
