"""Render and verify the native beat-synced sprite-sheet gallery."""
import argparse
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import tempfile
import wave

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render

PALETTE = ("#70f4dc", "#61b6ff", "#f4be64", "#ff7b94")


def write_sheet(path):
    sheet = Image.new("RGBA", (256, 64))
    for i, (colour, wing) in enumerate(zip(PALETTE, (8, 19, 27, 14))):
        cell = Image.new("RGBA", (64, 64))
        art = ImageDraw.Draw(cell)
        art.polygon([(26, 31), (10, wing), (38, 25), (29, 33),
                     (39, 39), (10, 64-wing), (23, 35)], fill=colour)
        art.polygon([(5, 25), (22, 30), (37, 25), (51, 28), (59, 32),
                     (51, 36), (37, 39), (22, 34), (5, 39), (11, 32)], fill=colour)
        art.ellipse((48, 30, 51, 33), fill="#101f33")
        sheet.paste(cell, (i*64, 0))
    sheet.save(path)


def project_at(root):
    def pin(name):
        return dict(path=name, sha256=sha256((root/name).read_bytes()).hexdigest())

    sample_rate, duration = 16000, 6
    grid = [0, .6, 1.2, 1.8, 2.4, 2.8, 3.2, 3.6, 4., 4.4, 4.8, 5.2, 5.6, 6.]
    samples = array("h", [0]) * (sample_rate*duration)
    for beat, seconds in enumerate(grid[:-1]):
        start = round(seconds*sample_rate)
        for i in range(1200):
            pitch = 105 if beat % 4 == 0 else 150
            samples[start+i] = round(8200*math.sin(math.tau*pitch*i/sample_rate)*math.exp(-i/185))
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(root/"click.wav"), "wb") as wav:
        wav.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())
    (root/"grid.json").write_text(json.dumps({"beats": grid}), encoding="utf-8")
    write_sheet(root/"sheet.png")
    bg = Image.new("RGB", (720, 408), "#0a1422")
    art = ImageDraw.Draw(bg)
    title = ImageFont.load_default(size=23)
    text = ImageFont.load_default(size=17)
    art.text((24, 17), "SAME BEAT, DIFFERENT FRAMES", font=title, fill="#e9f1ff")
    art.text((25, 47), "Four frames per beat  /  click track: 100 BPM to 150 BPM",
             font=text, fill="#96b5d4")
    for box, caption in [((20, 78, 350, 261), "ORBITING SCHOOL + PREDATORS"),
                         ((368, 78, 700, 261), "BEAT-SYNCED PARTICLE BURSTS"),
                         ((20, 279, 700, 390), "THE SAME SHEET WITH OFFSETS 0, 1, 2, 3")]:
        art.rounded_rectangle(box, radius=10, fill="#132842", outline="#285269", width=2)
        art.text((box[0]+12, box[1]+9), caption, font=text, fill="#b8cbe9")
    bg.save(root/"background.png")
    (root/"cues.lrc").write_text("\n".join(
        f"[00:{sec:05.2f}][BEAT: PULSE]" for sec in grid[:-1])+"\n", encoding="utf-8")
    sheet = pin("sheet.png")
    cycle = dict(columns=4, rows=1, cycle_beats=1)
    layers = [
        dict(id="school", type="sprite-group", mode="ring-orbit", bounds=[24, 112, 346, 257],
             asset=sheet, count=15, width=26, seed=17,
             sprite_animation=dict(cycle, offset_step=1),
             individuals=[dict(index=0, controls=dict(animation_frame_offset=2, width=41))],
             predator=dict(asset=sheet, width=47, every_beats=3, phase_beat=1, lifetime_beats=1.7,
                           red=1.6, sprite_animation=dict(cycle, frame_offset=2))),
        dict(id="beat-particles", type="emitter", kind="particles", bounds=[371, 111, 697, 256],
             particle_sprite=sheet, sprite_animation=dict(cycle, offset_step=1, offset_jitter=1),
             emission=dict(mode="cue", labels=["PULSE"], cue_file=pin("cues.lrc")),
             style=dict(burst_count=8, rate=0, seed=42, size=20, lifetime=.72, speed=.45,
                        direction=-90, spread=140, emitter_width=.65, emitter_y=.77,
                        blend="alpha", shape="square", rotation_randomness=18)),
        *[dict(id=f"phase-{i}", type="sprite", center=[109+i*165, 347], width=73, asset=sheet,
               sprite_animation=dict(cycle, frame_offset=i)) for i in range(4)],
    ]
    data = dict(schema="framerudiments.project.v1", purpose="visualiser", width=720, height=408, fps=60,
                audio=dict(source=pin("click.wav"), sample_rate=sample_rate,
                           end_sample=len(samples), fade_seconds=0),
                clock=dict(beat_grid=pin("grid.json"), status="synthetic", authority="exact authored click"),
                background=dict(image=pin("background.png")), layers=layers,
                render_quality=dict(spatial_scale=1, temporal_samples=1))
    path = root/"project.json"
    path.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    return Project.load(path)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--pages", required=True, type=Path)
    args = parser.parse_args(argv)
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix="probe-") as tmp:
        probe = Path(tmp)/"probe"
        probe.write_bytes(b"ok")
        if probe.read_bytes() != b"ok":
            raise OSError("Temporary directory readback failed")
        probe.rename(probe.with_name("renamed"))
    project = project_at(root)
    compositor = Compositor(project)
    receipts = []
    try:
        for frame in (0, 9, 36, 139, 144, 150, 168):
            img = compositor.frame(frame)[0]
            reports = compositor.frame_reports()
            group = reports["school"]
            cells = group["animation_cells"]
            if len(set(cells.values())) != 4:
                raise RuntimeError("Expected visible group members at all four animation offsets")
            receipts.append(dict(frame=frame, beat=round(compositor.context(frame).beat, 6),
                                 selected_cells={name: value for name, value in cells.items()
                                                 if name.startswith("predator") or name in {"style.0", "style.1"}},
                                 active_particles=reports["beat-particles"]["active"],
                                 particle_cells=reports["beat-particles"]["animation_cells"]))
            if frame == 139:
                img.save(root/"poster.png")
    finally:
        compositor.close()
    if not any(len(row["particle_cells"]) > 1 for row in receipts):
        raise RuntimeError("The particle demo did not emit staggered sprites")
    render(project, root/"encoded", ffmpeg=args.ffmpeg, preset="veryfast", chunked=False)
    video = root/"encoded"/"video.mp4"
    subprocess.run([args.ffmpeg, "-v", "error", "-xerror", "-i", str(video), "-f", "null", "-"], check=True)
    args.pages.mkdir(parents=True, exist_ok=True)
    for source, name in [(video, "video.mp4"), (root/"poster.png", "poster.png"), (root/"sheet.png", "sheet.png")]:
        copyfile(source, args.pages/name)
    (args.pages/"evidence.json").write_text(json.dumps(receipts, indent=2)+"\n", encoding="utf-8")
    (args.pages/"index.html").write_text("""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Beat-synced sprite sheets · FrameRudiments</title>
<style>
body{background:#0a1422;color:#e9f1ff;max-width:55rem;margin:2rem auto;padding:0 1rem;font:1rem system-ui}
a{color:#70f4dc}video{width:100%;border-radius:.75rem}img{width:16rem;max-width:100%}
</style>
<h1>Beat-synced sprite sheets</h1>
<p>One beat, four cells. The clock speeds up from 100 to 150 BPM at 2.4 seconds.
Group members, predators and cue-burst particles keep their individual frame offsets throughout.</p>
<video controls preload="metadata" poster="poster.png" src="video.mp4" aria-label="Native sprite-sheet animation"></video>
<h2>Four cells, played in a loop</h2>
<img src="sheet.png" alt="Four sprites with different wing positions and colours">
<p><a href="evidence.json">Frame and beat readback</a> · <a href="../sprite-music/">Real StemLab song examples</a> ·
<a href="../">Back to the gallery</a></p></html>
""", encoding="utf-8")


if __name__ == "__main__":
    main()
