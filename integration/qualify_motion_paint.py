"""Motion Paint A/B on original animated artwork with estimated pixel motion."""

import argparse
from contextlib import closing
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_club_footage import write_footage_manifest
from framerudiments.sonic_motion_flow import prepare
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

PLATE_FPS = 24
SIZE = (224, 224)
PALETTE = ["#ffbe96", "#b351ee", "#48518b", "#fff4b8"]


def dancer(index):
    w, h = SIZE
    t = index / PLATE_FPS
    plate = Image.new("RGB", SIZE, "#090f22")
    draw = ImageDraw.Draw(plate)
    for x in range(14, w, 14):
        draw.line((x, 0, x, h), fill="#121b32")
    for y in range(14, h, 14):
        draw.line((0, y, w, y), fill="#121b32")
    draw.ellipse((17, 17, 206, 206), outline="#263351")
    draw.ellipse((24, 24, 199, 199), outline="#182743")
    cx = 112 + 14 * math.sin(t * 1.9)
    cy = 92 + 8 * math.cos(t * 2.4)
    # Low-luma body shapes are deliberately below the deposition threshold.
    draw.polygon(
        [(cx - 31, cy + 8), (cx + 32, cy + 6), (cx + 21, 168), (cx - 19, 168)],
        fill="#192b50",
        outline="#46547d",
        width=2,
    )
    draw.ellipse((cx - 13, cy - 30, cx + 14, cy - 4), fill="#1d3159", outline="#50608a", width=2)
    for side, delta in ((-1, 0), (1, 1.65)):
        orbit = t * 2.55 + delta
        hx = cx + side * (62 + 29 * math.cos(orbit))
        hy = cy + 16 + 62 * math.sin(orbit)
        shoulder = (cx + side * 28, cy + 15)
        elbow = ((shoulder[0] + hx) / 2 + side * 11, (shoulder[1] + hy) / 2 + 12)
        draw.line([shoulder, elbow, (hx, hy)], fill="#394a75", width=10, joint="curve")
        base = "#32869c" if side == -1 else "#976ac7"
        draw.rounded_rectangle(
            (hx - 12, hy - 10, hx + 12, hy + 10), radius=6, fill=base, outline="#e9efff", width=2
        )
        for column in (-6, 0, 6):
            draw.line((hx + column, hy - 5, hx + column, hy + 5), fill="#ebf8ff", width=2)
        draw.ellipse((hx - 5, hy - 4, hx + 5, hy + 4), fill="#fcf9e9")
    return plate


def prepare_assets(inputs):
    frames = inputs / "plate"
    frames.mkdir()
    for index in range(round((END - START) * PLATE_FPS)):
        dancer(index).save(frames / f"{index:08d}.png")
    manifest = Path(write_footage_manifest(frames, PLATE_FPS)["path"])
    flow = prepare(manifest, inputs / "flow")
    return dict(path=manifest.relative_to(inputs).as_posix(), sha256=pin(manifest)["sha256"]), dict(
        path=flow.relative_to(inputs).as_posix(), sha256=pin(flow)["sha256"]
    )


def project(inputs, name, size, audio, peak, clock, source, footage, flow):
    w, h = size
    bg = Image.new("RGB", size, "#0a101d")
    d = ImageDraw.Draw(bg)
    d.text((23, 18), "MOTION PAINT", font=ImageFont.load_default(size=31), fill="#f2eefb")
    d.text(
        (24, 61),
        "STAR LIGHTS GLOW  /  FOLLOW THE GLOVES",
        font=ImageFont.load_default(size=14),
        fill="#a693bb",
    )
    side = 355 if w > h else 319
    offsets = [(45, 117), (496, 117)] if w > h else [(92, 132), (92, 523)]
    layers = []
    for index, ((x, y), title) in enumerate(zip(offsets, ("01 / MOTION-FOLLOWING PAINT", "02 / FADE ONLY"))):
        d.rounded_rectangle(
            (x - 12, y - 31, x + side + 12, y + side + 9), radius=16, fill="#17162a", outline="#3b3251"
        )
        d.text((x, y - 24), title, font=ImageFont.load_default(size=15), fill="#e4c8f4")
        layers.append(
            dict(
                id=("flow", "static")[index],
                type="sonic-visualiser",
                mode="motion-paint",
                bounds=[x, y, x + side, y + side],
                palette=PALETTE,
                peaks=[
                    dict(
                        name="Low", file=pin(peak), axis="low_peak", threshold=0.73, minimum_gap_seconds=0.19
                    )
                ],
                motion_paint=dict(
                    footage=footage,
                    flow=flow,
                    transport=1.12 if not index else 0,
                    half_life=0.34,
                    deposit=0.18,
                    threshold=0.31,
                    motion_floor=0.25,
                    plate_gain=0.48,
                    peak_gain=0.88,
                    peak_release=0.19,
                ),
            )
        )
    board = inputs / f"{name}.png"
    bg.save(board)
    rate = source["sample_rate"]
    path = inputs / f"{name}.json"
    write(
        path,
        dict(
            schema="framerudiments.project.v1",
            title="Motion Paint",
            artist=source["artist"],
            width=w,
            height=h,
            purpose="visualiser",
            fps=FPS,
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            clock=clock,
            background=dict(image=pin(board)),
            layers=layers,
            render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
        ),
    )
    return Project.load(path)


def qualify(output, local_master):
    output = output.resolve()
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, peak, _, _, clock, source = source_inputs(inputs, local_master)
    footage, flow = prepare_assets(inputs)
    ffmpeg, ffprobe = binaries()
    rows = {}
    for name, size in (("widescreen", (896, 504)), ("portrait", (504, 896))):
        p = project(inputs, name, size, audio, peak, clock, source, footage, flow)
        checked = []
        with closing(Compositor(p, layer_cache=False)) as comp:
            arms = [layer.paint for layer in comp.layers]
            assert arms[0].flow is arms[1].flow
            different = 0
            for i in range(0, p.frame_count, 5):
                comp.frame(i)
                data = comp.frame_reports()
                a, b = (data[k]["motion_paint"] for k in ("flow", "static"))
                assert a["footage_frame"] == b["footage_frame"] == i * PLATE_FPS // FPS
                assert a["peak_envelope"] == b["peak_envelope"]
                different += arms[0].current[1].tobytes() != arms[1].current[1].tobytes()
                checked.append(
                    dict(
                        frame=i,
                        plate_frame=a["footage_frame"],
                        peak=a["peak_envelope"],
                        following_mass=a["paint_mass"],
                        fading_mass=b["paint_mass"],
                    )
                )
            assert different >= 70 and any(r["peak"] > 0.5 for r in checked)
            poster = comp.frame(288)[0]
            poster.save(output / f"{name}.png")
            comp.frame(2)
            assert comp.frame(288)[0].tobytes() == poster.tobytes()
        with closing(Compositor(p, layer_cache=False)) as clean:
            assert clean.frame(288)[0].tobytes() == poster.tobytes()
        folder = output / name
        render(p, folder, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        video = folder / "video.mp4"
        _, receipt = decode(video, ffmpeg, ffprobe)
        assert receipt["frames"] == 420 and receipt["fps"] == "60/1"
        rows[name] = dict(
            receipt, samples=checked, motion_changed_samples=different, pcm_sha256=audio_digest(ffmpeg, video)
        )
    assert rows["widescreen"]["pcm_sha256"] == rows["portrait"]["pcm_sha256"]
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.motion-paint-gallery.v1",
            status="passed",
            source=source,
            footage=footage,
            flow=flow,
            paint_plate_fps=PLATE_FPS,
            videos=rows,
            cold_seek_exact=True,
            original_procedural_footage=True,
        ),
    )
    (output / "index.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Motion Paint | FrameRudiments</title>
<style>
body{background:#0a101d;color:#f2eafb;font:1rem/1.55 system-ui;max-width:58rem;margin:auto;padding:1rem}
video{display:block;width:100%} .portrait{max-width:31rem} a{color:#f5abf0}
</style><main><h1>Motion Paint</h1>
<p>The same animated dancer, paint source and filtered low-band peaks in both panels.
On the left, estimated pixel motion carries the paint; on the right, old
paint stays where it landed and just fades. The original
<i>Star Lights Glow (Mystery Liquid Kick)</i> stereo audio plays under both.</p>
<video controls playsinline preload="none" poster="widescreen.png" src="widescreen/video.mp4"></video>
<section class="portrait"><h2>Native portrait comparison</h2>
<video controls playsinline preload="none" poster="portrait.png" src="portrait/video.mp4"></video></section>
<p><a href="evidence.json">Read timing and flow evidence</a> · <a href="../">All visualisations</a></p>
</main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualify(args.output, args.local_master)
