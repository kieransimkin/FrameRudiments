"""Real CPU flow correspondence and native source interpolation contracts."""
from fractions import Fraction
from PIL import Image,ImageDraw
import numpy as np
import pytest

from framerudiments.structure_morph import StructureMorph,structure_morph


def landmarks():
    first=Image.new("RGBA",(160,96),"#17233b")
    last=first.copy()
    for im,x,y in ((first,40,32),(last,60,40)):
        d=ImageDraw.Draw(im)
        d.ellipse((x-10,y-10,x+10,y+10),fill="#ffff00")
        d.line((x-4,y,x+4,y),fill="#ffffff",width=2)
    for im,x,y in ((first,115,60),(last,100,52)):
        d=ImageDraw.Draw(im)
        d.rectangle((x-8,y-8,x+8,y+8),fill="#00ffff")
        d.line((x,y-7,x,y+7),fill="#ffffff",width=2)
    return first,last


def landmark_measure(image):
    arr=np.asarray(image)
    yellow=(arr[...,0]>180)&(arr[...,1]>180)&(arr[...,2]<100)
    cyan=(arr[...,0]<100)&(arr[...,1]>180)&(arr[...,2]>180)
    result={}
    for name,mask in (("yellow",yellow),("cyan",cyan)):
        y,x=np.where(mask)
        result[name]={"pixels":int(len(x)),"centre":[float(x.mean()),float(y.mean())] if len(x) else None}
    return result


def test_structure_morph_measured_independent_correspondence():
    import cv2  # noqa: F401 - real dependency, not mocked
    from framerudiments.effect_graph import EffectGraph
    a,b=landmarks()
    plan=StructureMorph(a,b)
    try:
        assert plan.report()["max_a_displacement_analysis_px"]>10
        with plan.render(.5) as mid,Image.blend(a,b,.5) as dissolve:
            measure=landmark_measure(mid)
            baseline=landmark_measure(dissolve)
            assert measure["yellow"]["pixels"]>180 and measure["cyan"]["pixels"]>140
            assert measure["yellow"]["pixels"]>baseline["yellow"]["pixels"]*2
            assert measure["cyan"]["pixels"]>baseline["cyan"]["pixels"]*2
            assert measure["yellow"]["centre"]==pytest.approx([50,36],abs=3)
            assert measure["cyan"]["centre"]==pytest.approx([107.5,56],abs=3)
            with plan.render(.5) as same:
                assert mid.tobytes()==same.tobytes()
            graph=EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
                {"id":"out","type":"transition","inputs":["a","b"],"transition_style":"structure_morph","progress":.5}],"output":"out"})
            with graph.render({"a":a,"b":b}) as actual:
                assert actual.tobytes()==mid.tobytes()
            from framerudiments.source_dissolves import SourceDissolves
            with SourceDissolves.blend(a,b,Fraction(1,2),"structure_morph") as native:
                assert native.tobytes()==mid.tobytes()
    finally:
        plan.close()
    with structure_morph(a,b,0) as first,structure_morph(a,b,1) as last:
        assert first.tobytes()==a.tobytes() and last.tobytes()==b.tobytes()


def test_structure_morph_transparency_and_cut_guard():
    with Image.new("RGBA",(32,32),(255,0,0,128)) as a,Image.new("RGBA",(32,32)) as b:
        plan=StructureMorph(a,b)
        try:
            assert plan.report()["method"]=="coverage-morph-no-corresponding-surface"
            with plan.render(.5) as out:
                assert 0<out.getpixel((16,16))[3]<128
                assert out.getpixel((0,0))[3]==0
        finally:
            plan.close()
    with Image.new("RGBA",(32,32),"red") as a,Image.new("RGBA",(32,32),"green") as b:
        plan=StructureMorph(a,b,align_coverage=False,scene_cut_guard=True)
        try:
            assert plan.report()["method"]=="scene-cut-nearest-source-frame"
            with plan.render(.25) as first,plan.render(.75) as last:
                assert first.tobytes()==a.tobytes() and last.tobytes()==b.tobytes()
        finally:
            plan.close()


@pytest.mark.parametrize("case",["mismatch","slow","fast","same","explicit-floor","explicit-blend"])
def test_native_video_auto_flow_exact_source_clock(tmp_path,case):
    import subprocess
    import wave
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from test_native_timeline_group import native_document,asset
    ffmpeg,_=binaries()
    a,b=landmarks()
    fps=10 if case in ("mismatch","explicit-floor","explicit-blend") else 25
    source=tmp_path/"moving.mkv"
    with a.convert("RGB") as first,b.convert("RGB") as last:
        # Keep a third frame to bound interpolation safely at the trim end.
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","160x96",
                        "-r",str(fps),"-i","pipe:0","-c:v","ffv1","-threads","1",str(source)],
                       input=first.tobytes()+last.tobytes()*2,check=True,timeout=30)
    doc=native_document(tmp_path)
    doc.update(width=160,height=96)
    duration_ms=80
    source_end=80 if fps==25 else 80
    if case=="slow":
        source_end=40*2
        duration_ms=160
    elif case=="fast":
        source_end=120
    if case=="mismatch" or case.startswith("explicit"):
        duration_ms=200
        source_end=200
    samples=duration_ms*48
    with wave.open(str(doc["audio"]["source"]["path"]),"wb") as stream:
        stream.setparams((1,2,48000,0,"NONE","not compressed"))
        stream.writeframes(bytes(samples*2))
    doc["audio"].update(source=asset(doc["audio"]["source"]["path"]),end_sample=samples)
    layer={"id":"moving","type":"video-clip","asset":asset(source),"ticks_per_second":1000,
           "timeline_start":0,"timeline_end":duration_ms,"source_in":0,"source_out":source_end}
    if case in ("slow","fast"):
        layer["retime"]={"mode":"affine-forward","source_start":"0","source_end":str(Fraction(source_end,1000))}
    if case.startswith("explicit"):
        layer["frame_interpolation"]="floor" if case=="explicit-floor" else "linear-blend"
    doc["layers"]=[layer]
    expected={"same":"floor","explicit-floor":"floor","explicit-blend":"linear-blend"}.get(case,"optical-flow")
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        native=comp.layers[0]
        assert native.frame_interpolation==expected
        for n in (1,0,1):
            with comp.frame(n)[0] as image:
                report=comp.frame_reports()["moving"]
                if n==1 and expected=="optical-flow":
                    assert report["frame_interpolation"]["correspondence"]["method"]=="bidirectional-dis-checked-flow"
                    assert report["frame_interpolation"]["weight"]==("2/5" if case=="mismatch" else "1/2")
                    if case!="fast":
                        measure=landmark_measure(image)
                        assert measure["yellow"]["pixels"]>120
    finally:
        comp.close()


def test_compound_retime_propagates_optical_flow_default(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from test_native_timeline_group import native_document,asset,group
    ffmpeg,_=binaries()
    a,b=landmarks()
    source=tmp_path/"compound-source.mkv"
    with a.convert("RGB") as first,b.convert("RGB") as last:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","160x96","-r","25",
                        "-i","pipe:0","-c:v","ffv1","-threads","1",str(source)],
                       input=first.tobytes()+last.tobytes()*2,check=True,timeout=30)
    doc=native_document(tmp_path)
    doc.update(width=160,height=96)
    clip={"id":"child","type":"video-clip","asset":asset(source),"ticks_per_second":1000,
          "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80}
    doc["layers"]=[group([clip],timeline_start=0,timeline_end=80,source_in=0,source_out=40,
                         source_size=[160,96],retime={"mode":"affine-forward","source_start":"0","source_end":"1/25"})]
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(1)[0] as result:
            report=comp.frame_reports()["compound"]["children"]["child"]["frame_interpolation"]
            assert report["mode"]=="optical-flow" and report["weight"]=="1/2"
            assert landmark_measure(result)["yellow"]["pixels"]>180
    finally:
        comp.close()


def test_unrelated_opaque_structures_use_bounded_transport():
    from framerudiments.structure_matching import structure_transport,handoff_weight
    import cv2
    a=Image.new("RGBA",(240,180),"#061526")
    b=Image.new("RGBA",(240,180),"#363014")
    d,e=ImageDraw.Draw(a),ImageDraw.Draw(b)
    rng=np.random.default_rng(150)
    for _ in range(50):
        x,y=rng.integers(0,240),rng.integers(0,180)
        d.line((x,y,x+int(rng.integers(7,70)),y+int(rng.integers(5,20))),
               fill=tuple(int(z) for z in rng.integers(40,240,3))+(255,),width=5)
    for _ in range(28):
        x,y=rng.integers(40,210),rng.integers(20,165)
        r=int(rng.integers(6,25))
        e.ellipse((x-r,y-r,x+r,y+r),fill=tuple(int(z) for z in rng.integers(40,240,3))+(255,))
    plan=StructureMorph(a,b)
    try:
        report=plan.report()
        assert report["method"]=="coarse-structure-transport"
        assert report["local_flow_valid_fraction"]<.20
        assert report["structure_matching"]["grid"]==[12,9]
        assert report["structure_matching"]["marginal_error"]<1e-4
        assert report["structure_matching"]["handoff"]=="coarse-registered-structure-clock"
        assert report["structure_matching"]["midpoint_blended_fraction"]<.55
        clocks=plan.handoff_clock
        before=handoff_weight(clocks,0)
        assert not before.any()
        for progress in np.linspace(.01,1,100):
            current=handoff_weight(clocks,progress)
            assert np.all(current>=before)
            before=current
        assert np.all(before==1)
        for field in (plan.field_a,plan.field_b):
            assert np.linalg.norm(field,axis=2).max()>4
            assert not field[[0,-1]].any() and not field[:,[0,-1]].any()
            gy,gx=np.gradient(field,axis=(0,1))
            assert np.sqrt(np.sum(gx**2+gy**2,axis=2)).max()<=.701
        with plan.render(.5) as mid, Image.blend(a,b,.5) as dissolve:
            assert mid.getchannel("A").getextrema()==(255,255)
            assert np.abs(np.asarray(mid,dtype=int)-np.asarray(dissolve,dtype=int)).mean()>2
            with plan.render(.5) as again:
                assert mid.tobytes()==again.tobytes()
        with plan.render(0) as first,plan.render(1) as last:
            assert first.tobytes()==a.tobytes() and last.tobytes()==b.tobytes()
    finally:
        plan.close()
    # Never apply artistic correspondence to frame-rate conversion.
    video=StructureMorph(a,b,align_coverage=False,scene_cut_guard=True)
    try:
        assert video.report()["method"]!="coarse-structure-transport"
    finally:
        video.close()
    assert structure_transport(cv2,np.zeros((32,32),np.uint8),np.ones((32,32),np.uint8)) is None
