"""Build the native particle-program gallery, proofs and portable examples."""

import argparse
from array import array
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from hashlib import sha256
from html import escape
import json
import math
from pathlib import Path
from shutil import copyfile, which
import subprocess
import sys
import tempfile
import wave
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image, ImageChops, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render

SIZE = (480, 270)
FPS, SECONDS, SAMPLE_RATE, BPM = 60, 4, 16000, 120
ORDER = (
    "fireworks",
    "fountains",
    "spells",
    "breaking-waves",
    "bubble-pops",
    "lyric-glitter",
    "portals",
    "vortex-smoke",
)
POSTER_FRAME = {
    "fireworks": 78,
    "fountains": 153,
    "spells": 139,
    "breaking-waves": 64,
    "bubble-pops": 96,
    "lyric-glitter": 148,
    "portals": 153,
    "vortex-smoke": 151,
}


def recipes():
    from particle_fx_kinetic import RECIPES as kinetic
    from particle_fx_magic import RECIPES as magic

    if set(kinetic) & set(magic) or set(kinetic) | set(magic) != set(ORDER):
        raise ValueError("The gallery must have exactly one recipe for each of the eight effects")
    return {**kinetic, **magic}


def _preflight(root):
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="particle-gallery-probe-", dir=root) as folder:
        p = Path(folder) / "probe"
        p.write_bytes(b"ready")
        if p.read_bytes() != b"ready":
            raise OSError("Particle gallery temporary readback failed")
        p.rename(p.with_name("verified"))


def _write_click(path):
    # Authored reference tones, no song audio or live DSP assets.
    samples = array("h", [0]) * (SAMPLE_RATE * SECONDS)
    for beat in range(BPM * SECONDS // 60):
        start = beat * SAMPLE_RATE * 60 // BPM
        pitch = 320 if beat % 4 == 0 else 235
        for i in range(1430):
            samples[start + i] = round(
                7200 * math.sin(math.tau * pitch * i / SAMPLE_RATE) * math.exp(-i / 170)
            )
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        out.writeframes(samples.tobytes())


def _title_art(root, title):
    tile = Image.new("RGBA", (SIZE[0], 32))
    art = ImageDraw.Draw(tile)
    for y in range(tile.height):
        art.line((0, y, tile.width, y), fill=(5, 12, 23, round(217 * (1 - y / tile.height) ** 0.6)))
    art.text((12, 6), title, font=ImageFont.load_default(size=16), fill="#eaf2ff")
    tile.save(root / "gallery-title.png")


def _make_project(root, title, build):
    def pin(name):
        source = (root / name).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError(f"Demo asset must be a local file: {name}")
        return {
            "path": source.relative_to(root).as_posix(),
            "sha256": sha256(source.read_bytes()).hexdigest(),
        }

    _write_click(root / "click.wav")
    (root / "cues.lrc").write_text(
        "".join(f"[00:{beat / 2:05.2f}]PULSE\n" for beat in range(8)), encoding="utf-8"
    )
    _title_art(root, title)
    layers = build(root, pin)
    if not any(layer.get("type") == "emitter" and layer.get("program") for layer in layers):
        raise ValueError(f"{title} does not exercise a native particle program")
    layers.append(
        dict(
            id="gallery-title",
            type="sprite",
            asset=pin("gallery-title.png"),
            center=[SIZE[0] // 2, 16],
            width=SIZE[0],
        )
    )
    data = dict(
        schema="framerudiments.project.v1",
        title=title,
        purpose="visualiser",
        width=SIZE[0],
        height=SIZE[1],
        fps=FPS,
        background=dict(colour="#071420"),
        render_quality=dict(enabled=False),
        clock=dict(bpm=BPM, status="synthetic", authority="exact authored 120 BPM click"),
        cues=pin("cues.lrc"),
        audio=dict(
            source=pin("click.wav"), sample_rate=SAMPLE_RATE, end_sample=SAMPLE_RATE * SECONDS, fade_seconds=0
        ),
        layers=layers,
    )
    project_path = root / "project.json"
    _json(project_path, data)
    return project_path, data


def _json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _refs(value):
    if isinstance(value, dict):
        if {"path", "sha256"} <= value.keys():
            yield value["path"], value["sha256"]
        for child in value.values():
            yield from _refs(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _refs(child)


def _bundle(root, data, target):
    members = {"project.json": (root / "project.json").read_bytes()}
    for path, digest in _refs(data):
        relative = Path(path)
        source = (root / relative).resolve()
        if relative.is_absolute() or not source.is_relative_to(root):
            raise ValueError(f"Project asset is not portable: {path}")
        blob = source.read_bytes()
        if sha256(blob).hexdigest() != digest:
            raise ValueError(f"Project asset changed before bundling: {path}")
        members[source.relative_to(root).as_posix()] = blob
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for name, blob in sorted(members.items()):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            archive.writestr(info, blob, compress_type=ZIP_DEFLATED)
    with ZipFile(target) as archive:
        if archive.testzip() or json.loads(archive.read("project.json")) != data:
            raise RuntimeError("Project bundle failed ZIP readback")


def _run(argv, *, capture=False):
    return subprocess.run(
        [str(p) for p in argv], check=True, stdout=subprocess.PIPE if capture else None, text=capture
    ).stdout


def _verify_video(video, ffmpeg, ffprobe, size):
    _run(
        [
            ffmpeg,
            "-v",
            "error",
            "-xerror",
            "-i",
            video,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-threads",
            "1",
            "-f",
            "null",
            "-",
        ]
    )
    streams = json.loads(
        _run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,width,height,avg_frame_rate,nb_frames",
                "-of",
                "json",
                video,
            ],
            capture=True,
        )
    )["streams"]
    videos = [s for s in streams if s["codec_type"] == "video"]
    if (
        len(videos) != 1
        or (videos[0]["width"], videos[0]["height"]) != size
        or Fraction(videos[0]["avg_frame_rate"]) != FPS
        or int(videos[0]["nb_frames"]) != SECONDS * FPS
        or sum(s["codec_type"] == "audio" for s in streams) != 1
    ):
        raise RuntimeError(f"Unexpected playback format for {video.name}: {streams}")
    return {"frames": SECONDS * FPS, "fps": FPS, "size": list(size), "audio": "synthetic click, 120 BPM"}


def _event_counts(value, path=""):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _event_counts(child, f"{path}.{key}" if path else str(key))
    elif isinstance(value, int) and not isinstance(value, bool) and value > 0:
        yield path, value


def _receipts(ledger, data, preferred_frame):
    expected = {
        layer["id"]: {
            edge["event"] for node in layer["program"]["nodes"].values() for edge in node.get("children", [])
        }
        for layer in data["layers"]
        if layer.get("program")
    }
    stats = {
        key: {"active_peak": 0, "frames_active": 0, "births": 0, "event_peak": {}, "first_event_frames": {}}
        for key in expected
    }
    best, best_frame = -1, 0
    seen = set()
    preferred_has_particles = False
    with ledger.open(encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            frame = int(record["frame"])
            if frame in seen or not 0 <= frame < FPS * SECONDS:
                raise RuntimeError(f"Invalid native evidence frame: {frame}")
            seen.add(frame)
            score = 0
            for key, row in record.get("layers", {}).items():
                if key not in expected or not row.get("program"):
                    continue
                stat = stats[key]
                active = int(row.get("active", 0))
                stat["births"] += int(row.get("births", 0))
                stat["active_peak"] = max(stat["active_peak"], active)
                stat["frames_active"] += int(active > 0)
                score += active
                for event, count in _event_counts(row.get("events", {})):
                    stat["event_peak"][event] = max(stat["event_peak"].get(event, 0), count)
                    stat["first_event_frames"].setdefault(event, frame)
            if frame == preferred_frame:
                preferred_has_particles = score > 0
            if score > best:
                best, best_frame = score, frame
    if len(seen) != FPS * SECONDS:
        raise RuntimeError("Native particle analysis does not cover every encoded frame")
    for key, row in stats.items():
        missing = expected[key] - row["event_peak"].keys()
        if not row["frames_active"] or not row["births"] or missing:
            raise RuntimeError(
                f"Particle program {key!r} lacks native activity or expected events {sorted(missing)}: {row}"
            )
    return preferred_frame if preferred_has_particles else best_frame, stats


def _verify_visible(root, data, frame):
    """Reject a stage that logs events but whose particles paint no visible pixels."""
    without = {**data, "layers": [layer for layer in data["layers"] if not layer.get("program")]}
    pictures = []
    for settings in (data, without):
        comp = Compositor(Project(settings, root), layer_cache=False)
        try:
            pictures.append(comp.frame(frame)[0].convert("RGB"))
        finally:
            comp.close()
    r, g, b = ImageChops.difference(*pictures).split()
    changed = sum(ImageChops.lighter(r, ImageChops.lighter(g, b)).histogram()[8:])
    if changed < 8:
        raise RuntimeError(f"Particle program is not visibly different from its backdrop on frame {frame}")
    return changed


def _build_one(slug, work, site, ffmpeg, ffprobe):
    title, description, build = recipes()[slug]
    root, dest = work / slug, site / slug
    _preflight(root)
    _preflight(dest)
    project_path, data = _make_project(root, title, build)
    out = root / "encoded"
    render(
        Project.load(project_path),
        out,
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        preset="veryfast",
        crf=19,
        chunked=False,
        layer_cache=False,
    )
    video = out / "video.mp4"
    media = _verify_video(video, ffmpeg, ffprobe, SIZE)
    frame, effects = _receipts(out / "rudiment-analysis.jsonl", data, POSTER_FRAME[slug])
    changed_pixels = _verify_visible(root, data, frame)
    _run(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-i",
            video,
            "-vf",
            f"select=eq(n\\,{frame})",
            "-frames:v",
            "1",
            "-threads",
            "1",
            dest / "poster.png",
        ]
    )
    copyfile(video, dest / "video.mp4")
    _bundle(root, data, dest / "project.zip")
    result = {
        "slug": slug,
        "title": title,
        "description": description,
        "poster_frame": frame,
        "changed_native_pixels_at_poster": changed_pixels,
        "media": media,
        "particle_programs": effects,
        "video_sha256": sha256(video.read_bytes()).hexdigest(),
    }
    _json(dest / "evidence.json", result)
    return result


def _montage(site, ffmpeg, ffprobe):
    inputs = [argument for slug in ORDER for argument in ("-threads", "1", "-i", site / slug / "video.mp4")]
    # Native case videos arranged 4×2, no dropped frames; keep one aligned click track.
    layout = "|".join(f"{i % 4 * 320}_{i // 4 * 180}" for i in range(8))
    filters = ";".join(f"[{i}:v:0]scale=320:180,setsar=1[v{i}]" for i in range(8))
    filters += ";" + "".join(f"[v{i}]" for i in range(8))
    filters += f"xstack=inputs=8:layout={layout}:fill=0x071420[v]"
    out = site / "montage.mp4"
    _run(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-filter_complex_threads",
            "1",
            *inputs,
            "-filter_complex",
            filters,
            "-map",
            "[v]",
            "-map",
            "0:a:0",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            out,
        ]
    )
    return _verify_video(out, ffmpeg, ffprobe, (1280, 360))


def _write_page(site, results, montage):
    html = []
    for row in results:
        slug, title, copy = (escape(row[k]) for k in ("slug", "title", "description"))
        html.append(f"""<article id="{slug}"><h2>{title}</h2>
<p>{copy}</p>
<video controls preload="none" poster="{slug}/poster.png" src="{slug}/video.mp4" aria-label="{title}"></video>
<p><a href="{slug}/project.zip">Runnable project and assets</a> · <a href="{slug}/evidence.json">Render checks</a></p></article>""")
    showcase = (
        '<video controls preload="metadata" src="montage.mp4" aria-label="Eight effects montage"></video>'
        if montage
        else ""
    )
    (site / "index.html").write_text(
        f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Particle choreography · FrameRudiments</title>
<style>
body{{background:#071420;color:#eaf2ff;max-width:73rem;margin:2rem auto;padding:0 1rem;font:1rem system-ui}}
a{{color:#7de3ec}} h2{{margin-top:0}} p{{line-height:1.45}} video{{width:100%;display:block;border-radius:.6rem}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%, 26rem),1fr));gap:1rem;margin-top:1rem}}
article{{background:#101f33;border:1px solid #25394f;padding:1rem;border-radius:.85rem}}
</style>
<h1>Particle choreography</h1>
<p>Native FrameRudiments renders with an authored 120 BPM click. Every download includes the project
and its checksum-pinned fixtures, ready to open or render with the matching FrameRudiments source.</p>
{showcase}
<p><a href="../">Visualisation gallery</a> · <a href="evidence.json">Playback and particle event evidence</a></p>
<main>{"".join(html)}</main>
</html>
""",
        encoding="utf-8",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="Working directory for generated projects and render evidence"
    )
    parser.add_argument("--pages", required=True, type=Path, help="Published gallery destination")
    parser.add_argument("--ffmpeg", default=which("ffmpeg"))
    parser.add_argument("--ffprobe", default=which("ffprobe"))
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=1)
    parser.add_argument("--case", choices=ORDER, action="append", help="Build only selected examples")
    args = parser.parse_args(argv)
    if not args.ffmpeg or not args.ffprobe:
        parser.error("ffmpeg and ffprobe are required")
    work, site = args.output.resolve(), args.pages.resolve()
    if work == site or work.is_relative_to(site) or site.is_relative_to(work):
        parser.error("Working and published paths must be separate")
    for folder in (work, site):
        _preflight(folder)
    chosen = [slug for slug in ORDER if not args.case or slug in args.case]
    inputs = [(slug, work, site, args.ffmpeg, args.ffprobe) for slug in chosen]
    if args.jobs == 1:
        results = [_build_one(*row) for row in inputs]
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            results = [r.result() for r in [pool.submit(_build_one, *row) for row in inputs]]
    montage = _montage(site, args.ffmpeg, args.ffprobe) if len(results) == len(ORDER) else None
    _json(site / "evidence.json", {"examples": results, "montage": montage})
    _write_page(site, results, montage)


if __name__ == "__main__":
    main()
