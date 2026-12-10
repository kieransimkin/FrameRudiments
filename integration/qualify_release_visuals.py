"""Build a four-up gallery using the existing, qualified native renderer outputs."""

import argparse
from fractions import Fraction
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import CASES, END, FPS, START, audio_digest

PANELS = (
    ("pressure-emblem", "Pressure Emblem", "Bass moves the rim; the central mark stays put.", "#93ddff"),
    ("infinity-shutters", "Infinity Shutters", "The tunnel holds, then opens again at the drop.", "#c6a9ff"),
    (
        "circuit-atlas",
        "Circuit Atlas",
        "New pulses switch routes; pulses already in flight carry on.",
        "#ffcf83",
    ),
    ("club-lens", "Club Lens", "Local light sweeps around the protected subject and title.", "#ffabba"),
)
LAYOUTS = {name: (width, height) for name, _, width, height, reactive in CASES if reactive}
SOURCE_FIELDS = (
    "title",
    "artist",
    "source_sha256",
    "sample_rate",
    "source_seconds",
    "stemlab_release",
    "stemlab_fixture_commit",
    "beat_grid_sha256",
    "analysis_sha256",
)
CUES = (
    (18, "Build: Pressure Emblem and Infinity Shutters change state."),
    (19.35, "Hold: the Infinity Shutters tunnel stops moving."),
    (20.5, "Drop: the shutters resume, the emblem opens up, and Club Lens shifts colour."),
    (21.5, "Reroute: Circuit Atlas sends new pulses down the alternate paths."),
)
FRAME_COUNT = round((END - START) * FPS)
GAP, LABEL = 12, 48


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_receipts(site):
    receipts = {}
    for slug, *_ in PANELS:
        receipt = json.loads((site / slug / "evidence.json").read_text(encoding="utf-8"))
        require(
            receipt["status"] == "passed" and receipt["schema"] == f"framerudiments.{slug}-gallery.v1",
            f"{slug}: not a qualified native gallery receipt",
        )
        receipts[slug] = receipt
    sources = {slug: {key: row["source"][key] for key in SOURCE_FIELDS} for slug, row in receipts.items()}
    first = next(iter(sources.values()))
    require(first["source_seconds"] == [START, END], "Unexpected source excerpt")
    for slug, source in sources.items():
        require(source == first, f"{slug}: source or analysis provenance mismatch")
    return receipts, first


def check_media(ffprobe, path, size, sample_rate, *, duration=END - START):
    frames = round(duration * FPS)
    raw = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_streams",
            "-show_frames",
            "-show_entries",
            "frame=media_type,best_effort_timestamp:"
            "stream=codec_type,width,height,time_base,start_pts,duration_ts,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ]
    )
    info = json.loads(raw)
    require(
        [s["codec_type"] for s in info["streams"]] == ["video", "audio"], f"{path}: expected video and audio"
    )
    video, audio = info["streams"]
    require((video["width"], video["height"]) == size, f"{path}: wrong dimensions")
    ticks = [frame["best_effort_timestamp"] for frame in info["frames"] if frame["media_type"] == "video"]
    step = Fraction(1, FPS) / Fraction(video["time_base"])
    require(
        len(ticks) == frames
        and all(t == i * step for i, t in enumerate(ticks))
        and video["duration_ts"] == frames * step,
        f"{path}: unexpected video frame clock",
    )
    require(
        int(audio["sample_rate"]) == sample_rate
        and audio["channels"] == 2
        and audio["start_pts"] == 0
        and audio["duration_ts"] * Fraction(audio["time_base"]) == Fraction(str(duration)),
        f"{path}: unexpected audio clock",
    )


def compose(ffmpeg, paths, size, tmp, output):
    width, height = size
    x2, y2 = width + GAP, height + LABEL + GAP
    canvas = (2 * width + GAP, 2 * (height + LABEL) + GAP)
    decorations = Image.new("RGBA", canvas, "#10182b")
    ink = ImageDraw.Draw(decorations)
    font = ImageFont.load_default(size=26)
    positions = ((0, 0), (x2, 0), (0, y2), (x2, y2))
    for (x, y), (_, name, _, color) in zip(positions, PANELS, strict=True):
        ink.rectangle((x, y + LABEL, x + width - 1, y + LABEL + height - 1), fill=(0, 0, 0, 0))
        ink.rectangle((x, y, x + 4, y + LABEL - 1), fill=color)
        ink.text((x + 17, y + LABEL // 2), name, fill=color, font=font, anchor="lm")
    banner = tmp / "banner.png"
    decorations.save(banner)
    layout = "|".join(f"{x}_{y + LABEL}" for x, y in positions)
    command = [ffmpeg, "-v", "error", "-filter_complex_threads", "2"]
    for path in paths:
        command.extend(["-threads", "2", "-i", str(path)])
    command.extend(
        [
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-i",
            str(banner),
            "-filter_complex",
            f"[0:v][1:v][2:v][3:v]xstack=inputs=4:layout={layout}:shortest=1:fill=black[grid];"
            "[grid][4:v]overlay=shortest=1[out]",
            "-map",
            "[out]",
            "-map",
            "0:a:0",
            "-c:v",
            "libx264",
            "-threads",
            "4",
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
            str(output),
        ]
    )
    subprocess.run(command, check=True)
    return canvas


def gallery_html(source):
    title = escape(source["title"])
    artist = escape(source["artist"])
    players = "".join(
        f'<section class="{aspect}"><h2>{heading}</h2><video controls playsinline preload="none" '
        f'aria-label="{heading} four-way visualisation" poster="{aspect}.png" src="{aspect}.mp4"></video>'
        f'<p><a href="{aspect}.mp4">Open the {aspect} MP4</a></p></section>'
        for aspect, heading in (("widescreen", "Widescreen panels"), ("portrait", "Portrait panels"))
    )
    panels = "".join(
        f'<li><a href="../{slug}/">{name}</a>: {description}</li>' for slug, name, description, _ in PANELS
    )
    cues = "".join(
        f"<li><strong>{t - START:.2f}s</strong> ({t:.2f}s in the song): {label}</li>" for t, label in CUES
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Release Visuals Show Pack | FrameRudiments</title>
<style>
body{{margin:0 auto;max-width:76rem;padding:1rem;background:#0b1020;color:#f2f5ff;font:1rem/1.55 system-ui}}
video{{display:block;width:100%;background:#070b15}} .portrait{{max-width:38rem}}
a{{color:#9ce6ff}} section{{margin:2rem 0}}
</style>
<main><h1>Release Visuals Show Pack</h1>
<p>Four treatments of the same seven seconds of <em>{title}</em> by {artist}.
Each player shows four native renders at 60 fps against one soundtrack. The portrait panels are independent
renders, not crops.</p>
{players}
<h2>What changes as you watch</h2><ul>{cues}</ul>
<p>These are authored demo cues, not a song section map. The beat grid is estimated, and transient inputs
use band-filtered peaks from StemLab analysis of the master, not isolated instrument stems.</p>
<h2>Original demos and individual previews</h2><ol>{panels}</ol>
<p><a href="evidence.json">Timing, source and soundtrack verification</a> · <a href="../">All visualisations</a></p>
</main></html>
"""


def qualify(site, output, ffmpeg, ffprobe):
    receipts, source = checked_receipts(site)
    temporary_preflight(output.parent)
    expected_pcm = None
    reports = {}
    with TemporaryDirectory(prefix=".release-visuals-", dir=output.parent) as directory:
        tmp = Path(directory)
        for aspect, size in LAYOUTS.items():
            paths = []
            for slug, *_ in PANELS:
                path = site / slug / aspect / "video.mp4"
                row = receipts[slug]["videos"][aspect]
                require(
                    sha256(path.read_bytes()).hexdigest() == row["sha256"], f"{path}: receipt hash mismatch"
                )
                check_media(ffprobe, path, size, source["sample_rate"])
                actual_pcm = audio_digest(ffmpeg, path)
                if expected_pcm is None:
                    expected_pcm = actual_pcm
                require(actual_pcm == row["pcm_sha256"] == expected_pcm, f"{path}: soundtrack mismatch")
                paths.append(path)
            video = tmp / f"{aspect}.mp4"
            canvas = compose(ffmpeg, paths, size, tmp, video)
            check_media(ffprobe, video, canvas, source["sample_rate"])
            require(
                audio_digest(ffmpeg, video) == expected_pcm, f"{video}: composition changed the soundtrack"
            )
            subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-ss",
                    "4.90",
                    "-i",
                    str(video),
                    "-frames:v",
                    "1",
                    str(tmp / f"{aspect}.png"),
                ],
                check=True,
            )
            reports[aspect] = dict(
                size=canvas,
                frames=FRAME_COUNT,
                fps=FPS,
                pcm_sha256=expected_pcm,
                sha256=sha256(video.read_bytes()).hexdigest(),
            )
        evidence = dict(
            schema="framerudiments.release-visuals-gallery.v1",
            status="passed",
            source=source,
            panels=[p[0] for p in PANELS],
            videos=reports,
            input_native_videos_verified=8,
            cue_frames=[
                dict(label=label, source_seconds=t, frame=round((t - START) * FPS)) for t, label in CUES
            ],
        )
        (tmp / "index.html").write_text(gallery_html(source), encoding="utf-8")
        (tmp / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        output.mkdir()
        for path in tmp.iterdir():
            if path.name != "banner.png":
                path.replace(output / path.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--site", type=Path, required=True, help="Gallery root containing the four qualified demos"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="New page directory; publish next to the demos"
    )
    args = parser.parse_args()
    qualify(args.site, args.output, shutil.which("ffmpeg") or "ffmpeg", shutil.which("ffprobe") or "ffprobe")
