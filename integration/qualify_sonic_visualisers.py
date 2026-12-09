"""Qualify six native visualisers using a pinned StemLab demo excerpt."""

import argparse
from contextlib import closing
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from demo_sprite_music_sync import ASSETS, STEMLAB_COMMIT, STEMLAB_RELEASE, acquire, pin  # noqa: E402

from framerudiments import Compositor, Project, render  # noqa: E402
from framerudiments.encoding import binaries, probe  # noqa: E402
from framerudiments.preview_stream_profile import temporary_preflight  # noqa: E402
from qualify_note_suite import decode  # noqa: E402

WIDTH, HEIGHT, FPS, DURATION = 1440, 820, 60, 5
BANDS = [[35, 180], [180, 1500], [1500, 9000]]
PALETTE = ["#66E6DE", "#F4A767", "#B094F1", "#F8D87D", "#86B3F8", "#F18BA7"]
VIEWS = (
    ("spectral-caustics", "Spectral Caustics", "Ribbons bend, diffuse and snap into focus"),
    ("stem-relay", "Stem Relay", "Independent peak paths converge"),
    ("transient-shadow-theatre", "Transient Shadow Theatre", "Every hit leaves a separate trace"),
    ("frequency-weather", "Frequency Weather", "Bass clouds, rising plumes and torn edges"),
    ("band-braid", "Band Braid", "Band energy changes width and foreground order"),
    ("resonant-glass", "Resonant Glass", "Peaks strike panes; spectrum shapes their decay"),
)
PEAK_AXES = (
    ("Low", "low_peak", 35, 180, 0.77),
    ("Mid", "mid_peak", 180, 1500, 0.72),
    ("High", "high_peak", 1500, 9000, 0.79),
    ("Full mix", "mix_peak", None, None, 0.89),
)


def write(path, document):
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def inputs(root, local_master):
    from dancerudiments_authoring.recording import write_recording
    import soundfile
    from stemlab.analysis.rudiment_recordings import AxisSpec, EnvelopeBank, fourier_axes

    actual_version = version("danceflow-stemlab")
    if actual_version != STEMLAB_RELEASE:
        raise RuntimeError(f"Expected StemLab {STEMLAB_RELEASE}; found {actual_version}")
    title, artist, remote, digest, start, tempo = ASSETS["arcadians"]
    root.mkdir()
    audio = root / "master.mp3"
    if local_master is None:
        acquire(audio, remote, digest, None)
    else:
        with local_master.open("rb") as stream:
            data = stream.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024 or sha256(data).hexdigest() != digest:
            raise ValueError("Local Arcadians master does not match the pinned StemLab demo bytes")
        audio.write_bytes(data)
    rate = soundfile.info(audio).samplerate
    axes = [AxisSpec(axis, audio, high_pass=low, low_pass=high) for _, axis, low, high, _ in PEAK_AXES]
    axes.extend(fourier_axes(audio, bands=18, fft_size=4096, minimum=35, maximum=9000, spacing="log"))
    bank = EnvelopeBank(
        [audio],
        bpm=tempo,
        bpm_source="Known demo tempo, used only as recording sample cadence",
        bpm_status="confirmed",
        beat_zero_seconds=0,
        phase_status="unverified",
        start_seconds=start - 1,
        end_seconds=start + DURATION + 0.5,
    )
    rec = root / "arcadians-analysis.json"
    write_recording(rec, bank.compose(axes, name="sonic_gallery_arcadians", normalization="per-axis"))
    bank.verify_sources()
    return (
        audio,
        rec,
        dict(
            title=title,
            artist=artist,
            source_path=remote,
            sha256=digest,
            source_rate=rate,
            source_seconds=[start, start + DURATION],
            stemlab_release=actual_version,
            stemlab_fixture_commit=STEMLAB_COMMIT,
            analysis_sha256=pin(rec)["sha256"],
            peak_inputs="Band-limited and full-mix peaks from the master; no separated stems",
        ),
    )


def background(path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#070e1a")
    draw = ImageDraw.Draw(image)
    fonts = [ImageFont.load_default(size=n) for n in (39, 24, 18)]
    draw.text((26, 16), "Six ways to see the same sound", fill="#f4f7ff", font=fonts[0])
    draw.text(
        (28, 65),
        "ARCADIANS  /  KIERAN SIMKIN  /  SAME SOURCE CLOCK AND SOUNDTRACK",
        fill="#a8bdd8",
        font=fonts[2],
    )
    x = 29
    for (name, *_), color in zip(PEAK_AXES, PALETTE):
        draw.ellipse((x, 788, x + 12, 800), fill=color)
        draw.text((x + 20, 783), name, fill="#d7e4f6", font=fonts[2])
        x += 110
    draw.text(
        (487, 783),
        "Peak inputs are frequency-filtered master proxies, not isolated stems.",
        fill="#b0c3db",
        font=fonts[2],
    )
    bounds = {}
    for i, (mode, title, desc) in enumerate(VIEWS):
        x, y = 20 + (i % 3) * 474, 104 + (i // 3) * 337
        draw.rounded_rectangle(
            (x, y, x + 452, y + 322), radius=14, fill="#101d30", outline="#2c4461", width=2
        )
        draw.text((x + 12, y + 8), title, fill="#e7f4ff", font=fonts[1])
        draw.text((x + 13, y + 38), desc, fill="#aac0d9", font=fonts[2])
        bounds[mode] = [x + 4, y + 63, x + 449, y + 319]
        bx, by, ex, ey = bounds[mode]
        draw.rectangle((bx, by, ex - 1, ey - 1), fill="#091525")
    image.save(path)
    return bounds


def make_project(root, local_master):
    audio, recording, source = inputs(root, local_master)
    rate = source["source_rate"]
    start, end = source["source_seconds"]
    backing = root / "background.png"
    bounds = background(backing)
    spectrum = dict(file=pin(recording), bands=BANDS, gain=1.7)
    peaks = [
        dict(name=name, file=pin(recording), axis=axis, threshold=threshold, minimum_gap_seconds=0.075)
        for name, axis, _, _, threshold in PEAK_AXES
    ]
    data = dict(
        schema="framerudiments.project.v1",
        title="Arcadians: Six shared-source visualisers",
        width=WIDTH,
        height=HEIGHT,
        fps=FPS,
        purpose="visualiser",
        background=dict(image=pin(backing)),
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
        audio=dict(
            source=pin(audio),
            sample_rate=rate,
            start_sample=round(start * rate),
            end_sample=round(end * rate),
            fade_seconds=0.025,
        ),
        clock=dict(
            bpm=ASSETS["arcadians"][-1],
            authority="Demo tempo; visualisers sample source seconds",
            status="estimated",
        ),
        layers=[
            dict(
                id=mode,
                mode=mode,
                type="sonic-visualiser",
                bounds=bounds[mode],
                spectrum=spectrum,
                peaks=peaks,
                palette=PALETTE,
                lifetime_seconds=0.53,
                travel_seconds=0.19,
                rendezvous_seconds=0.048,
            )
            for mode, _, _ in VIEWS
        ],
    )
    path = root / "project.json"
    write(path, data)
    return Project.load(path), bounds, source


def inspect(project, bounds, output):
    indices = tuple(range(0, project.frame_count, 11))
    hashes = {mode: set() for mode, _, _ in VIEWS}
    band_rows = []
    events = {name: set() for name, *_ in PEAK_AXES}
    best, poster, previous = -1, 0, None
    with closing(Compositor(project, layer_cache=False)) as comp:
        for frame in indices:
            image, _ = comp.frame(frame)
            reports = comp.frame_reports()
            shared = reports["stem-relay"]
            band_rows.append(shared["bands"])
            for peak in shared["active_peaks"]:
                assert peak["source_seconds"] <= comp.context(frame).source_seconds + 1e-8
                events[peak["name"]].add(peak["source_seconds"])
            for mode in bounds:
                assert reports[mode]["bands"] == shared["bands"]
                assert reports[mode]["active_peaks"] == shared["active_peaks"]
                hashes[mode].add(sha256(image.crop(bounds[mode]).tobytes()).hexdigest())
            diversity = len({peak["name"] for peak in shared["active_peaks"]})
            if (rating := diversity * 4 + len(shared["active_peaks"])) > best:
                image.save(output / "poster.png")
                poster, best = frame, rating
                previous = sha256(image.tobytes()).hexdigest()
        assert all(len(unique) >= 5 for unique in hashes.values()), (
            "Expected time-varying pixels in all six tiles"
        )
        assert all(dates for dates in events.values()), "Every channel must qualify on real master analysis"
        assert sum(len(set(col)) > 4 for col in zip(*band_rows)) == 3, "All three source bands must vary"
        assert sha256(comp.frame(poster)[0].tobytes()).hexdigest() == previous, (
            "Random seek changed the poster"
        )
    return dict(
        sampled_frames=list(indices),
        poster_frame=poster,
        distinct_panel_pixel_hashes={mode: len(unique) for mode, unique in hashes.items()},
        observed_peaks_source_seconds={name: sorted(dates) for name, dates in events.items()},
        spectrum_ranges_hz=BANDS,
        deterministic_seek=True,
    )


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    project, bounds, source = make_project(output / "inputs", local_master)
    result = inspect(project, bounds, output)
    ffmpeg, ffprobe = binaries()
    render(
        project,
        output / "example",
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        preset="veryfast",
        crf=17,
        chunked=False,
        layer_cache=False,
    )
    video = output / "example" / "video.mp4"
    _, result["video"] = decode(video, ffmpeg, ffprobe)
    assert result["video"]["frames"] == FPS * DURATION and result["video"]["fps"] == "60/1"
    assert any(stream["codec_type"] == "audio" for stream in probe(video, ffprobe)["streams"])
    proof = dict(
        schema="framerudiments.sonic-visualisers-gallery.v1", status="passed", source=source, **result
    )
    write(output / "evidence.json", proof)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(proof), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Six ways to see the same sound · FrameRudiments</title>
<style>
body{max-width:1440px;margin:2em auto;padding:0 1em;background:#070e1a;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e6de}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}p{max-width:78ch}
</style>
<h1>Six ways to see the same sound</h1>
<p>One five-second excerpt of Kieran Simkin’s <em>Arcadians</em> (from StemLab’s bundled
demos) drives six native FrameRudiments views. The top row compares Spectral Caustics,
Stem Relay and Transient Shadow Theatre on the same audio clock. The lower row shows
Frequency Weather, Band Braid and Resonant Glass.</p>
<video controls playsinline preload="metadata" poster="poster.png" src="example/video.mp4"
 aria-label="Six FrameRudiments peak-and-spectrum visualisers synced to Arcadians"></video>
<p>The demo's peak signals are three band-limited master tracks and the full mix, not separated
instrument stems. The clock never moves the original attack timestamps. Short demonstration excerpt:
the software licence does not relicense the music.</p>
<p><a href="evidence.json">Source, signal and render checks</a> · <a href="../">All visualisations</a></p>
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
