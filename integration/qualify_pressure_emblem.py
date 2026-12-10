"""Verify Pressure Emblem in two aspect ratios and with reactivity bypassed."""

import argparse
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from importlib.metadata import version
import json
import math
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_sonic_visualisers import (
    ASSETS,
    BANDS,
    STEMLAB_COMMIT,
    STEMLAB_RELEASE,
    acquire,
    decode,
    pin,
    write,
)
from demo_sprite_music_sync import rhythm

FPS = 60
START, END = 17.0, 24.0
BUILD, DROP = 18.0, 20.5
KEY = "star-lights"
CASES = (
    ("widescreen", "Widescreen, reactivity on", 896, 504, True),
    ("portrait", "Portrait, reactivity on", 504, 896, True),
    ("unreactive", "Widescreen, reactivity off", 896, 504, False),
)


def star_art(path):
    """Original asymmetrically tilted enamel star, drawn only with geometry."""
    tile = Image.new("RGBA", (560, 560))
    draw = ImageDraw.Draw(tile)
    points = []
    for i in range(10):
        theta = math.tau * i / 10 - 1.43
        radius = (231 if i % 2 == 0 else 108) * (1 + 0.08 * math.sin(i * 2.4))
        points.append((280 + radius * math.cos(theta), 280 + radius * math.sin(theta)))
    draw.polygon(points, fill="#d5e6ff")
    for i in range(0, 10, 2):
        p, q, r = points[i - 1], points[i], points[(i + 1) % 10]
        draw.polygon([p, q, (276, 279)], fill="#e9f2ff")
        draw.polygon([q, r, (276, 279)], fill="#99b5eb")
    draw.line([*points, points[0]], fill="#f2f7ff", width=7, joint="curve")
    draw.ellipse((266, 267, 286, 287), fill="#ebf6ff")
    tile.resize((280, 280), Image.Resampling.LANCZOS).save(path)


def source_inputs(root, local_master, *, expanded_percussion=False):
    import soundfile as sf
    from dancerudiments_authoring.recording import write_recording
    from stemlab.analysis.rudiment_recordings import AxisSpec, EnvelopeBank, fourier_axes

    if version("danceflow-stemlab") != STEMLAB_RELEASE:
        raise RuntimeError(f"Expected StemLab {STEMLAB_RELEASE}")
    title, artist, remote, digest, _, known = ASSETS[KEY]
    root.mkdir()
    audio = root / "master.mp3"
    if local_master is None:
        acquire(audio, remote, digest, None)
    else:
        with local_master.open("rb") as stream:
            raw = stream.read(20 * 1024 * 1024 + 1)
        if len(raw) > 20 * 1024 * 1024 or sha256(raw).hexdigest() != digest:
            raise ValueError("Local audio does not match the pinned Star Lights Glow master")
        audio.write_bytes(raw)
    rate = sf.info(audio).samplerate
    clock, tempo, origin, grid = rhythm(root, audio, START, KEY, known, None)
    bank = EnvelopeBank(
        [audio],
        bpm=tempo,
        bpm_source=clock["authority"],
        bpm_status="estimated",
        beat_zero_seconds=origin,
        phase_status="estimated",
        start_seconds=START - 1,
        end_seconds=END + 0.5,
    )
    axes = [
        AxisSpec("low_peak", audio, high_pass=38, low_pass=165),
        *fourier_axes(audio, bands=18, fft_size=4096, minimum=35, maximum=9000, spacing="log"),
    ]
    if expanded_percussion:
        axes.extend((
            AxisSpec("snare_peak", audio, high_pass=350, low_pass=2500),
            AxisSpec("hat_peak", audio, high_pass=5200, low_pass=11000),
            AxisSpec("vocal_band", audio, high_pass=700, low_pass=3400),
        ))
    recording = root / "stemlab.json"
    write_recording(
        recording, bank.compose(axes, name="pressure_emblem_star_lights", normalization="per-axis")
    )
    bank.verify_sources()
    cues = root / "structure.lrc"
    cues.write_text(f"[00:{BUILD:05.2f}]Build\n[00:{DROP:05.2f}]Drop\n", encoding="utf-8")
    star = root / "star.png"
    star_art(star)
    source = dict(
        title=title,
        artist=artist,
        source_path=remote,
        source_sha256=digest,
        sample_rate=rate,
        source_seconds=[START, END],
        stemlab_release=STEMLAB_RELEASE,
        stemlab_fixture_commit=STEMLAB_COMMIT,
        analysis_sha256=pin(recording)["sha256"],
        beat_grid_sha256=pin(grid)["sha256"],
        cue_sha256=pin(cues)["sha256"],
        visual_cues="Authored demonstration cue points, not an approved section map",
        beat_phase="Estimated CPU grid aligned to the original audio; no audio timing changed",
    )
    return audio, recording, cues, star, clock, source


def make_projects(root, local_master):
    audio, recording, cues, star, clock, source = source_inputs(root, local_master)
    rate = source["sample_rate"]
    template = dict(
        schema="framerudiments.project.v1",
        title="Star Lights Glow: Pressure Emblem",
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
        background=dict(colour="#081024"),
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
    )
    projects = {}
    for key, _, width, height, reactive in CASES:
        data = deepcopy(template)
        data.update(
            width=width,
            height=height,
            layers=[
                dict(
                    id="emblem",
                    type="sonic-visualiser",
                    mode="pressure-emblem",
                    bounds=[0, 0, width, height],
                    palette=["#6ce9e8", "#a28df3", "#8cb6fa", "#dee9ff"],
                    spectrum=dict(file=pin(recording), bands=BANDS, gain=1.65),
                    peaks=[
                        dict(
                            name="Low",
                            file=pin(recording),
                            axis="low_peak",
                            threshold=0.75,
                            minimum_gap_seconds=0.13,
                        )
                    ],
                    lifetime_seconds=0.72,
                    emblem=dict(
                        asset=pin(star),
                        scale=0.46,
                        position=[0.5, 0.5],
                        reactive=reactive,
                        kick_lanes=["Low"],
                        beat=dict(subdivision_beats=1, release=0.18),
                    ),
                    stage_track=dict(
                        default=dict(rim=0.55, field=0.25, spread=0.8, pressure=0.55),
                        cues={
                            "Build": dict(transition_seconds=0.4, state=dict(field=0.7)),
                            "Drop": dict(transition_seconds=0.3, state=dict(field=1.6, spread=1.55)),
                        },
                    ),
                ),
            ],
        )
        path = root / f"{key}.json"
        write(path, data)
        projects[key] = Project.load(path)
    return projects, source


def inspect(projects, output):
    cues = (round((BUILD - START) * FPS), round((DROP - START) * FPS))
    samples = sorted(
        {0, *range(7, round((END - START) * FPS), 15), *(f + d for f in cues for d in (-1, 0, 1, 30))}
    )
    frames, reports = {}, {}
    for key, project in projects.items():
        frames[key], reports[key] = {}, {}
        with closing(Compositor(project, layer_cache=False)) as comp:
            for i in samples:
                image, _ = comp.frame(i)
                row = comp.frame_reports()["emblem"]
                assert abs(row["source_seconds"] - (START + i / FPS)) < 1e-8
                report = row["emblem"]
                x0, y0, x1, y1 = report["protected_bounds"]
                assert 0 <= x0 < x1 <= project.width and 0 <= y0 < y1 <= project.height
                assert ((x0 + x1) / 2, (y0 + y1) / 2) == (project.width / 2, project.height / 2)
                assert report["reactive"] == (key != "unreactive")
                assert report["stage"]["name"] in ("Default", "Build", "Drop")
                reports[key][i] = report
                frames[key][i] = sha256(image.tobytes()).hexdigest()
                if key == "widescreen" and i == cues[1] + 30:
                    image.save(output / "poster.png")
            assert sha256(comp.frame(cues[1])[0].tobytes()).hexdigest() == frames[key][cues[1]]
        with closing(Compositor(project, layer_cache=False)) as cold:
            assert sha256(cold.frame(cues[1])[0].tobytes()).hexdigest() == frames[key][cues[1]]
    wide = reports["widescreen"]
    for key, rows in reports.items():
        assert rows[cues[0] - 1]["stage"] == wide[cues[0] - 1]["stage"]
        assert rows[cues[0]]["stage"]["name"] == "Build"
        assert rows[cues[1] - 1]["stage"]["name"] == "Build"
        assert rows[cues[1]]["stage"]["name"] == "Drop"
        assert all(rows[i]["stage"] == wide[i]["stage"] for i in samples)
    for i in samples:
        disabled = reports["unreactive"][i]
        assert disabled["protected_bounds"] == reports["widescreen"][i]["protected_bounds"]
        assert not any(disabled["low_mid_high"]) and not disabled["waves"] and disabled["beat"] == 0
    assert any(wide[i]["waves"] for i in samples), "The real master must produce a low-peak wave"
    assert len({tuple(wide[i]["low_mid_high"]) for i in samples}) >= 8
    differing = [i for i in samples if frames["widescreen"][i] != frames["unreactive"][i]]
    assert len(differing) >= 10, "The on/off control comparison must visibly differ without changing the cues"
    return dict(
        authored_cues={
            "Build": {"source_seconds": BUILD, "frame": cues[0]},
            "Drop": {"source_seconds": DROP, "frame": cues[1]},
        },
        samples=samples,
        on_off_differing_frames=differing,
        same_stages_across_variants=True,
        deterministic_cold_seek=True,
        viewport_and_protected_emblem_bounds_verified=True,
        drop_cue={key: reports[key][cues[1]] for key in reports},
        drop_detail={key: reports[key][cues[1] + 30] for key in reports},
    )


def audio_digest(ffmpeg, video):
    raw = subprocess.check_output(
        [ffmpeg, "-v", "error", "-i", str(video), "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "s16le", "-"]
    )
    assert raw
    return sha256(raw).hexdigest()


def comparison(output, ffmpeg, ffprobe, expected_hash):
    """Create a labelled side-by-side trim from the two already-qualified encodes."""
    path = output / "comparison.mp4"
    banner = Image.new("RGB", (1792, 52), "#081024")
    draw = ImageDraw.Draw(banner)
    font = ImageFont.load_default(size=24)
    draw.text((18, 11), "REACTIVE  /  BANDS + BEAT + LOW PEAKS", fill="#dffaff", font=font)
    draw.text((914, 11), "REACTIVITY OFF  /  SAME SOUND + CUES", fill="#e8e2ff", font=font)
    labels = output / "inputs" / "comparison-labels.png"
    banner.save(labels)
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(output / "widescreen" / "video.mp4"),
            "-i",
            str(output / "unreactive" / "video.mp4"),
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-i",
            str(labels),
            "-filter_complex",
            "[0:v][1:v]hstack=inputs=2:shortest=1[video];"
            "[2:v]format=yuv420p[banner];[banner][video]vstack=inputs=2:shortest=1[stack]",
            "-map",
            "[stack]",
            "-map",
            "0:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(path),
        ],
        check=True,
    )
    _, receipt = decode(path, ffmpeg, ffprobe)
    assert receipt["frames"] == round((END - START) * FPS) and path.stat().st_size < 20 * 1024 * 1024
    assert audio_digest(ffmpeg, path) == expected_hash
    return receipt


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    projects, source = make_projects(output / "inputs", local_master)
    proof = inspect(projects, output)
    ffmpeg, ffprobe = binaries()
    videos = {}
    for key, project in projects.items():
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
    assert len({video["pcm_sha256"] for video in videos.values()}) == 1, "Control changed decoded audio"
    comparison_proof = comparison(output, ffmpeg, ffprobe, videos["widescreen"]["pcm_sha256"])
    result = dict(
        schema="framerudiments.pressure-emblem-gallery.v1",
        status="passed",
        source=source,
        videos=videos,
        identical_pcm=True,
        comparison=comparison_proof,
        **proof,
    )
    write(output / "evidence.json", result)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(result), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pressure Emblem · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#081024;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#6ce9e8}p{max-width:77ch}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}
.wide{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:1em}
.portrait{max-width:360px}
</style>
<h1>Pressure Emblem</h1>
<p>An original star silhouette responds to the bass and spectrum of
<em>Star Lights Glow (Mystery Liquid Kick)</em> by Bass Ben &amp; Friends, a bundled StemLab demo.
Compare the same wide shot with reactivity on and off, then see the native portrait framing.</p>
<section><h2>Locked A/B comparison</h2>
<video controls playsinline preload="metadata" src="comparison.mp4"
 aria-label="Synchronized comparison, reactivity on at left and off at right"></video></section>
<div class="wide">
<section><h2>Wide · reactive</h2><video controls playsinline preload="metadata" poster="poster.png"
 src="widescreen/video.mp4" aria-label="Wide pressure emblem with music reactivity"></video></section>
<section><h2>Wide · reactivity off</h2><video controls playsinline preload="metadata"
 src="unreactive/video.mp4" aria-label="Wide pressure emblem using the same cues without music reactivity"></video></section>
</div><section class="portrait"><h2>Portrait · reactive</h2>
<video controls playsinline preload="metadata" src="portrait/video.mp4" aria-label="Portrait pressure emblem"></video>
</section>
<p>The two cue points are authored for this demonstration; beat phase is estimated.
All videos contain the same excerpt and decoded audio. The software licence does not relicense the music.</p>
<p><a href="evidence.json">Source, cue, render and audio checks</a> · <a href="../">All visualisations</a></p>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--master", type=Path, help="Use an exact local copy of the pinned StemLab demo master"
    )
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master)
