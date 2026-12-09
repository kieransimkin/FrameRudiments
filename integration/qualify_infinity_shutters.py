"""Qualify infinity shutters from the pinned Star Lights Glow master."""

import argparse
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import BANDS, decode, pin, write

CUES = (("Build", 18.0), ("Hold", 19.35), ("Drop", 20.5))
CASES = (("widescreen", 896, 504), ("portrait", 504, 896))


def drum_analysis(root, drum_stem, audio, clock):
    """Accept a user-supplied, already aligned full-length StemLab drum stem."""
    import soundfile as sf
    from dancerudiments_authoring.recording import write_recording
    from stemlab.analysis.rudiment_recordings import AxisSpec, EnvelopeBank

    info, master_info = sf.info(drum_stem), sf.info(audio)
    stem_ref = pin(drum_stem)
    if (info.samplerate, info.frames) != (master_info.samplerate, master_info.frames):
        raise ValueError(
            "StemLab drum stem must be full-length at the master sample rate and aligned to sample zero"
        )
    if stem_ref["sha256"] == pin(audio)["sha256"]:
        raise ValueError("The same master is not a separated drum stem")
    grid = json.loads((root / clock["beat_grid"]["path"]).read_text(encoding="utf-8"))
    bank = EnvelopeBank(
        [drum_stem],
        bpm=grid["bpm"],
        bpm_source=clock["authority"],
        bpm_status="estimated",
        beat_zero_seconds=grid["beats"][0],
        phase_status="estimated",
        start_seconds=START - 1,
        end_seconds=END + 0.5,
    )
    path = root / "drum-peaks.json"
    write_recording(
        path,
        bank.compose(
            [AxisSpec("drum_peak", drum_stem)], name="infinity_shutters_drums", normalization="per-axis"
        ),
    )
    bank.verify_sources()
    peak = dict(
        name="Drums",
        file=pin(path),
        axis="drum_peak",
        source_sha256=stem_ref["sha256"],
        threshold=0.75,
        minimum_gap_seconds=0.13,
    )
    return peak, "User-supplied time-aligned StemLab drum stem"


def make_projects(root, local_master, drum_stem):
    audio, recording, _, _, clock, source = source_inputs(root, local_master)
    cues = root / "shutter-structure.lrc"
    cues.write_text("".join(f"[00:{at:05.2f}]{name}\n" for name, at in CUES), encoding="utf-8")
    source["cue_sha256"] = pin(cues)["sha256"]
    if drum_stem is None:
        peak = dict(
            name="Low", file=pin(recording), axis="low_peak", threshold=0.75, minimum_gap_seconds=0.13
        )
        drive = "Band-filtered master peak proxy, not an isolated drum stem"
    else:
        peak, drive = drum_analysis(root, drum_stem.resolve(), audio, clock)
    source["shutter_transient_drive"] = drive
    source["shutter_transient_recording_sha256"] = peak["file"]["sha256"]
    source["shutter_transient_audio_sha256"] = peak.get("source_sha256", source["source_sha256"])
    rate = source["sample_rate"]
    template = dict(
        schema="framerudiments.project.v1",
        title="Star Lights Glow: Infinity Shutters",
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
    for key, width, height in CASES:
        data = deepcopy(template)
        data.update(
            width=width,
            height=height,
            layers=[
                dict(
                    id="shutters",
                    type="sonic-visualiser",
                    mode="infinity-shutters",
                    bounds=[0, 0, width, height],
                    palette=["#66e9ea", "#ac9af5", "#83b4fa", "#f0e7ff"],
                    spectrum=dict(file=pin(recording), bands=BANDS, gain=1.65),
                    peaks=[peak],
                    lifetime_seconds=0.72,
                    shutters=dict(
                        sides=6,
                        layers=15,
                        position=[0.5, 0.5],
                        reactive=True,
                        twist_lanes=[peak["name"]],
                        beat=dict(subdivision_beats=1, release=0.18),
                    ),
                    stage_track=dict(
                        default=dict(travel=0.65, aperture=0.48, twist=0.42, haze=0.34, response=0.85),
                        cues={
                            "Build": dict(
                                transition_seconds=0.4, state=dict(travel=0.92, aperture=0.62, haze=0.44)
                            ),
                            "Hold": dict(transition_seconds=0, state=dict(travel=0, response=0)),
                            "Drop": dict(
                                transition_seconds=0.3, state=dict(travel=1.45, aperture=0.65, response=1.0)
                            ),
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
    boundaries = {name: round((at - START) * FPS) for name, at in CUES}
    hold = range(boundaries["Hold"], boundaries["Drop"])
    samples = sorted(
        {
            0,
            *range(7, round((END - START) * FPS), 15),
            *hold,
            *(f + d for f in boundaries.values() for d in (-1, 0, 1, 30)),
        }
    )
    proof = {}
    for key, project in projects.items():
        hashes, reports = {}, {}
        with closing(Compositor(project, layer_cache=False)) as comp:
            for i in samples:
                image, _ = comp.frame(i)
                row = comp.frame_reports()["shutters"]
                assert abs(row["source_seconds"] - (START + i / FPS)) < 1e-8
                reports[i] = row["shutters"]
                hashes[i] = sha256(image.tobytes()).hexdigest()
                if key == "widescreen" and i == boundaries["Drop"] + 30:
                    image.save(output / "poster.png")
            assert (
                sha256(comp.frame(boundaries["Drop"])[0].tobytes()).hexdigest() == hashes[boundaries["Drop"]]
            )
        with closing(Compositor(project, layer_cache=False)) as cold:
            assert sha256(cold.frame(hold[-1])[0].tobytes()).hexdigest() == hashes[hold[-1]]
            assert (
                sha256(cold.frame(boundaries["Drop"])[0].tobytes()).hexdigest() == hashes[boundaries["Drop"]]
            )
        previous = "Default"
        for name, idx in boundaries.items():
            assert reports[idx - 1]["stage"]["name"] == previous
            assert reports[idx]["stage"]["name"] == name
            assert reports[idx]["stage"]["cue_seconds"] == dict(CUES)[name]
            previous = name
        assert len({hashes[i] for i in hold}) == 1, f"{key}: held shutters still move"
        assert len({hashes[i] for i in samples if i >= boundaries["Drop"]}) >= 5
        assert any(reports[i]["drum"] > 0 for i in samples if i >= boundaries["Drop"])
        assert len({tuple(reports[i]["low_mid_high"]) for i in samples if i >= boundaries["Drop"]}) >= 5
        proof[key] = dict(
            hold_native_sha256=hashes[hold.start],
            hold_frame_count=len(hold),
            stage_boundaries={name: reports[frame]["stage"] for name, frame in boundaries.items()},
            distinct_post_drop_frames=len({hashes[i] for i in samples if i >= boundaries["Drop"]}),
            post_drop_report=reports[boundaries["Drop"] + 30],
            deterministic_cold_seek=True,
        )
    return dict(
        authored_cues={name: {"source_seconds": at, "frame": boundaries[name]} for name, at in CUES},
        sampled_frames=samples,
        hold_range=[hold.start, hold.stop - 1],
        modes=proof,
    )


def qualify(output, local_master, drum_stem):
    temporary_preflight(output.parent)
    output.mkdir()
    projects, source = make_projects(output / "inputs", local_master, drum_stem)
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
    assert len({video["pcm_sha256"] for video in videos.values()}) == 1, "Aspect ratio changed decoded audio"
    result = dict(
        schema="framerudiments.infinity-shutters-gallery.v1",
        status="passed",
        source=source,
        videos=videos,
        identical_pcm=True,
        **proof,
    )
    write(output / "evidence.json", result)
    (output / "index.html").write_text(
        HTML.replace("DRIVE_DESCRIPTION", source["shutter_transient_drive"]), encoding="utf-8"
    )
    print(json.dumps(result), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Infinity Shutters · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#081024;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e9ea}p{max-width:77ch}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}
.portrait{max-width:360px}
</style>
<h1>Infinity Shutters</h1>
<p>A tunnel of nested shutters travels inward, holds still, then opens and surges again.
Both aspect ratios use <em>Star Lights Glow (Mystery Liquid Kick)</em> by Bass Ben &amp; Friends,
a bundled StemLab demo. The visual Build, Hold and Drop cues are authored for the demonstration.
Beat phase is an estimate; the soundtrack is not retimed.</p>
<section><h2>Native widescreen</h2><video controls playsinline preload="metadata" poster="poster.png"
 src="widescreen/video.mp4" aria-label="Infinity Shutters in widescreen"></video></section>
<section class="portrait"><h2>Native portrait</h2>
<video controls playsinline preload="metadata" src="portrait/video.mp4" aria-label="Infinity Shutters in portrait"></video>
</section>
<p>Transient input: DRIVE_DESCRIPTION. The software licence does not relicense the music.</p>
<p><a href="evidence.json">Source, frame and audio checks</a> · <a href="../">All visualisations</a></p>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--master", type=Path, help="Use an exact local copy of the pinned StemLab demo master"
    )
    parser.add_argument(
        "--drum-stem",
        type=Path,
        help="Optional full-length StemLab drum stem already sample-aligned to the pinned master",
    )
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master, args.drum_stem)
