"""Render a source-bound 4K60 word-marker fixture with synthetic words and tone."""

import argparse
import json
from pathlib import Path
import subprocess
import time

import framerudiments as fr
from framerudiments.demo import create_demo
from framerudiments.io import sha256, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--ffprobe", required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    path = create_demo(output / "source", args.font, width=3840, height=2160)
    data = json.loads(path.read_text(encoding="utf-8"))
    lyrics = path.parent / "words.lrc"
    lyrics.write_text(
        "[00:00.00]<00:00.00>Lights <00:00.50>follow "
        "<00:01.00>every <00:01.50>word<00:02.00>\n[00:02.00]\n",
        encoding="utf-8",
    )
    line = path.parent / "line.lrc"
    line.write_text("[00:00.00]Lights follow every word\n[00:02.00]\n", encoding="utf-8")
    data.update(
        purpose="visualiser", layers=[],
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
        lyrics=dict(path=str(line), sha256=sha256(line)),
        word_lyrics=dict(path=str(lyrics), sha256=sha256(lyrics)),
        captions=dict(box=[300, 900, 3540, 1300], font_size=156,
                      min_font_size=126, colour="#f2fbff", stroke=0,
                      word_mode="highlight", word_colour="#80e7dd"),
        identity=[dict(text="Native 4K word follower: 180px",
                       style=dict(box=[300, 250, 3540, 450], font_size=92,
                                  min_font_size=92, colour="#b5cde7", stroke=0))],
        word_indicator=dict(
            glyph="star", size=180, glow=6, colour="#c9fcff",
            position="above", offset_y=16, travel_frames=10,
            travel_mode="between_words", travel_arc=72,
            bounce=dict(motion=dict(kind="named", pattern="bounce", interpolate=True),
                        axis="x", amplitude=18),
        ),
    )
    data["audio"].update(end_sample=96000, fade_seconds=0)
    write_json(path, data)
    project = fr.Project.load(path)
    compositor = fr.Compositor(project)
    costs = []
    try:
        for frame in (0, 29, 35, 65, 95, 119):
            started = time.monotonic()
            compositor.frame(frame)
            costs.append(time.monotonic() - started)
    finally:
        compositor.close()
    estimate = costs[0] + max(costs[1:]) * 120 * 1.5
    if estimate > 900:
        raise RuntimeError("Measured estimate exceeds 15 minutes; choose OS-owned render execution")
    write_json(output / "ownership.json", dict(owner="active local session", estimate_seconds=estimate))
    manifest = fr.render(project, output / "render", ffmpeg=args.ffmpeg,
                         ffprobe=args.ffprobe, chunked=False, work_cache=None,
                         reserve_bytes=None, preset="fast", crf=18)
    movie = output / "render/video.mp4"
    poster = output / "4k-word-indicator.png"
    subprocess.run([args.ffmpeg, "-v", "error", "-i", str(movie),
                    "-vf", r"select=eq(n\,35)", "-frames:v", "1", str(poster)], check=True)
    probe = json.loads(subprocess.check_output([
        args.ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_read_frames",
        "-of", "json", str(movie),
    ], text=True))["streams"][0]
    assert probe == dict(width=3840, height=2160, r_frame_rate="60/1",
                         avg_frame_rate="60/1", nb_read_frames="120")
    write_json(output / "4k-word-indicator.json", dict(
        fixture="Synthetic words and 220Hz tone; no song or private artwork",
        version=fr.__version__, encoded=probe, indicator_size=180,
        technical_state=manifest["state"],
        files={"4k-word-indicator.mp4": dict(sha256=sha256(movie), bytes=movie.stat().st_size),
               "4k-word-indicator.png": dict(sha256=sha256(poster), bytes=poster.stat().st_size)},
    ))


if __name__ == "__main__":
    main()
