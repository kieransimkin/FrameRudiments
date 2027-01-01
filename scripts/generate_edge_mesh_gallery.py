"""Render the native edge-fitted, occlusion-aware mesh as a silent CI demo."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from PIL import Image,ImageDraw,ImageFont

from framerudiments.edge_mesh_morph import EdgeMeshMorph,MIN_AREA_RATIO


def sources():
    a=Image.new("RGBA",(240,180),"#122f48")
    b=Image.new("RGBA",(240,180),"#283b23")
    d,e=ImageDraw.Draw(a),ImageDraw.Draw(b)
    d.polygon([(0,124),(52,42),(84,70),(137,20),(188,69),(239,133)],
              fill="#426b85",outline="#e5e7cf",width=3)
    d.line([(0,141),(60,133),(130,144),(239,134)],fill="#5cd9ff",width=5)
    e.ellipse((58,18,222,169),fill="#ee8b42",outline="#fff0b0",width=3)
    e.polygon([(65,51),(2,96),(70,85)],fill="#eec656",outline="#3e2f15",width=2)
    e.ellipse((106,44,122,60),fill="#10131a")
    e.arc((85,78,218,173),10,140,fill="#ad3722",width=10)
    ma=Image.new("L",(240,180))
    mb=Image.new("L",(240,180))
    ImageDraw.Draw(ma).polygon([(0,124),(52,42),(84,70),(137,20),(188,69),(239,133)],fill=255)
    md=ImageDraw.Draw(mb)
    md.ellipse((58,18,222,169),fill=255)
    md.polygon([(65,51),(2,96),(70,85)],fill=255)
    return a,b,ma,mb


def render(output,ffmpeg="ffmpeg",ffprobe="ffprobe"):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    a,b,ma,mb=sources()
    mesh=EdgeMeshMorph(a,b,source_mask=ma,target_mask=mb,occlusion=True)
    plain=EdgeMeshMorph(a,b,match_mode="local")
    video=output/"video.mp4"
    process=subprocess.Popen([ffmpeg,"-nostdin","-v","error","-n","-f","rawvideo","-pix_fmt","rgb24",
        "-s","996x296","-r","60","-i","pipe:0","-an","-c:v","libx264","-pix_fmt","yuv420p",
        "-threads","1","-crf","20","-movflags","+faststart",str(video)],stdin=subprocess.PIPE)
    font=ImageFont.load_default(size=18)
    try:
        for i in range(121):
            progress=i/120
            with mesh.render(progress) as morphed,plain.render(progress) as warped,Image.blend(a,b,progress) as dissolved:
                if i==0 and morphed.tobytes()!=a.tobytes() or i==120 and morphed.tobytes()!=b.tobytes():
                    raise ValueError("Exact mesh endpoints not preserved")
                with Image.new("RGB",(996,296),"#101d2d") as frame:
                    d=ImageDraw.Draw(frame)
                    for x,label,im in ((6,"Crossfade",dissolved),(338,"Continuous mesh",warped),
                                       (670,"Contour occlusion + mesh",morphed)):
                        d.text((x,8),label,font=font,fill="#b3effb")
                        with im.resize((320,240),Image.Resampling.LANCZOS) as tile:
                            frame.paste(tile,(x,40))
                    points=mesh.vertices(progress)*[319/239,239/179]
                    nx,ny=mesh.grid
                    for y in range(ny+1):
                        d.line([(670+float(x),40+float(y)) for x,y in points[y*(nx+1):(y+1)*(nx+1)]],
                               fill="#79d0e1",width=1)
                    for j in range(nx+1):
                        d.line([(670+float(x),40+float(y)) for x,y in points[j::nx+1]],
                               fill="#79d0e1",width=1)
                    if i==60:
                        frame.save(output/"poster.png")
                        midpoint=mesh.report()["last_blended_fraction"]
                    process.stdin.write(frame.tobytes())
        process.stdin.close()
        if process.wait(timeout=300):
            raise ValueError("Mesh gallery encode failed")
    except BaseException:
        process.kill()
        process.wait()
        raise
    meta=json.loads(subprocess.check_output([ffprobe,"-v","error","-count_frames","-show_entries",
        "stream=codec_type,r_frame_rate,nb_read_frames","-of","json",str(video)],timeout=30))
    streams=meta["streams"]
    if (len(streams)!=1 or streams[0]["codec_type"]!="video" or streams[0]["r_frame_rate"]!="60/1"
            or int(streams[0]["nb_read_frames"])!=121):
        raise ValueError("Edge mesh gallery frame count or audio invariant failed")
    report=mesh.report()
    if report["continuous_minimum_area_ratio"]<MIN_AREA_RATIO or not report["region_masks_supplied"]:
        raise ValueError("Mesh fold or occlusion regression")
    evidence={"schema":"framerudiments.edge-mesh-demo.v1","source":"independent synthetic scenes",
              "bpm":120,"transition_beats":4,"fps":60,"frame_count":121,
              "midpoint_blended_fraction":midpoint,"mesh":report,
              "video_sha256":hashlib.sha256(video.read_bytes()).hexdigest(),"audio":False}
    (output/"evidence.json").write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf-8")
    (output/"index.html").write_text("""<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Edge mesh scene morph</title><style>body{background:#101d2d;color:#e5f8ff;font:18px system-ui;max-width:1100px;margin:40px auto;padding:20px}video{width:100%}a{color:#72d9ff}</style>
<h1>Continuous edge-fitted mesh morph</h1><p>The same topology is fitted to edge contours in both scenes. Shared handles move continuously, with reviewed contour masks give geometry-driven region occlusion without generated intermediate images.</p>
<video controls muted loop playsinline poster="poster.png" src="video.mp4"></video>
<p><a href="evidence.json">Mesh fit, no-fold proof, and visibility evidence</a> · <a href="original-scenes/">Original mountain-to-bird comparison and mesh points</a> · <a href="../">Gallery index</a></p></html>""",encoding="utf-8")
    return evidence


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True)
    parser.add_argument("--ffmpeg",default="ffmpeg")
    parser.add_argument("--ffprobe",default="ffprobe")
    args=parser.parse_args()
    print(json.dumps(render(args.output,args.ffmpeg,args.ffprobe),indent=2))
