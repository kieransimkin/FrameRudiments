"""Verify a single timed cut through eleven ISF transitions on two prepared plates."""

import argparse
from contextlib import closing
from pathlib import Path
import math
import shutil

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_club_footage import write_footage_manifest
from qualify_motion_paint import dancer, PLATE_FPS
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

ROOT = Path(__file__).resolve().parents[1]
ROWS = (
    ("crossfade", "ALPHA-WEIGHTED DISSOLVE"),
    ("diagonal-shutter", "DIAGONAL SHUTTER"),
    ("prism-iris", "PRISM IRIS"),
    ("echo-ribbons", "PERSISTENT ECHO RIBBONS"),
    ("scanline-tune", "SCANLINE TUNE"),
    ("phosphor-sweep", "PHOSPHOR SWEEP"),
    ("prismatic-smear", "PRISMATIC SMEAR"),
    ("magnetic-tear", "MAGNETIC TEAR"),
    ("copper-mosaic", "COPPER MOSAIC"),
    ("honeycomb-glass", "HONEYCOMB GLASS"),
    ("amber-zoom", "AMBER ZOOM"),
)


IN_FPS = 30
IN_OFFSET = 0.2
CUT_START = 2
CUT_DURATION = 2


def orbit(index):
    plate = Image.new("RGB", (224, 224), "#230f18")
    ink = ImageDraw.Draw(plate)
    for r in range(24, 103, 13):
        ink.ellipse((112 - r, 112 - r, 112 + r, 112 + r), outline="#623547")
    for i, radius in enumerate((27, 48, 68, 85, 98)):
        angle = index / IN_FPS * (1.4 - 0.24 * i) * (-1) ** i + i * 1.8
        base = 180 * angle / math.pi
        ink.arc(
            (112 - radius, 112 - radius, 112 + radius, 112 + radius),
            base - 70,
            base + 35,
            fill=("#f36869", "#ffbb6a", "#ffdaaa")[i % 3],
            width=4,
        )
        for phase in (angle, angle + math.pi / 1.9):
            x, y = 112 + radius * math.cos(phase), 112 + radius * math.sin(phase)
            ink.ellipse((x - 3, y - 3, x + 3, y + 3), fill="#fff3d5")
    ink.polygon([(112, 91), (133, 112), (112, 133), (91, 112)], outline="#ffdcad", width=2)
    return plate


def plates(inputs):
    refs = {}
    for name, rate, frame in (("outgoing", PLATE_FPS, dancer), ("incoming", IN_FPS, orbit)):
        seq = inputs / name
        seq.mkdir()
        for index in range(round((END - START) * rate)):
            frame(index).save(seq / f"{index:08d}.png")
        manifest = write_footage_manifest(seq, rate)
        refs[name] = dict(path=f"{name}/frames.json", sha256=manifest["sha256"])
    return refs


def project(inputs, name, size, audio, refs, clock, source):
    w, h = size
    bg = Image.new("RGB", size, "#0e1528")
    ink = ImageDraw.Draw(bg)
    ink.text((22, 20), "ISF TRANSITIONS", fill="#f1f7ff", font=ImageFont.load_default(size=31))
    ink.text(
        (24, 62),
        f"STAR LIGHTS GLOW  /  ONE TIMED CUT, {len(ROWS)} WAYS",
        fill="#9eb8d5",
        font=ImageFont.load_default(size=13),
    )
    side = 192 if h > w else 260
    step = side + 34
    columns, gap = (2, 38) if h > w else (4, 42)
    positions = []
    for first in range(0, len(ROWS), columns):
        count = min(columns, len(ROWS) - first)
        left = (w - (side * count + gap * (count - 1))) // 2
        positions.extend((left + (side + gap) * i, 119 + step * (first // columns)) for i in range(count))
    layers = []
    for (key, label), (x, y) in zip(ROWS, positions, strict=True):
        ink.rounded_rectangle(
            (x - 12, y - 26, x + side + 12, y + side + 7), radius=12, fill="#19213a", outline="#3a4d6a"
        )
        ink.text((x, y - 22), label, font=ImageFont.load_default(size=15), fill="#c6eaff")
        shader = inputs.parent / "shaders" / f"{key}.fs"
        layers.append(
            dict(
                type="sonic-visualiser",
                mode="isf-audio",
                id=key,
                bounds=[x, y, x + side, y + side],
                isf_audio=dict(
                    shader=dict(path=f"../shaders/{shader.name}", sha256=pin(shader)["sha256"]),
                    trusted_shader=True,
                    transition=dict(
                        start_image=dict(footage=dict(manifest=refs["outgoing"], edge="error")),
                        end_image=dict(
                            footage=dict(manifest=refs["incoming"], offset_seconds=IN_OFFSET, edge="loop")
                        ),
                        start_seconds=CUT_START,
                        duration_seconds=CUT_DURATION,
                    ),
                ),
            )
        )
    poster = inputs / f"{name}-board.png"
    bg.save(poster)
    rate = source["sample_rate"]
    path = inputs / f"{name}.json"
    write(
        path,
        dict(
            schema="framerudiments.project.v1",
            title="ISF Transitions",
            artist=source["artist"],
            width=w,
            height=h,
            fps=FPS,
            clock=clock,
            background=dict(image=pin(poster)),
            purpose="visualiser",
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            layers=layers,
            render_quality=dict(enabled=False),
        ),
    )
    return Project.load(path)


def qualify(output, local_master):
    output = output.resolve()
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, _, _, _, clock, source = source_inputs(inputs, local_master)
    refs = plates(inputs)
    shaders = output / "shaders"
    shaders.mkdir()
    for key, _ in ROWS:
        name = f"{key}.fs"
        shutil.copyfile(ROOT / "examples" / "isf-transitions" / name, shaders / name)
    shapes = {}
    ffmpeg, ffprobe = binaries()
    for name, size in (("widescreen", (1280, 1002)), ("portrait", (504, 1460))):
        p = project(inputs, name, size, audio, refs, clock, source)
        with closing(Compositor(p, layer_cache=False)) as comp:
            edge_samples = {0: 0.0, 120: 0.0, 180: 0.5, 240: 1.0, 419: 1.0}
            for index, progress in edge_samples.items():
                image = comp.frame(index)[0]
                crops = [image.crop(layer.bounds).tobytes() for layer in comp.layers]
                assert len(set(crops)) == (1 if progress in (0.0, 1.0) else len(ROWS))
                for layer in comp.frame_reports().values():
                    report = layer["isf_audio"]
                    assert abs(report["progress"] - progress) < 1e-9
                    assert report["transition_image_frames"] == {
                        "startImage": index * PLATE_FPS // FPS,
                        "endImage": (index * IN_FPS // FPS + 6) % 210,
                    }
            i = 180
            expected = comp.frame(i)[0]
            comp.frame(2)
            assert comp.frame(i)[0].tobytes() == expected.tobytes()
            expected.save(output / f"{name}.png")
            backend = comp.layers[0].isf.evidence["gl_renderer"]
            honeycomb = next(layer.isf for layer in comp.layers if layer.id == "honeycomb-glass")
            assert honeycomb.evidence["guard"]["record_types"] == {
                "GlassCell": ["horizontal", "vertical", "delay", "rim"],
            }
            zoom = next(layer.isf for layer in comp.layers if layer.id == "amber-zoom")
            assert zoom.evidence["guard"]["unrolled_radial_taps"] == 41
        with closing(Compositor(p, layer_cache=False)) as replay:
            assert replay.frame(i)[0].tobytes() == expected.tobytes()
        target = output / name
        render(p, target, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        video = target / "video.mp4"
        _, row = decode(video, ffmpeg, ffprobe)
        assert row["frames"] == 420 and row["fps"] == "60/1"
        shapes[name] = dict(row, pcm_sha256=audio_digest(ffmpeg, video), gl_renderer=backend)
    assert shapes["widescreen"]["pcm_sha256"] == shapes["portrait"]["pcm_sha256"]
    catalogue = inspect_bank(shaders)
    assert catalogue["matches"] == catalogue["total"] == len(ROWS)
    write(output / "catalogue.json", catalogue)
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.isf-transitions-gallery.v1",
            status="passed",
            source=source,
            footage=dict(outgoing=refs["outgoing"], incoming=refs["incoming"]),
            footage_fps=dict(outgoing=PLATE_FPS, incoming=IN_FPS),
            start_seconds=CUT_START,
            duration_seconds=CUT_DURATION,
            exact_endpoint_agreement=True,
            transitions=len(ROWS),
            exact_cold_seek=True,
            videos=shapes,
        ),
    )
    names = "".join(f'<li><a href="shaders/{key}.fs">{label.title()}</a></li>' for key, label in ROWS)
    (output / "index.html").write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ISF Transitions | FrameRudiments</title>
<style>
body{{background:#0e1528;color:#edf7ff;font:1rem/1.55 system-ui;max-width:62rem;margin:auto;padding:1rem}}
a{{color:#8fedde}}video{{display:block;width:100%}}.tall{{max-width:32rem}}
</style><main><h1>ISF Transitions</h1>
<p>A cool blue 24 fps dancer gives way to a warm 30 fps orbit plate. All {len(ROWS)} shaders receive the
same source-timed transition from seconds 2 to 4: dissolve, diagonal shutter, prism iris, persistent
echo ribbons, a rolling band of TV static, a phosphor afterimage, a prismatic smear, a magnetic tape tear, copper glass tiles, a flash across honeycomb glass, and an amber radial rush. The 60 fps exports play the same excerpt of
<i>Star Lights Glow (Mystery Liquid Kick)</i>.</p>
<video controls playsinline preload="none" poster="widescreen.png" src="widescreen/video.mp4"></video>
<section class="tall"><h2>Portrait layout</h2>
<video controls playsinline preload="none" poster="portrait.png" src="portrait/video.mp4"></video></section>
<h2>Reviewed local sources</h2><ul>{names}</ul>
<p><a href="catalogue.json">Static support</a> · <a href="evidence.json">Frame timing and native test evidence</a>
 · <a href="../">All visualisations</a></p></main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualify(args.output, args.local_master)
