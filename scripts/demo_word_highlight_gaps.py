"""Render native highlight-gap comparisons from synthetic tone and words."""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

from PIL import Image, ImageDraw, ImageFont
import framerudiments as fr


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--docs-media", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="highlight-demo-probe-", dir=args.output.parent) as directory:
        probe = Path(directory) / "probe.txt"
        probe.write_text("native-highlight-demo", encoding="utf-8")
        assert probe.read_text() == "native-highlight-demo"
        moved = probe.with_name("renamed.txt")
        probe.replace(moved)
        moved.unlink()
    args.output.mkdir(exist_ok=False)
    audio = args.output / "synthetic.wav"
    samples = array("h")
    for index in range(192000):
        t = index / 48000
        sounding = any(start <= t < start + .4 for start in (.6, 1.6, 2.6))
        samples.append(round(4200 * math.sin(2 * math.pi * 440 * t)) if sounding else 0)
    with wave.open(str(audio), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(48000)
        stream.writeframes(samples.tobytes())
    lyrics = args.output / "lines.lrc"
    words = args.output / "words.lrc"
    lyrics.write_text("[00:00.300]First words glow\n[00:03.600]\n", encoding="utf-8")
    words.write_text("[00:00.300]<00:00.600>First<00:01.000> <00:01.600>words<00:02.000> <00:02.600>glow<00:03.000>\n", encoding="utf-8")

    def pin(path):
        return dict(path=str(path.resolve()), sha256=digest(path))

    # This bounded four-second CPU demonstration is session-owned and does not
    # inherit a deployment-specific high-I/O render cache from the caller.
    os.environ.pop("FRAMERUDIMENTS_WORK_CACHE", None)
    outputs = {}
    audio_hashes = []
    for policy in ("hide", "bridge"):
        project = dict(schema="framerudiments.project.v1", title="Word highlight continuity",
            purpose="visualiser", width=480, height=270, fps=60,
            audio=dict(source=pin(audio), sample_rate=48000, start_sample=0, end_sample=192000, fade_seconds=0),
            clock=dict(bpm=120, authority="Authored synthetic fixture", status="synthetic"),
            font=pin(args.font), lyrics=pin(lyrics), word_lyrics=pin(words),
            background=dict(colour="#0b1427"),
            captions=dict(box=[20, 95, 460, 190], font_size=38, stroke=0,
                word_mode="highlight", word_gap_policy=policy, colour="#f0f5ff", word_colour="#70edff"))
        path = args.output / f"{policy}.json"
        path.write_text(json.dumps(project, indent=2) + "\n", encoding="utf-8")
        out = args.output / policy
        fr.render(fr.Project.load(path), out, ffmpeg=args.ffmpeg, layer_cache=False,
                  chunked=False, preset="veryfast")
        video = out / "video.mp4"
        frame = args.output / f"{policy}-frame.png"
        subprocess.run([str(args.ffmpeg), "-v", "error", "-i", str(video),
            "-vf", r"select=eq(n\,72)", "-frames:v", "1", str(frame)], check=True)
        decoded = subprocess.check_output([str(args.ffmpeg), "-v", "error", "-i", str(video),
            "-map", "0:a:0", "-f", "hash", "-hash", "sha256", "pipe:1"]).decode().strip()
        audio_hashes.append(decoded)
        outputs[policy] = dict(video_sha256=digest(video), frame_sha256=digest(frame),
                               fps=60, frames=240, dimensions=[480, 270])
    assert audio_hashes[0] == audio_hashes[1]
    comparison = Image.new("RGB", (960, 310), "#0b1427")
    draw = ImageDraw.Draw(comparison)
    font = ImageFont.truetype(str(args.font), 21)
    for x, policy, title in [(0, "hide", "Acoustic release: hide"), (480, "bridge", "Continuous highlight: bridge")]:
        draw.text((x + 20, 8), title, font=font, fill="#c6e8ff")
        comparison.paste(Image.open(args.output / f"{policy}-frame.png"), (x, 40))
    image = args.output / "word-highlight-gaps.png"
    comparison.save(image)
    receipt = dict(version=fr.__version__, source="Authored synthetic words and three tone pulses; no private media",
        comparison="Same acoustic ledger and audio; only captions.word_gap_policy differs",
        source_audio_sha256=digest(audio), lyric_sha256=digest(lyrics), word_sha256=digest(words),
        font_sha256=digest(args.font), decoded_audio_identical=True, outputs=outputs,
        comparison_frame=72, comparison_source_seconds=1.2, image_sha256=digest(image))
    record = args.output / "word-highlight-gaps.json"
    record.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    if args.docs_media:
        args.docs_media.mkdir(parents=True, exist_ok=True)
        for policy in ("hide", "bridge"):
            shutil.copyfile(args.output / policy / "video.mp4", args.docs_media / f"word-highlight-gaps-{policy}.mp4")
        shutil.copyfile(image, args.docs_media / image.name)
        shutil.copyfile(record, args.docs_media / record.name)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
