"""Render a silent, source-only, 60 fps native structure-morph CI comparison."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image,ImageDraw,ImageFont

from framerudiments.structure_morph import StructureMorph

FPS=60
BPM=120
FRAMES=121  # Four beats between the two exact endpoint frames.
SIZE=(800,272)


def sources():
    # Render actual antialiased source shapes above the output source size,
    # not a nearest-neighbour magnification of a pixel-art fixture.
    scale=4
    first=Image.new("RGBA",(160*scale,96*scale),"#17233b")
    last=first.copy()
    for im,x,y in ((first,40,32),(last,60,40)):
        d=ImageDraw.Draw(im)
        d.ellipse(tuple(v*scale for v in (x-10,y-10,x+10,y+10)),fill="#ffff00")
        d.line(tuple(v*scale for v in (x-4,y,x+4,y)),fill="#ffffff",width=2*scale)
    for im,x,y in ((first,115,60),(last,100,52)):
        d=ImageDraw.Draw(im)
        d.rectangle(tuple(v*scale for v in (x-8,y-8,x+8,y+8)),fill="#00ffff")
        d.line(tuple(v*scale for v in (x,y-7,x,y+7)),fill="#ffffff",width=2*scale)
    with first,last:
        return (first.resize((320,192),Image.Resampling.LANCZOS),
                last.resize((320,192),Image.Resampling.LANCZOS))


def unrelated_sources():
    # Deliberately distinct geometry: irregular line structure versus rounded
    # clusters. Native deterministic assets; no copied media or model downloads.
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
    return a,b


def measured(image):
    arr=np.asarray(image)
    groups={"yellow":(arr[...,0]>180)&(arr[...,1]>180)&(arr[...,2]<100),
            "cyan":(arr[...,0]<100)&(arr[...,1]>180)&(arr[...,2]>180)}
    result={}
    for name,mask in groups.items():
        y,x=np.where(mask)
        result[name]={"pixels":int(len(x)),"centre":[float(x.mean()),float(y.mean())] if len(x) else None}
    return result


def edge_continuity(image):
    import cv2
    arr=np.asarray(image)
    masks={"yellow":(arr[...,0]>160)&(arr[...,1]>160)&(arr[...,2]<100),
           "cyan":(arr[...,0]<100)&(arr[...,1]>160)&(arr[...,2]>160)}
    result={}
    for name,mask in masks.items():
        _,_,stats,_=cv2.connectedComponentsWithStats(mask.astype(np.uint8),connectivity=8)
        if not mask.any():
            raise ValueError("Missing morph landmark during continuity check")
        result[name]=float(stats[1:,4].max()/mask.sum())
    return result


def render_gallery(output,ffmpeg="ffmpeg",ffprobe="ffprobe",*,unrelated=False):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    a,b=unrelated_sources() if unrelated else sources()
    plan=StructureMorph(a,b)
    video=output/"video.mp4"
    command=[ffmpeg,"-nostdin","-v","error","-n","-f","rawvideo","-pix_fmt","rgb24","-s",f"{SIZE[0]}x{SIZE[1]}",
             "-r",str(FPS),"-i","pipe:0","-an","-c:v","libx264","-pix_fmt","yuv420p","-crf","19",
             "-threads","1","-movflags","+faststart",str(video)]
    process=subprocess.Popen(command,stdin=subprocess.PIPE)
    continuity=[]
    try:
        font=ImageFont.load_default(size=18)
        for index in range(FRAMES):
            p=index/(FRAMES-1)
            with Image.blend(a,b,p) as dissolve,plan.render(p) as morph:
                with Image.new("RGB",SIZE,"#0b1425") as frame:
                    draw=ImageDraw.Draw(frame)
                    draw.text((18,10),"CROSSFADE / mixed images" if unrelated else "CROSSFADE / two ghosted positions",font=font,fill="#c8d5e9")
                    draw.text((410,10),"COARSE STRUCTURE TRANSPORT" if unrelated else "STRUCTURE MORPH / matched motion",font=font,fill="#b7faff")
                    panel=(304,228) if unrelated else (380,228)
                    inset=(380-panel[0])//2
                    frame.paste(dissolve.resize(panel,Image.Resampling.LANCZOS),(10+inset,34))
                    frame.paste(morph.resize(panel,Image.Resampling.LANCZOS),(410+inset,34))
                    if index==60:
                        frame.save(output/"poster.png")
                        if unrelated:
                            middle={"mean_absolute_difference_from_crossfade":float(np.abs(
                                np.asarray(dissolve,dtype=int)-np.asarray(morph,dtype=int)).mean())}
                        else:
                            middle={"crossfade":measured(dissolve),"structure_morph":measured(morph)}
                    if not unrelated and index in range(15,120,15):
                        connected=edge_continuity(morph)
                        if min(connected.values())<.98:
                            raise ValueError("Morph landmark fragments across intermediate frames")
                        continuity.append({"frame":index,"largest_connected_fraction":connected})
                    process.stdin.write(frame.tobytes())
        process.stdin.close()
        if process.wait(timeout=300):
            raise ValueError("Morph gallery FFmpeg encode failed")
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        plan.close()
    meta=json.loads(subprocess.check_output([ffprobe,"-v","error","-count_frames","-show_entries",
        "stream=codec_type,width,height,r_frame_rate,nb_read_frames","-of","json",str(video)],timeout=30))
    streams=meta["streams"]
    if (len(streams)!=1 or streams[0]["codec_type"]!="video" or streams[0]["r_frame_rate"]!="60/1"
            or int(streams[0]["nb_read_frames"])!=FRAMES):
        raise ValueError("Morph gallery failed video-only frame count verification")
    info=plan.report()
    evidence={"schema":"framerudiments.structure-morph-demo.v1","source":"unrelated synthetic structures" if unrelated else "original synthetic landmarks",
              "bpm":BPM,"transition_beats":4,"fps":FPS,"frame_count":FRAMES,"flow":info,"midpoint":middle,
              "edge_continuity":continuity,"video_sha256":hashlib.sha256(video.read_bytes()).hexdigest(),"audio":False}
    if unrelated:
        if info["method"]!="coarse-structure-transport" or middle["mean_absolute_difference_from_crossfade"]<=2 or info["structure_matching"]["midpoint_blended_fraction"]>=.55:
            raise ValueError("Unrelated structures must invoke a nontrivial coarse transport")
    else:
        for label in ("yellow","cyan"):
            if middle["structure_morph"][label]["pixels"]<=2*middle["crossfade"][label]["pixels"]:
                raise ValueError("Structure correspondence did not outperform the explicit crossfade")
    (output/"evidence.json").write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf-8")
    (output/"index.html").write_text("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Structure-aware morph | FrameRudiments</title><style>body{background:#0b1425;color:#eef5ff;font:18px system-ui;max-width:900px;margin:36px auto;padding:20px}video,img{width:100%}a{color:#8cecff}</style>
<h1>Structure-aware morph</h1><p>Two independent geometric landmarks move in different directions. Compare a conventional crossfade to bidirectional checked optical flow. The generated silent clip uses four beats at 120 BPM and 60 fps.</p>
<video controls muted loop playsinline poster="poster.png" src="video.mp4"></video>
<p><a href="unrelated/">Unrelated structures demo</a> · <a href="evidence.json">Measured midpoint landmarks and exact render evidence</a> · <a href="../">Gallery index</a></p></html>""",encoding="utf-8")
    if unrelated:
        page=output/"index.html"
        page.write_text(page.read_text(encoding="utf-8").replace(
            "Two independent geometric landmarks move in different directions. Compare a conventional crossfade to bidirectional checked optical flow.",
            "Unrelated line and rounded structures are registered by coarse saliency transport and replaced through a continuous content-driven handoff. Unmatched details only blend within the moving front."
        ).replace("Measured midpoint landmarks","Measured difference from crossfade").replace('<a href="unrelated/">Unrelated structures demo</a> · ',''),encoding="utf-8")
    return evidence


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True)
    parser.add_argument("--ffmpeg",default="ffmpeg")
    parser.add_argument("--ffprobe",default="ffprobe")
    parser.add_argument("--unrelated",action="store_true")
    args=parser.parse_args()
    print(json.dumps(render_gallery(args.output,args.ffmpeg,args.ffprobe,unrelated=args.unrelated),indent=2))
