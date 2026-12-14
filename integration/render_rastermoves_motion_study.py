"""Demonstrate real RasterMoves with keyframes, recorded peaks and a native rudiment."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, closing
from math import exp, pi, sin
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import wave

from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording
from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project
from framerudiments.demo import create_demo
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_modulation import EffectGraphControls
from framerudiments.io import read_json, sha256, write_json
from render_rastermoves_zoom_study import artwork

W, H, FPS = 160, 112, 24
HITS = (0.5, 1.25, 2.0, 2.75, 3.5)


def source_assets(base, font):
    path = create_demo(base, str(font), width=W, height=H)
    data = read_json(path)
    audio = base / "motion-study.wav"
    with wave.open(str(audio), "wb") as out:
        out.setparams((1, 2, 48000, 0, "NONE", "not compressed"))

        def sample(i):
            delta = i / 48000 - max((h for h in HITS if h <= i / 48000), default=-1)
            return round(10000 * min(delta * 1600, 1) * exp(-delta * 30) * sin(2 * pi * 70 * delta))

        out.writeframes(struct.pack("<" + "h" * 192000, *(sample(i) for i in range(192000))))
    pin = dict(path=audio.name, sha256=sha256(audio))
    data["audio"]["source"] = pin
    peak = base / "recorded-peaks.json"
    values = tuple((1.0 if any(h <= i / 128 < h + 0.04 for h in HITS) else -1.0,) for i in range(514))
    write_recording(
        peak,
        Recording(
            "synthetic_kick_peaks",
            ("kick",),
            values,
            RecordingClock(120, "synthetic clock", "confirmed", 0, "supplied", 0),
        ),
    )
    return Project(data, base), audio, dict(path=peak.name, sha256=sha256(peak))


def study(output, font, config_path, ffmpeg):
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="raster-motion-preflight-", dir=output.parent) as temp:
        probe = Path(temp) / "probe"
        probe.write_bytes(b"ok")
        assert probe.read_bytes() == b"ok"
        probe.rename(probe.with_suffix(".renamed"))
        probe.with_suffix(".renamed").unlink()
    src = artwork().resize((W, H), Image.Resampling.LANCZOS)
    cfg = read_json(config_path)
    cfg.update(mix=0.125, cache_tiles=160, tile_size=128)
    controls_cfg = dict(
        cfg,
        quantize={"mix": 0.125, "upscale.scale": 0.5},
        timeline=dict(
            clock="output_seconds",
            keyframes=[
                dict(at=0, set={"upscale.scale": 2, "mix": 0.125}),
                dict(at=1.5, set={"upscale.scale": 2.5, "mix": 0.25}),
                dict(at=3.5, set={"upscale.scale": 3.5, "mix": 0.5}),
            ],
        ),
    )
    cam = dict(
        id="cam",
        type="viewport_camera",
        inputs=["frame"],
        field_camera_timeline=dict(
            clock="output_seconds",
            keyframes=[
                dict(at=0, zoom=0.9),
                dict(at=0.6, zoom=1),
                dict(at=3.5, zoom=6, pan=[0.024, 0.004]),
                dict(at=3.95),
            ],
        ),
    )

    def register(params):
        return {
            "nodes": [dict(id="frame", type="source"), dict(cam, rastermoves_zoom=params)],
            "output": "cam",
        }

    with TemporaryDirectory(prefix="raster-motion-study-", dir=output.parent) as temp:
        root = Path(temp)
        project, audio, peaks = source_assets(root / "project", font)
        with ExitStack() as stack:
            clock = stack.enter_context(closing(Compositor(project)))
            locked = stack.enter_context(
                closing(EffectGraph(register(cfg), asset_base=config_path.parent.resolve()))
            )
            live = stack.enter_context(
                closing(EffectGraph(register(controls_cfg), asset_base=config_path.parent.resolve()))
            )
            bindings = EffectGraphControls(
                project,
                live,
                [
                    dict(
                        node="cam",
                        property="rastermoves_zoom.mix",
                        axis="level",
                        range=[0, 0.375],
                        combine="add",
                        motion=dict(
                            kind="analysis",
                            file=peaks,
                            axes=["kick"],
                            response="pulse",
                            threshold=0.1,
                            release_seconds=0.18,
                        ),
                    ),
                    dict(
                        node="cam",
                        property="rastermoves_zoom.mix",
                        axis="x",
                        range=[0, 0.125],
                        combine="add",
                        motion=dict(kind="named", pattern="sway"),
                    ),
                ],
                clock.context,
            )
            face = ImageFont.truetype(str(font), 10)
            size = (W * 2, H + 36)
            writer = subprocess.Popen(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "rawvideo",
                    "-pixel_format",
                    "rgb24",
                    "-video_size",
                    f"{size[0]}x{size[1]}",
                    "-framerate",
                    str(FPS),
                    "-i",
                    "-",
                    "-i",
                    str(audio),
                    "-vf",
                    "scale=iw*3:ih*3:flags=lanczos",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "4",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "18",
                    "-c:a",
                    "aac",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(output),
                ],
                stdin=subprocess.PIPE,
            )
            result = []
            try:
                for n in range(4 * FPS):
                    # Audio/video source is 4 seconds. Drive the project's 60-fps
                    # source clock by the precise output sample rather than by
                    # demo compositor frame number.
                    t = n / FPS
                    base_ctx = clock.context(min(239, round(t * 60)))
                    from dataclasses import replace

                    ctx = replace(base_ctx, output_seconds=t, source_seconds=t, beat=t * 2, source_beat=t * 2)
                    v = bindings.values(ctx, live)
                    a = locked.render({"frame": src}, context=ctx)
                    b = live.render({"frame": src}, context=ctx, parameter_values=v)
                    resolved = live._resolved_configs(v, ctx)["cam"]
                    zoom = resolved["field_camera_zoom"]
                    r = live.rastermoves_reports().get("cam", {})
                    if zoom <= 1:
                        assert not r and a.tobytes() == b.tobytes()
                    opts = resolved["rastermoves_zoom"]
                    sheet = Image.new("RGB", size, "#0b1828")
                    sheet.paste(a.convert("RGB"), (0, 16), a.getchannel("A"))
                    sheet.paste(b.convert("RGB"), (W, 16), b.getchannel("A"))
                    draw = ImageDraw.Draw(sheet)
                    draw.text((4, 2), "Fixed settings", font=face, fill="#d1e2eb")
                    draw.text((W + 4, 2), "Keys + peaks + sway", font=face, fill="#78efc3")
                    draw.text(
                        (4, H + 21),
                        f"{zoom:.2f}x  |  mix {opts['mix']:.3f}  |  new {r.get('new_tiles', 0):02d}  reused {r.get('reused_tiles', 0):02d}",
                        font=face,
                        fill="#fff0c9",
                    )
                    writer.stdin.write(sheet.tobytes())
                    result.append(dict(frame=n, zoom=zoom, settings=opts.get("upscale", {}), **r))
            finally:
                writer.stdin.close()
                status = writer.wait()
            if status:
                raise RuntimeError("RasterMoves motion demo encode failed")
    subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-xerror", "-i", str(output), "-f", "null", "-"],
        check=True,
    )
    write_json(
        output.with_suffix(".json"),
        dict(frames=len(result), fps=FPS, video_sha256=sha256(output), samples=result),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "font", "config"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    study(args.output, args.font, args.config, args.ffmpeg)


if __name__ == "__main__":
    main()
