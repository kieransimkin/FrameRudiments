"""Render an actual native comparison using only synthetic tones and text."""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
import wave

from PIL import Image

import framerudiments as fr
from framerudiments.compositor import TextBlock
from framerudiments.lyric_indicator import WordIndicator
from framerudiments.timeline import EventTrack
from framerudiments.word_timing import WordTrack


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class GapComparison:
    def __init__(self, size, style):
        self.size = size

    def prepare(self, project):
        self.words = WordTrack(project.words)
        facade = SimpleNamespace(project=project, lyrics=EventTrack(project.lyrics),
                                 cues=EventTrack(project.cues), words=self.words)
        self.context = lambda n: fr.Compositor.context(facade, n)
        self.pairs = []
        for offset, policy, heading in [(0, "hide", "Legacy hide"), (480, "bridge", "Bridge gaps")]:
            label = TextBlock(project, dict(box=[20+offset, 20, 460+offset, 65],
                              font_size=25, min_font_size=25, colour="#c2f6ff"), label="comparison label")
            text = TextBlock(project, dict(box=[20+offset, 145, 460+offset, 222],
                             font_size=31, min_font_size=31, colour="#f0f5ff",
                             word_mode="highlight", word_colour="#ffd27f"), label="comparison words")
            cursor = WordIndicator(project, dict(glyph="star", size=28, glow=2,
                travel_mode="between_words", gap_policy=policy, travel_frames=12, travel_arc=12,
                position="above", offset_y=8,
                bounce=dict(motion=dict(kind="named", pattern="bounce", rate=.5,
                            interpolate=True, repeat_clock="source"), axis="x", amplitude=6),
                particles=dict(mode="continuous", kind="glitter", rate=30, size=3,
                               speed=1.2, lifetime_frames=30, trail=5, seed=713)),
                self.context, text)
            self.pairs.append((heading, label, text, cursor))

    def render(self, frame):
        image = Image.new("RGBA", self.size)
        ctx = frame.context
        for heading, label, text, cursor in self.pairs:
            label.draw_styled(image, heading)
            if ctx.lyric and ctx.lyric.get("text"):
                state = self.words.state(ctx.frame, ctx.lyric)
                cursor.draw(image, ctx)
                text.draw_styled(image, ctx.lyric["text"], active=state["active"], completed=())
        return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    audio = args.output / "synthetic.wav"
    samples = array("h")
    for index in range(192000):
        t = index / 48000
        sounding = any(start <= t < start+.4 for start in (.6, 1.6, 2.6))
        samples.append(round(4200*math.sin(2*math.pi*440*t)) if sounding else 0)
    with wave.open(str(audio), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(48000)
        stream.writeframes(samples.tobytes())
    lyrics = args.output / "lines.lrc"
    lyrics.write_text("[00:00.300]Bright lanterns dance\n[00:03.600]\n", encoding="utf-8")
    words = args.output / "words.lrc"
    words.write_text("[00:00.300]<00:00.600>Bright<00:01.000> <00:01.600>lanterns<00:02.000> <00:02.600>dance<00:03.000>\n", encoding="utf-8")
    def ref(p):
        return dict(path=str(p.resolve()), sha256=digest(p))

    project = dict(schema="framerudiments.project.v1", title="Word follower gap comparison",
        purpose="visualiser", width=960, height=300, fps=60,
        audio=dict(source=ref(audio), sample_rate=48000, start_sample=0, end_sample=192000, fade_seconds=0),
        clock=dict(bpm=120, authority="Authored synthetic fixture", status="synthetic"),
        font=ref(args.font), lyrics=ref(lyrics), word_lyrics=ref(words),
        background=dict(colour="#0b1427"),
        layers=[dict(id="comparison", type="rudiment", renderer="word-gap-comparison",
                     bounds=[0, 0, 960, 300], motion=dict(kind="named", pattern="sway"))],
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0, antialias_passes=1))
    path = args.output / "project.json"
    path.write_text(json.dumps(project, indent=2)+"\n", encoding="utf-8")
    p = fr.Project.load(path)
    registry = fr.default_renderers()
    registry.register("word-gap-comparison", GapComparison)
    fr.render(p, args.output/"render", ffmpeg=args.ffmpeg, renderers=registry,
              chunked=False, preset="veryfast", layer_cache=False)
    video = args.output/"render/video.mp4"
    receipt = dict(version=fr.__version__, fps=60, frames=240, dimensions=[960, 300],
        video_sha256=digest(video), font_sha256=digest(args.font),
        indicator_module_sha256=digest(Path(__import__(WordIndicator.__module__, fromlist=["x"]).__file__)),
        source="Authored synthetic three-word text and three tone pulses; same native acoustic ledger on both sides.",
        comparison="Only gap_policy differs: hide on the left, bridge on the right. Highlights clear in both gaps.")
    (args.output/"public-evidence.json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
