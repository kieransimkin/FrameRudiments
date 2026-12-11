"""Render the native stereo scope on a real song and on known phase relationships."""

import argparse
from contextlib import closing
from hashlib import sha256
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import soundfile as sf

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import END, FPS, START, audio_digest, rhythm
from qualify_sonic_visualisers import ASSETS, STEMLAB_COMMIT, STEMLAB_RELEASE, acquire, decode, pin, write

COLOURS = ["#73ffd2", "#4db9ef", "#78a6b2", "#d4ffef"]
PHASES = (("In phase", 0), ("Opposite polarity", math.pi), ("Quarter-cycle apart", math.pi / 2))


def make_board(root, name, size, *, synthetic=False):
    w, h = size
    vertical = h > w
    bg = Image.new("RGB", size, "#071018")
    d = ImageDraw.Draw(bg)
    fonts = {n: ImageFont.load_default(size=n) for n in (13, 17, 28)}
    d.text((24, 21), "PHOSPHOR SCOPE", font=fonts[28], fill="#d3f5ff")
    subtitle = "PHASE CALIBRATION  /  220 Hz" if synthetic else "STAR LIGHTS GLOW  /  MYSTERY LIQUID KICK"
    d.text((25, 60), subtitle, font=fonts[13], fill="#81adbe")
    if vertical:
        regions = ((18, 113, w - 18, 459), (18, 490, w - 18, 836))
    else:
        regions = ((19, 130, w // 2 - 12, h - 53), (w // 2 + 12, 130, w - 19, h - 53))
    layer_rows = []
    for j, (left, top, right, bottom) in enumerate(regions):
        d.rounded_rectangle((left, top, right, bottom), radius=16, fill="#0b1925", outline="#254553", width=2)
        name_tag = ("STEREO   /  LEFT vs RIGHT", "MONO FOLD   /  MID vs MID")[j]
        if synthetic:
            name_tag = ("STEREO   /  LEFT vs RIGHT", "MID / SIDE   /  MID vs SIDE")[j]
        d.text((left + 15, top + 12), name_tag, font=fonts[17], fill="#bee4ef")
        layer_rows.append(
            dict(
                type="sonic-visualiser",
                mode="phosphor-scope",
                id=("stereo", "comparison")[j],
                palette=COLOURS,
                bounds=[left + 14, top + 33, right - 14, bottom - 10],
                scope=dict(
                    channels="stereo" if not j else "mid-side" if synthetic else "mono-fold",
                    persistence_ms=70 if synthetic else 86,
                    window_ms=28,
                    gain=1.45,
                    trace_width=2,
                ),
            )
        )
    d.text((24, h - 31), "DIRECT PCM   /   SOURCE CLOCK   /   60 FPS", fill="#81adbe", font=fonts[13])
    path = root / f"{name}-board.png"
    bg.save(path)
    return path, layer_rows


def project(root, name, audio, size, start, end, clock, *, synthetic=False):
    rate = sf.info(audio).samplerate
    board, layers = make_board(root, name, size, synthetic=synthetic)
    data = dict(
        schema="framerudiments.project.v1",
        title="Phosphor Scope",
        artist="FrameRudiments" if synthetic else "Bass Ben & Friends",
        purpose="visualiser",
        width=size[0],
        height=size[1],
        fps=FPS,
        audio=dict(
            source=pin(audio),
            sample_rate=rate,
            start_sample=round(start * rate),
            end_sample=round(end * rate),
            fade_seconds=0,
        ),
        clock=clock,
        background=dict(image=pin(board)),
        layers=layers,
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
    )
    path = root / f"{name}.json"
    write(path, data)
    return Project.load(path)


def verify(p, *, synthetic=False):
    frames = [36, 96, 156] if synthetic else list(range(12, p.frame_count, 15))
    with closing(Compositor(p, layer_cache=False)) as comp:
        rows = []
        for frame in frames:
            rgb = comp.frame(frame)[0]
            a, b = (comp.frame_reports()[x]["scope"] for x in ("stereo", "comparison"))
            first, end = a["active_source_samples"]
            assert a["active_source_samples"] == b["active_source_samples"]
            assert end == p.start_sample + frame * p.sample_rate // FPS
            scope = comp.layers[0].scope
            pcm = scope.pcm[first - p.start_sample : end - p.start_sample]
            if synthetic:
                corr = float(np.corrcoef(pcm.T)[0, 1])
                expect = math.cos(PHASES[len(rows)][1])
                assert abs(corr - expect) < 0.035
                rows.append(dict(frame=frame, phase=PHASES[len(rows)][0], correlation=corr))
            else:
                side_rms = float(np.sqrt(np.mean(((pcm[:, 0] - pcm[:, 1]) * 0.5) ** 2)))
                assert side_rms > 0.001
                rows.append(dict(frame=frame, left_right_side_rms=side_rms))
        repeat = comp.frame(frames[0])[0]
        comp.frame(0)
        assert comp.frame(frames[0])[0].tobytes() == repeat.tobytes()
        assert rgb.tobytes() != repeat.tobytes()
        scope_row = comp.evidence()["sonic_visualisers"]["stereo"]["scope"]
    return rows, scope_row


def page():
    sections = "".join(
        f'<section class="{slug}"><h2>{title}</h2><video controls playsinline preload="none" '
        f'poster="{slug}.png" src="{slug}/video.mp4"></video></section>'
        for slug, title in (
            ("widescreen", "Stereo and mono fold-down"),
            ("portrait", "Native portrait comparison"),
            ("phase", "Known phase calibration: stereo and mid/side"),
        )
    )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Phosphor Scope | FrameRudiments</title>
<style>
body{{background:#071018;color:#e5f7f8;font:1rem/1.55 system-ui;max-width:60rem;margin:auto;padding:1rem}}
video{{display:block;width:100%}} .portrait{{max-width:32rem}} a{{color:#7fffe5}}
</style>
<main><h1>Phosphor Scope</h1>
<p>Paired samples from the pinned <i>Star Lights Glow (Mystery Liquid Kick)</i>
demo by Bass Ben &amp; Friends draw the stereo trace. Compare with a visual mono
fold-down of the same samples. The original stereo soundtrack plays under both.</p>
{sections}
<p>Calibration: the 220 Hz test has an ascending line (in phase), a descending line
(opposite polarity), then a circle (one channel a quarter cycle ahead).
The test is deliberately audible; start with the player volume low.</p>
<p><a href="evidence.json">Exact source, phase and timing evidence</a> · <a href="../">All visualisations</a></p>
</main></html>
"""


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    assets = output / "inputs"
    assets.mkdir()
    title, artist, remote, expected, _, tempo = ASSETS["star-lights"]
    music = assets / "master.mp3"
    if local_master is None:
        acquire(music, remote, expected, None)
    else:
        if local_master.stat().st_size > 20 * 1024 * 1024:
            raise ValueError("Local demo audio exceeds the fixture size budget")
        raw = local_master.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("Local audio does not match the pinned StemLab demo master")
        music.write_bytes(raw)
    phase = assets / "phase.wav"
    x = 2 * np.pi * 220 * np.arange(44100) / 44100
    # Quiet test tone with short slopes between phase steps to avoid clicks.
    envelope = np.minimum(1, np.minimum(np.arange(len(x)), np.arange(len(x))[::-1]) / 200) * 0.20
    sf.write(
        phase,
        np.concatenate(
            [np.column_stack((np.sin(x), np.sin(x + angle))) * envelope[:, None] for _, angle in PHASES]
        ),
        44100,
        subtype="PCM_24",
    )
    clock, _, _, grid = rhythm(assets, music, START, "star-lights", tempo, None)
    synthetic_clock = dict(bpm=120, origin=0, authority="Generated reference", status="synthetic")
    ffmpeg, ffprobe = binaries()
    rows = {}
    for name, size in (("widescreen", (896, 504)), ("portrait", (504, 896)), ("phase", (896, 504))):
        synthetic = name == "phase"
        p = project(
            assets,
            name,
            phase if synthetic else music,
            size,
            0 if synthetic else START,
            3 if synthetic else END,
            synthetic_clock if synthetic else clock,
            synthetic=synthetic,
        )
        comparisons, scope_row = verify(p, synthetic=synthetic)
        folder = output / name
        render(p, folder, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        path = folder / "video.mp4"
        _, receipt = decode(path, ffmpeg, ffprobe)
        assert receipt["frames"] == p.frame_count and receipt["fps"] == "60/1"
        png = output / f"{name}.png"
        with closing(Compositor(p, layer_cache=False)) as poster:
            poster.frame(36 if synthetic else 294)[0].save(png)
        rows[name] = dict(
            receipt, pcm_sha256=audio_digest(ffmpeg, path), samples=comparisons, scope=scope_row
        )
    wide, tall = rows["widescreen"], rows["portrait"]
    assert wide["pcm_sha256"] == tall["pcm_sha256"]
    assert wide["scope"]["decoded_pcm_sha256"] == tall["scope"]["decoded_pcm_sha256"]
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.phosphor-scope-gallery.v1",
            status="passed",
            title=title,
            artist=artist,
            master_sha256=expected,
            beat_grid_sha256=pin(grid)["sha256"],
            stemlab_release=STEMLAB_RELEASE,
            stemlab_fixture_commit=STEMLAB_COMMIT,
            source_seconds=[START, END],
            identical_song_soundtrack=True,
            videos=rows,
        ),
    )
    (output / "index.html").write_text(page(), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualify(args.output, args.local_master)
