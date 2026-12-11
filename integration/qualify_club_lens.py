"""Qualify Club Lens on original moving club plates and pinned music."""

import argparse
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import DROP, END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import BANDS, decode, pin, write

PLATE_FPS = 15
CASES = (("widescreen", 896, 504), ("portrait", 504, 896))
PROTECTED = [[0.18, 0.08, 0.82, 0.25], [0.33, 0.32, 0.67, 0.76]]


def stage_plate(size, frame, font_path):
    """Original 2D stage design with moving lamps, dancer and audience shapes."""
    w, h = size
    u = min(w, h)
    t = frame / PLATE_FPS

    def pos(xy):
        return tuple(round(q * axis) for q, axis in zip(xy, (w, h)))

    def box(coordinates):
        return [*pos(coordinates[:2]), *pos(coordinates[2:])]

    def poly(draw, coords, ink):
        draw.polygon([pos(pair) for pair in coords], fill=ink)

    def line(draw, coords, ink, width):
        draw.line([pos(pair) for pair in coords], fill=ink, width=max(1, round(u * width)))

    image = Image.new("RGBA", size, "#100e22")
    draw = ImageDraw.Draw(image)
    # Rear wall, floor grid and architecture are fixed to the plate camera.
    draw.rectangle(box((0.00, 0.57, 1, 1)), fill="#160e28")
    for k in range(7):
        y = 0.56 + 0.015 * k**1.6
        line(draw, [(0, y), (1, y)], "#303047", 0.003)
    for x in [0, 0.17, 0.33, 0.5, 0.67, 0.83, 1]:
        line(draw, [(0.5 + (x - 0.5) * 0.25, 0.54), (x, 1)], "#2b2542", 0.003)
    for x in [0.02, 0.12, 0.88, 0.98]:
        line(draw, [(x, 0.04), (x, 0.68)], "#272641", 0.011)
        for k in range(5):
            y = 0.17 + k * 0.102
            draw.rounded_rectangle(box((x - 0.011, y, x + 0.011, y + 0.027)), radius=2, fill="#5f405f")
    for k in range(8):
        x = 0.06 + 0.125 * k
        y = 0.035 + 0.02 * abs(x - 0.5)
        line(draw, [(x - 0.045, y), (x + 0.045, y)], "#725a7b", 0.004)

    lights = Image.new("RGBA", size)
    glow = ImageDraw.Draw(lights)
    for k, tint in enumerate([(104, 80, 185), (30, 146, 182), (205, 98, 120), (73, 100, 188)]):
        x = [0.08, 0.19, 0.81, 0.92][k]
        end = x * 0.69 + 0.18 + 0.10 * math.sin(t * (0.87 + 0.17 * k) + k)
        poly(
            glow, [(x - 0.012, 0.08), (x + 0.008, 0.08), (end + 0.20, 0.86), (end - 0.16, 0.86)], (*tint, 72)
        )
        glow.ellipse(box((x - 0.032, 0.054, x + 0.032, 0.106)), fill=(*tint, 193))
    image.alpha_composite(lights.filter(ImageFilter.GaussianBlur(u * 0.025)))
    draw = ImageDraw.Draw(image)
    rng = random.Random(11)
    for _ in range(76):
        x, y, shifted = rng.uniform(0.045, 0.955), rng.uniform(0.14, 0.80), rng.random() * 6
        amount = 0.30 + 0.70 * (0.5 + 0.5 * math.sin(t * (0.8 + shifted * 0.28) + shifted))
        dot = max(1, round(u * 0.0045 * amount))
        px, py = pos((x, y))
        draw.ellipse(
            (px - dot, py - dot, px + dot, py + dot),
            fill=(int(120 * amount), int(135 * amount), int(185 * amount), 255),
        )

    # Original title card and DJ silhouette, inside explicit protection cores.
    title_font = ImageFont.truetype(str(font_path), max(1, round(u * 0.041)))
    meta_font = ImageFont.truetype(str(font_path), max(1, round(u * 0.021)))
    draw.rounded_rectangle(
        box((0.257, 0.103, 0.743, 0.224)),
        radius=round(u * 0.014),
        fill="#0a0b20",
        outline="#59617d",
        width=max(1, round(u * 0.002)),
    )
    draw.text(
        pos((0.5, 0.142)), "STAR LIGHTS GLOW", font=title_font, fill="#f1f5f8", anchor="mm", stroke_width=0
    )
    draw.text(pos((0.5, 0.192)), "BASS BEN & FRIENDS", font=meta_font, fill="#b6bbc9", anchor="mm")
    lift = 0.031 * math.sin(t * 4.8)
    head = (0.505 + 0.013 * math.sin(t * 2.8), 0.433 + 0.012 * math.sin(t * 4.4))
    x, y = head
    draw.ellipse(
        box((x - 0.050, y - 0.055, x + 0.050, y + 0.061)),
        fill="#11152b",
        outline="#a397b4",
        width=max(1, round(u * 0.004)),
    )
    draw.arc(
        box((x - 0.042, y - 0.061, x + 0.043, y + 0.051)),
        180,
        360,
        fill="#b0a6b7",
        width=max(1, round(u * 0.006)),
    )
    poly(
        draw,
        [
            (x - 0.020, y + 0.043),
            (x + 0.024, y + 0.043),
            (0.56, 0.51),
            (0.582, 0.631),
            (0.431, 0.635),
            (0.442, 0.532),
        ],
        "#111428",
    )
    line(draw, [(x - 0.032, y + 0.048), (0.445, 0.54), (0.410, 0.622)], "#7e6c91", 0.009)
    line(draw, [(x + 0.028, y + 0.054), (0.56, 0.538), (0.595, 0.579 + lift)], "#b29db8", 0.012)
    draw.ellipse(box((0.584, 0.570 + lift, 0.606, 0.592 + lift)), fill="#bfabbe")
    # Desk LEDs create real changes to protected pixels over time.
    draw.rounded_rectangle(
        box((0.347, 0.608, 0.653, 0.728)),
        radius=round(u * 0.011),
        fill="#18172a",
        outline="#75829a",
        width=max(1, round(u * 0.003)),
    )
    draw.rectangle(box((0.37, 0.632, 0.63, 0.652)), fill="#262c45")
    for k in range(8):
        x = 0.377 + 0.035 * k
        bright = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(t * 5.8 + k * 1.45))
        line(
            draw,
            [(x, 0.672), (x, 0.703)],
            (round(140 * bright), round(190 * bright), round(228 * bright), 255),
            0.008,
        )

    # Foreground audience silhouettes, deliberately outside the performer core.
    for k in range(8):
        x = 0.035 + 0.132 * k + 0.011 * math.sin(t * 2.5 + k)
        y = 0.869 + 0.035 * math.sin(t * 3.3 + k * 0.85)
        draw.ellipse(
            box((x - 0.045, y - 0.052, x + 0.045, y + 0.059)), fill="#15162b", outline="#685b81", width=1
        )
        poly(draw, [(x - 0.033, y + 0.03), (x + 0.036, y + 0.03), (x + 0.079, 1), (x - 0.081, 1)], "#0c0e21")
    return image.convert("RGB")


def make_plates(root, key, size, font, *, plate_fn=stage_plate):
    folder = root / f"{key}-plates"
    folder.mkdir()
    rows = []
    for i in range(round((END - START) * PLATE_FPS)):
        path = folder / f"frame-{i:03d}.png"
        plate_fn(size, i, font).save(path, compress_level=2)
        rows.append(pin(path))
    manifest = folder / "frames.json"
    write(
        manifest,
        dict(
            schema="framerudiments.video-frames.v1", width=size[0], height=size[1], fps=PLATE_FPS, frames=rows
        ),
    )
    return dict(path=f"{folder.name}/{manifest.name}", sha256=pin(manifest)["sha256"])


def make_projects(root, local_master, font):
    audio, recording, cues, _, clock, source = source_inputs(root, local_master)
    source["clip_art"] = "Original procedural lamps, performer silhouette and title; no stock footage"
    source["club_lens_transients"] = (
        "Filtered master-band peaks, not isolated stems, and estimated beat-grid pulses"
    )
    source["plate_fps"] = PLATE_FPS
    rate = source["sample_rate"]
    template = dict(
        schema="framerudiments.project.v1",
        title="Star Lights Glow: Club Lens",
        artist=source["artist"],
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
        cues=pin(cues),
        background=dict(colour="#080d1c"),
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
    )
    examples, controls = {}, {}
    source["footage_manifest_sha256"] = {}
    for key, width, height in CASES:
        manifest = make_plates(root, key, (width, height), font)
        source["footage_manifest_sha256"][key] = manifest["sha256"]
        active = deepcopy(template)
        active.update(
            width=width,
            height=height,
            layers=[
                dict(
                    id="club",
                    type="sonic-visualiser",
                    mode="club-lens",
                    bounds=[0, 0, width, height],
                    palette=["#78dbed", "#a695fa", "#df82ac", "#f4e6ff"],
                    spectrum=dict(file=pin(recording), bands=BANDS, gain=1.6),
                    peaks=[
                        dict(
                            name="Low",
                            file=pin(recording),
                            axis="low_peak",
                            threshold=0.74,
                            minimum_gap_seconds=0.18,
                        )
                    ],
                    lifetime_seconds=0.85,
                    club_lens=dict(
                        footage=dict(manifest=manifest, offset_seconds=0, edge="hold", fit="cover"),
                        protected=PROTECTED,
                        feather=0.023,
                        trigger="both",
                        beat_grid=dict(subdivision=1),
                        sweep_seconds=0.60,
                        beam_width=0.10,
                        reactive=True,
                    ),
                    stage_track=dict(
                        default=dict(grade=0.28, hue=0, beam=0.7),
                        cues={"Drop": dict(state=dict(grade=0.60, hue=1, beam=0.9), transition_seconds=0.35)},
                    ),
                ),
            ],
        )
        clean = deepcopy(active)
        clean["layers"][0]["club_lens"]["reactive"] = False
        clean["layers"][0]["stage_track"] = dict(default=dict(grade=0, hue=0, beam=0))
        for target, tag, data in [(examples, key, active), (controls, key + "-clean", clean)]:
            path = root / f"{tag}.json"
            write(path, data)
            target[key] = Project.load(path)
    return examples, controls, source


def protected_patches(image):
    for x0, y0, x1, y1 in PROTECTED:
        # Exclude prescribed feathering, and measure the intended protection core.
        pad = 0.048
        yield image.crop(
            (
                round(image.width * (x0 + pad)),
                round(image.height * (y0 + pad)),
                round(image.width * (x1 - pad)),
                round(image.height * (y1 - pad)),
            )
        ).tobytes()


def inspect(examples, controls, output):
    drop = round((DROP - START) * FPS)
    frames = sorted({0, drop - 1, drop, drop + 1, drop + 27, *range(5, round((END - START) * FPS), 11)})
    proof = {}
    shared = None
    for key, project in examples.items():
        results, footage, protected, off_pixels, seeks, triggers = {}, set(), set(), set(), {}, set()
        with (
            closing(Compositor(project, layer_cache=False)) as layer,
            closing(Compositor(controls[key], layer_cache=False)) as control,
        ):
            for i in frames:
                active = layer.frame(i)[0]
                clean = control.frame(i)[0]
                frame_row = layer.frame_reports()["club"]
                result = frame_row["club_lens"]
                control_row = control.frame_reports()["club"]["club_lens"]
                assert result["footage_frame"] == control_row["footage_frame"] == i * PLATE_FPS // FPS
                assert tuple(map(tuple, result["protected"])) == tuple(map(tuple, PROTECTED))
                assert result["reactive"] and not control_row["reactive"]
                assert not control_row["active_sweeps"]
                assert all(
                    row["source_seconds"] <= frame_row["source_seconds"] + 1e-8
                    for row in frame_row["active_peaks"]
                )
                footage.add(result["footage_frame"])
                patches = tuple(protected_patches(active))
                assert patches == tuple(protected_patches(clean)), (key, i, "Protected pixels changed")
                protected.add(sha256(b"".join(patches)).hexdigest())
                if active.tobytes() != clean.tobytes():
                    off_pixels.add(i)
                seeks[i] = sha256(active.tobytes()).hexdigest()
                results[i] = result
                for sweep in result["active_sweeps"]:
                    triggers.add(sweep["trigger"])
                    assert sweep["source_seconds"] <= frame_row["source_seconds"] + 1e-8
                    assert 0 <= sweep["progress"] < 1
                if key == "widescreen" and i == drop + 27:
                    active.save(output / "poster.png")
            assert sha256(layer.frame(drop)[0].tobytes()).hexdigest() == seeks[drop]
        with closing(Compositor(project, layer_cache=False)) as cold:
            assert sha256(cold.frame(drop + 27)[0].tobytes()).hexdigest() == seeks[drop + 27]
        assert len(footage) >= 20 and len(protected) >= 15, "Genuine moving protected footage required"
        assert len(off_pixels) >= 15 and triggers == {"beat", "peak"}
        assert results[drop - 1]["stage"]["name"] != "Drop"
        assert results[drop]["stage"]["name"] == "Drop"
        assert results[drop]["stage"]["cue_seconds"] == DROP
        signature = [(r["footage_frame"], r["stage"], r["active_sweeps"]) for r in results.values()]
        if shared is None:
            shared = signature
        else:
            assert shared == signature, "Source footage or effect timing changed by aspect"
        proof[key] = dict(
            protected_cores_exact_on_sampled_frames=True,
            protected_content_hashes=len(protected),
            distinct_footage_frames=len(footage),
            unprotected_changed_frames=sorted(off_pixels),
            exact_drop_cue=results[drop]["stage"],
            after_drop_snapshot=results[drop + 27],
            observed_sweep_triggers=sorted(triggers),
            deterministic_cold_seek=True,
        )
    return dict(sampled_frames=frames, drop_frame=drop, protected_rectangles=PROTECTED, aspects=proof)


def qualify(output, local_master, font):
    temporary_preflight(output.parent)
    output.mkdir()
    examples, controls, source = make_projects(output / "inputs", local_master, font)
    proof = inspect(examples, controls, output)
    ffmpeg, ffprobe = binaries()
    videos = {}
    for key, project in examples.items():
        render(
            project,
            output / key,
            ffmpeg=ffmpeg,
            ffprobe=ffprobe,
            preset="veryfast",
            crf=18,
            chunked=False,
            layer_cache=False,
        )
        video = output / key / "video.mp4"
        _, receipt = decode(video, ffmpeg, ffprobe)
        assert receipt["frames"] == round((END - START) * FPS)
        media = next(s for s in probe(video, ffprobe)["streams"] if s["codec_type"] == "video")
        assert (media["width"], media["height"]) == (project.width, project.height)
        receipt.update(size=[project.width, project.height], pcm_sha256=audio_digest(ffmpeg, video))
        videos[key] = receipt
    assert len({r["pcm_sha256"] for r in videos.values()}) == 1
    result = dict(
        schema="framerudiments.club-lens-gallery.v1",
        status="passed",
        source=source,
        videos=videos,
        identical_pcm=True,
        **proof,
    )
    write(output / "evidence.json", result)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(result), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Club Lens · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#081224;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e9ea}p{max-width:77ch}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}
.portrait{max-width:360px}
</style>
<h1>Club Lens</h1>
<p>Colour and light sweeps respond to <em>Star Lights Glow (Mystery Liquid Kick)</em>
around a moving performer silhouette and title. The animated stage plate is original
procedural art. The title and performer cores are protected from the effect; only
the surroundings are graded and swept.</p>
<section><h2>Native widescreen</h2><video controls playsinline preload="metadata" poster="poster.png"
 src="widescreen/video.mp4" aria-label="Club Lens in widescreen"></video></section>
<section class="portrait"><h2>Native portrait</h2>
<video controls playsinline preload="metadata" src="portrait/video.mp4" aria-label="Club Lens in portrait"></video>
</section>
<p>Sweeps follow estimated beat anchors and filtered master peaks, not isolated stems.
The visual Drop cue is authored for this demonstration. Both outputs use the same unretimed
audio. The software licence does not relicense the music.</p>
<p><a href="evidence.json">Motion, protection and audio checks</a> · <a href="../">All visualisations</a></p>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--master", type=Path, help="Use an exact local copy of the pinned StemLab demo master"
    )
    parser.add_argument(
        "--font",
        type=Path,
        default=Path(
            os.environ.get("FRAMERUDIMENTS_TEST_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        ),
    )
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master, args.font)
