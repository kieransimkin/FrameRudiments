"""Reproduce the owner-approved mountain/bird comparison and inspect real mesh handles."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont

from framerudiments.edge_mesh_morph import EdgeMeshMorph, MIN_AREA_RATIO

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "edge_mesh_art"
FPS = 60
FRAMES = 121
SIZE = (1128, 420)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    provenance = json.loads((FIXTURES / "provenance.json").read_text(encoding="utf-8"))
    images = {}
    for name, record in provenance["assets"].items():
        path = FIXTURES / name
        if sha256(path.read_bytes()) != record["sha256"]:
            raise ValueError(f"Fixture file changed: {name}")
        with Image.open(path) as source:
            image = source.convert("RGBA" if path.suffix == ".webp" else "L")
        if image.size != (480, 480) or sha256(image.tobytes()) != record["decoded_pixels_sha256"]:
            raise ValueError(f"Fixture pixels changed: {name}")
        images[name] = image
    return (images["mountain.webp"], images["bird.webp"], images["mountain-mask.png"],
            images["bird-mask.png"], provenance)


def draw_mesh(draw, mesh, progress, x):
    # These are the renderer's actual interpolated vertices, not a regular overlay grid.
    points = mesh.vertices(progress) * 359 / 479
    nx, ny = mesh.grid
    vertices = [(x + float(a), 40 + float(b)) for a, b in points]
    for y in range(ny + 1):
        draw.line(vertices[y * (nx + 1):(y + 1) * (nx + 1)], fill="#41d8ed", width=1)
    for j in range(nx + 1):
        draw.line(vertices[j::nx + 1], fill="#41d8ed", width=1)
    for a, b in vertices:
        draw.ellipse((a - 2, b - 2, a + 2, b + 2), fill="#fff3a1", outline="#162033")


def frame_for(images, labels, progress, font, small, caption):
    frame = Image.new("RGB", SIZE, "#10131a")
    draw = ImageDraw.Draw(frame)
    for image, label, x in zip(images, labels, (8, 384, 760), strict=True):
        with image.resize((360, 360), Image.Resampling.LANCZOS) as tile:
            frame.paste(tile, (x, 40))
        draw.text((x, 12), label, font=font, fill="#80e6ef")
    draw.text((8, 402), caption, font=small, fill="#b9c5d6")
    draw.text((1070, 402), f"{progress * 100:3.0f}%", font=small, fill="#80e6ef")
    return frame


def encoder(path, ffmpeg, size=SIZE):
    return subprocess.Popen([ffmpeg, "-nostdin", "-v", "error", "-n", "-f", "rawvideo",
        "-pixel_format", "rgb24", "-video_size", f"{size[0]}x{size[1]}", "-framerate", str(FPS),
        "-i", "pipe:0", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        "-threads", "1", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)


def verify_video(path, ffmpeg, ffprobe, size=SIZE):
    meta = json.loads(subprocess.check_output([ffprobe, "-v", "error", "-count_frames",
        "-show_entries", "stream=codec_type,r_frame_rate,nb_read_frames,width,height",
        "-of", "json", str(path)], timeout=60))
    streams = meta["streams"]
    if (len(streams) != 1 or streams[0]["codec_type"] != "video"
            or streams[0]["r_frame_rate"] != "60/1"
            or int(streams[0]["nb_read_frames"]) != FRAMES
            or (streams[0]["width"], streams[0]["height"]) != size):
        raise ValueError("Gallery video dimensions, frame timing or silence changed")
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                    "-map", "0:v:0", "-f", "null", "-"], check=True, timeout=120)
    return {"sha256": sha256(path.read_bytes()), "frames": FRAMES, "fps": FPS, "audio": False,
            "complete_decode": True}


def render_strong(output, ffmpeg, ffprobe, font):
    """Owner-approved all-edge versus strong structure mesh, with moving handles."""
    a, b, ma, mb, _ = sources()
    ordinary = EdgeMeshMorph(a, b, match_mode="network")
    strong = EdgeMeshMorph(a, b, match_mode="strong")
    size = (1440, 512)
    path = output / "strong-structure-comparison.mp4"
    proc = encoder(path, ffmpeg, size)
    try:
        for i in range(FRAMES):
            q = i / (FRAMES - 1)
            with ordinary.render(q) as prior, strong.render(q) as result, result.copy() as overlay:
                if i in (0, FRAMES-1):
                    endpoint = a if i == 0 else b
                    if not prior.tobytes() == result.tobytes() == endpoint.tobytes():
                        raise ValueError("Strong structure exact endpoints changed")
                draw=ImageDraw.Draw(overlay)
                vertices=strong.vertices(q)
                for face in strong.triangles:
                    points=[tuple(vertices[j]) for j in face]
                    draw.line(points+[points[0]], fill="#5adefc", width=1)
                for x,y in vertices:
                    draw.ellipse((x-1.8,y-1.8,x+1.8,y+1.8),fill="#ffc44f")
                with Image.new("RGB",size,"#111820") as frame:
                    for j,(image,label) in enumerate(zip((prior,result,overlay),
                            ("Previous all-edge mesh","Strong structure morph","Strong mesh points"),strict=True)):
                        frame.paste(image,(480*j,32))
                        ImageDraw.Draw(frame).text((480*j+8,6),label,font=font,fill="white")
                    proc.stdin.write(frame.tobytes())
                    if i == 60:
                        frame.save(output/"strong-structure-comparison-poster.png")
        proc.stdin.close()
        if proc.wait(timeout=300):
            raise ValueError("Strong structure gallery encoder failed")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for im in (a,b,ma,mb):
            im.close()
    prior_report,strong_report=ordinary.report(),strong.report()
    if min(prior_report["continuous_minimum_area_ratio"],strong_report["continuous_minimum_area_ratio"])<MIN_AREA_RATIO:
        raise ValueError("Strong structure continuous mesh fold regression")
    if not strong_report["edge_network"]["all_detected_edges_assigned"]:
        raise ValueError("Incomplete strong structure contour match")
    return {"ordinary":prior_report,"strong":strong_report,
            "video":verify_video(path,ffmpeg,ffprobe,size)}


def render(output, ffmpeg="ffmpeg", ffprobe="ffprobe", font_path=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    a, b, ma, mb, provenance = sources()
    plain = EdgeMeshMorph(a, b, match_mode="local")
    contour = EdgeMeshMorph(a, b, source_mask=ma, target_mask=mb, occlusion=True)
    font = ImageFont.truetype(font_path, 19) if font_path else ImageFont.load_default(size=19)
    small = ImageFont.truetype(font_path, 14) if font_path else ImageFont.load_default(size=14)
    comparison, diagnostic = output / "comparison.mp4", output / "mesh-points.mp4"
    processors = [encoder(comparison, ffmpeg), encoder(diagnostic, ffmpeg)]
    midpoint_reports = {}
    try:
        for i in range(FRAMES):
            q = i / (FRAMES - 1)
            with plain.render(q) as morph, contour.render(q) as occ, Image.blend(a, b, q) as blend:
                if i in (0, FRAMES - 1):
                    endpoint = a if i == 0 else b
                    if not morph.tobytes() == occ.tobytes() == blend.tobytes() == endpoint.tobytes():
                        raise ValueError("Exact pre-encode endpoints changed")
                with frame_for((blend, morph, occ), ("Crossfade", "Continuous edge mesh", "Mesh + contour occlusion"),
                               q, font, small, "Original two images · 169 handles · reviewed endpoint mattes · no intermediate generation") as frame:
                    processors[0].stdin.write(frame.tobytes())
                    if i == 60:
                        frame.save(output / "comparison-poster.png")
                with frame_for((a, morph, b), ("Source handles", "Interpolated mesh", "Target handles"),
                               q, font, small, "Actual renderer vertices and grid edges · fixed topology · continuous movement") as frame:
                    draw = ImageDraw.Draw(frame)
                    draw_mesh(draw, plain, 0, 8)
                    draw_mesh(draw, plain, q, 384)
                    draw_mesh(draw, plain, 1, 760)
                    processors[1].stdin.write(frame.tobytes())
                    if i == 60:
                        frame.save(output / "mesh-points-poster.png")
                        midpoint_reports = {"continuous": plain.report(), "contour": contour.report()}
        for proc in processors:
            proc.stdin.close()
            if proc.wait(timeout=300):
                raise ValueError("Gallery encoder failed")
    finally:
        for proc in processors:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        for im in (a, b, ma, mb):
            im.close()
    for report in midpoint_reports.values():
        if report["continuous_minimum_area_ratio"] < MIN_AREA_RATIO:
            raise ValueError("Mesh fold regression")
    if not midpoint_reports["contour"]["region_masks_supplied"]:
        raise ValueError("Reviewed contour masks were not used")
    evidence = {"schema": "framerudiments.edge-mesh-art-gallery.v1", "source": provenance,
                "bpm": 120, "transition_beats": 4, "exact_pre_encode_endpoints": True,
                "mesh_reports_at_midpoint": midpoint_reports,
                "comparison": verify_video(comparison, ffmpeg, ffprobe),
                "mesh_points": verify_video(diagnostic, ffmpeg, ffprobe),
                "strong_structure": render_strong(output, ffmpeg, ffprobe, small)}
    (output / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    (output / "index.html").write_text("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Mountain to tropical bird | Edge mesh morph</title>
<style>body{background:#10131a;color:#e5f8ff;font:18px system-ui;max-width:1128px;margin:40px auto;padding:20px}video{width:100%}a{color:#80e6ef}</style>
<h1>Mountain to tropical bird</h1><p>Two deliberately unrelated original generated scenes, approved for this public CI example. Four beats, 60 fps, no intermediate image generation or audio.</p>
<h2>Three-way comparison</h2><p>Crossfade, continuous edge-fitted mesh, and mesh with reviewed contour-region occlusion.</p>
<video controls muted loop playsinline poster="comparison-poster.png" src="comparison.mp4"></video>
<h2>Mesh points and movement</h2><p>Actual source and target handles remain visible at either side; the middle follows their interpolated positions during the morph.</p>
<video controls muted loop playsinline poster="mesh-points-poster.png" src="mesh-points.mp4"></video>
<h2>Strong Structure Morph</h2><p>The previous all-edge mesh, the stronger major-structure transport, and its actual interpolated triangular handles. Both use only the two original images.</p>
<video controls muted loop playsinline poster="strong-structure-comparison-poster.png" src="strong-structure-comparison.mp4"></video>
<p><a href="evidence.json">Fixture provenance and rendering verification</a> · <a href="../">Synthetic edge mesh comparison</a> · <a href="../../">Gallery index</a></p></html>""", encoding="utf-8")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--font")
    args = parser.parse_args()
    print(json.dumps(render(args.output, args.ffmpeg, args.ffprobe, args.font), indent=2))
