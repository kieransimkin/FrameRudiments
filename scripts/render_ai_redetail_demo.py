"""Render original, independent and motion-tracked views of the same moving picture."""

import argparse
from contextlib import ExitStack, closing
from copy import deepcopy
import math
from pathlib import Path
import subprocess
import time
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, __version__
from framerudiments.io import sha256, write_json

SIZE = W, H = 336, 192
FPS = 60
FRAMES = 240
CUT = 120
CANVAS = 3*W+48, H+88


def panorama(night):
    """Two original flat-colour print designs with different scales of detail."""
    w, h = W+160, H
    k = 3
    top, bottom = (("#102346", "#873c60") if night else ("#f09962", "#ffe4a7"))
    out = Image.new("RGB", (w*k, h*k))
    draw = ImageDraw.Draw(out)
    a, b = (np.array([int(c[i:i+2], 16) for i in (1, 3, 5)]) for c in (top, bottom))
    for y in range(h*k):
        draw.line((0, y, w*k, y), fill=tuple(np.rint(a+(b-a)*y/(h*k)).astype(int)))

    def oval(x, y, r, colour, border=None):
        draw.ellipse(((x-r)*k, (y-r)*k, (x+r)*k, (y+r)*k), fill=colour, outline=border, width=k)

    def box(x, y, width, height, colour):
        draw.rectangle((x*k, y*k, (x+width)*k, (y+height)*k), fill=colour)

    rng = np.random.default_rng(514 if night else 23)
    if night:
        for x, y in rng.random((95, 2)):
            oval(x*w, y*115, rng.uniform(.4, 1.65), "#ffd99b")
        oval(258, 72, 52, "#f1c35a")
        oval(258, 72, 47, "#ffe79d")
        for i in range(11):
            box(201, 80+i*4, 114, .45+i*.12, "#ea9164")
        for x in range(0, w, 32):
            height = rng.integers(19, 70)
            box(x, 160-height, 34, height, "#543955")
        for x in range(-6, w, 51):
            height = rng.integers(34, 93)
            y = 165-height
            box(x, y, 52, height, "#19304b")
            box(x+5, y-4, 40, 5, "#18203b")
            box(x+14, y-8, 4, 6, "#15192e")
            for row in range(y+5, 155, 11):
                for col in range(x+4, x+47, 9):
                    box(col, row, 4, 6, rng.choice(["#437682", "#2b435d", "#ffbc64", "#ffc985"]))
        for x in (144, 355):
            box(x-25, 80, 50, 89, "#0c2138")
            oval(x, 79, 25, "#0c2138")
            oval(x, 79, 18, "#e38a52")
            oval(x, 79, 15, "#163955")
            for i in range(12):
                t = math.pi*i/6
                oval(x+12*math.sin(t), 79+12*math.cos(t), 1.4, "#ffe3a0")
            for dx, dy in ((6, -7), (-7, -3)):
                draw.line((k*x, k*79, k*(x+dx), k*(79+dy)), "#ffe3a0", 2*k)
            for dx in (-16, -6, 4, 14):
                box(x+dx, 107, 4, 38, "#446778")
        box(0, 155, w, 40, "#102937")
        for i in range(220):
            box(rng.uniform(0, w), rng.uniform(157, 191), rng.uniform(2, 17), .85,
                rng.choice(["#377386", "#31908b", "#de955e"]))
    else:
        for layer, colour in enumerate(("#eb885f", "#bd5853", "#763659")):
            for x in range(-10, w, 58):
                y = int(72+layer*37+18*math.sin(x*.03))
                oval(x, y+70, 84, colour)
        for x in range(0, w+35, 58):
            y = 46+int(48*(1+math.sin(.04*x)))
            box(x-1, y, 3, h-y+1, "#153844")
            for i in range(8):
                dx, dy = math.cos(i*math.pi/4), math.sin(i*math.pi/4)
                oval(x+dx*18, y+dy*18, 10, "#ffe9a5", "#e98c44")
            oval(x, y, 14, "#411f39")
            for i in range(15):
                r = 2.7*math.sqrt(i)
                oval(x+r*math.sin(i*2.4), y+r*math.cos(i*2.4), 1.15, "#efa140")
            for side in (-1, 1):
                y0 = y+40+9*side
                draw.polygon([(x*k, (y0+14)*k), ((x+side*9)*k, y0*k),
                              ((x+side*29)*k, (y0-4)*k), ((x+side*20)*k, (y0+10)*k)], "#21545a")
    return out.resize((w, h), Image.Resampling.LANCZOS).convert("RGBA")


def scene_at(pictures, frame):
    index, local = divmod(frame, CUT)
    # A measured 1 px/frame pan, then a deliberate hold. During the last part
    # of each pan a foreground post crosses in the opposite direction.
    x = min(local, 104)
    if index:
        x = 125-x
    shot = pictures[index].crop((x, 0, x+W, H))
    if local >= 75:
        draw = ImageDraw.Draw(shot)
        x = (min(local, 104)-75)*13-34
        draw.rectangle((x, 0, x+23, H), "#081522")
        draw.rectangle((x+4, 0, x+6, H), "#67968a")
    return shot


def project(out, model, stability):
    audio = out/"silence.wav"
    if not audio.exists():
        with wave.open(str(audio), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes(bytes(2*48000*FRAMES//FPS))
    node = dict(id="print", type="ai_redetail", inputs=["scene"], ai_passes=1,
                ai_structure=1, ai_detail=1, ai_promote=.3, ai_stability=stability,
                rastermoves=dict(depth_step=4, model_sha256=sha256(model),
                                 session=dict(backend="onnx", device="cpu", offline=True,
                                              model="4x-SPANkendata", strict_checksums=True,
                                              model_file=str(model.resolve()))))
    return {"schema": "framerudiments.project.v1", "title": "AI detail comparison", "artist": "Synthetic demo",
            "purpose": "short", "width": W, "height": H, "fps": FPS,
            "audio": {"source": {"path": audio.name, "sha256": sha256(audio)},
                      "start_sample": 0, "end_sample": 48000*FRAMES//FPS, "sample_rate": 48000},
            "clock": {"bpm": 120, "authority": "synthetic", "status": "synthetic"},
            "background": {"colour": "#101b24"}, "render_quality": {"enabled": False},
            "effect_graph": {"nodes": [{"id": "scene", "type": "source"}, node], "output": "print"}}


def render(args):
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    pictures = [panorama(night) for night in (True, False)]
    settings = [project(out, args.model, strength) for strength in (0, .86)]
    write_json(out/"project.json", settings[1])
    font = ImageFont.truetype(str(args.font), 17)
    small = ImageFont.truetype(str(args.font), 14)
    start = time.perf_counter()
    movie = out/"ai-redetail.mp4"
    stats = []
    errors = [[], []]
    last = None
    with ExitStack() as pool:
        def scene(_, ctx):
            return scene_at(pictures, ctx.frame)
        comps = [pool.enter_context(closing(Compositor(Project(deepcopy(cfg), out), scene=scene)))
                 for cfg in settings]
        if not args.probe:
            ff = pool.enter_context(subprocess.Popen([
                args.ffmpeg, "-v", "error", "-nostdin", "-n", "-f", "rawvideo", "-pixel_format", "rgb24",
                "-video_size", f"{CANVAS[0]}x{CANVAS[1]}", "-framerate", str(FPS), "-i", "-",
                "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(movie)], stdin=subprocess.PIPE))
        for i in (range(6) if args.probe else range(FRAMES)):
            frames = [scene_at(pictures, i).convert("RGB")] + [c.frame(i, apply_quality=False)[0] for c in comps]
            report = [c.effect_graph.rastermoves_reports()["print"] for c in comps]
            stats.append([dict(history=d["history"], weight=d["mean_history_weight"],
                               calls=d["model_calls"]) for d in report])
            local = i % CUT
            if 1 <= local < 75:
                shift = -1 if i < CUT else 1
                for j, frame in enumerate(frames[1:]):
                    prior = np.roll(np.asarray(last[j+1]), shift, axis=1)
                    error = np.abs(np.asarray(frame, dtype=np.float32) - prior)[12:-12, 12:-12]
                    errors[j].append(float(error.mean()))
            if local > 104:
                assert all(a.tobytes() == b.tobytes() for a, b in zip(frames, last, strict=True))
            if local == 0:
                assert frames[1].tobytes() == frames[2].tobytes()
            last = frames
            canvas = Image.new("RGB", CANVAS, "#0c1721")
            d = ImageDraw.Draw(canvas)
            for j, (view, title) in enumerate(zip(frames, ("Input", "AI per frame", "AI with motion tracking"), strict=True)):
                x = 12+j*(W+12)
                canvas.paste(view, (x, 40))
                d.text((x, 10), title, fill="#87efca" if j == 2 else "#f2f4ef", font=font)
            note = "One pixel per frame" if local < 75 else "Foreground crossing" if local < 105 else "Still frame"
            if 0 <= i-CUT < 24:
                note = "Hard cut"
            d.text((12, H+52), note, font=small, fill="#ffca88")
            d.text((CANVAS[0]-12, H+52), "336 × 192    /    84 × 48    /    336 × 192      ·      60 fps",
                   font=small, fill="#bfd0d8", anchor="ra")
            if i == 4:
                canvas.save(out/"ai-redetail.png")
            if i == 165:
                canvas.save(out/"second.png")
            if not args.probe:
                ff.stdin.write(canvas.tobytes())
        if not args.probe:
            ff.stdin.close()
            if ff.wait():
                raise RuntimeError("FFmpeg failed")
        means = [float(np.mean(x)) for x in errors]
        proof = dict(version=__version__, frames=len(stats), fps=FPS, elapsed=time.perf_counter()-start,
                     model=sha256(args.model), source=[sha256_bytes(p) for p in pictures], mae=means,
                     motion_pairs=len(errors[0]), improvement=1-means[1]/means[0],
                     model_calls=[d["total_model_calls"] for d in report], samples=stats,
                     report=report[1], movie_sha256=None if args.probe else sha256(movie))
        write_json(out/"evidence.json", proof)
        print({k: v for k, v in proof.items() if k not in ("report", "samples")})


def sha256_bytes(image):
    from hashlib import sha256 as digest
    return digest(image.tobytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", type=Path, required=True, help="Offline 4x-SPANkendata ONNX weights")
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--probe", action="store_true")
    render(parser.parse_args())
