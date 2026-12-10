"""Render the four authored visual treatments against one pinned StemLab excerpt."""

from argparse import ArgumentParser
from contextlib import ExitStack, closing
from copy import deepcopy
from hashlib import sha256
from html import escape
from itertools import combinations
import json
from math import ceil, sin, tau
import os
from pathlib import Path
from shutil import copyfile
import subprocess

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_visualisers import SonicVisualiserLayer
from qualify_club_lens import PLATE_FPS, make_plates, stage_plate
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_release_visuals import check_media
from qualify_sonic_visualisers import pin, write

CASES = {"widescreen": (384, 216), "portrait": (216, 384)}
FRAMES = round((END - START) * FPS)
LABEL = 30
GAP = 8
FONT = Path(os.environ.get("FRAMERUDIMENTS_TEST_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def peak(recording, name, axis):
    return dict(name=name, file=pin(recording), axis=axis, threshold=0.4 if axis == "snare_peak" else 0.56, minimum_gap_seconds=0.085)


def template(size, source, audio, clock, cues):
    rate = source["sample_rate"]
    return dict(
        schema="framerudiments.project.v1",
        title="Star Lights Glow: visual suite",
        artist=source["artist"],
        purpose="visualiser",
        fps=FPS,
        width=size[0],
        height=size[1],
        audio=dict(source=pin(audio), sample_rate=rate, start_sample=round(START * rate),
                   end_sample=round(END * rate), fade_seconds=0),
        clock=clock,
        cues=pin(cues),
        background=dict(colour="#0a1022"),
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
    )


def temporal_plate(size, frame, font):
    plate = stage_plate(size, frame, font)
    draw = ImageDraw.Draw(plate)
    width, height = size
    phase = frame / PLATE_FPS
    # Wide light paths visibly cross the boundaries of the authored time masks.
    for y, color, rim, speed, skew in (
        (0.315, "#258faf", "#9cf5ff", 0.87, 0),
        (0.780, "#80569c", "#edbaff", 1.20, 0.5),
    ):
        line = [(x, round(height * (y + 0.055 * sin(tau * (x / width + skew - phase * speed)))))
                for x in range(0, width + 8, 4)]
        draw.line(line, fill=color, width=4)
        draw.line(line, fill=rim, width=1)
        for shift in (0, 0.5):
            x = round(width * ((phase * speed + shift) % 1))
            p = round(height * (y + 0.055 * sin(tau * (x / width + skew - phase * speed))))
            draw.ellipse((x - 4, p - 4, x + 4, p + 4), fill=rim)
    return plate


def clean_plate(root, aspect, size):
    return dict(id="plate", type="sonic-visualiser", mode="club-lens", bounds=[0, 0, *size],
                club_lens=dict(footage=dict(manifest=make_plates(root, aspect, size, FONT, plate_fn=temporal_plate)), reactive=False),
                stage_track=dict(default=dict(grade=0, hue=0, beam=0)))


def beat_prism_projects(base, plate, snare_cues):
    base = dict(base, layers=[plate], cues=pin(snare_cues))
    slit = deepcopy(base)
    slit["post_effects"] = dict(temporal_fx=dict(slit_scan=dict(axis="x", strips=12, history_frames=20)))
    prism = deepcopy(base)
    prism["post_effects"] = dict(temporal_fx=dict(beat_prism=dict(
        regions=[
            dict(id="left-trail", rect=[0.0, 0.0, 0.42, 1.0], delay_beats=0.5),
            dict(id="right-hold", rect=[0.58, 0.0, 1.0, 1.0], hold_cue="Snare"),
        ],
        rejoin_cues=["Drop"],
        rejoin_grid_beats=1,
        rejoin_hold_beats=1,
    )))
    return [("Untreated", base), ("Ordinary slit scan", slit), ("Beat Prism", prism)]


def snare_hold_cues(root, base, structure, lane):
    # Reuse the native peak detector with the pinned, filtered StemLab axis.
    project_path = root / "cue-analysis.json"
    write(project_path, dict(base, layers=[]))
    project = Project.load(project_path)
    peak_layer = dict(id="snare-analysis", type="sonic-visualiser", mode="club-lens",
                      bounds=[0, 0, base["width"], base["height"]],
                      club_lens=dict(reactive=False), peaks=[lane])
    with closing(SonicVisualiserLayer(project, peak_layer)) as analyser:
        hits = [time for time, _, _ in analyser.events]
    require(any(START + 0.1 < when < 19.5 for when in hits),
            "No configured filtered-master snare-band peaks before drop")
    path = root / "beat-prism-cues.lrc"
    path.write_text(structure.read_text(encoding="utf-8")
                    + "".join(f"[00:{time:09.6f}]Snare\n" for time in hits), encoding="utf-8")
    return path, hits


def typography_demo_projects(base, plate, recording, phase_beats):
    width, height = base["width"], base["height"]
    unit = min(width, height)
    layer = dict(
        id="choreographed-title", type="type-choreography", bounds=[0, 0, width, height],
        text="STAR LIGHTS",
        style=dict(box=[round(width * 0.05), round(height * 0.70), round(width * 0.95), round(height * 0.99)],
                   font_size=round(unit * 0.14), min_font_size=round(unit * 0.065), colour="#fff7ec", stroke=1),
        hats=dict(file=pin(recording), axes=["hat_peak"], gain=3.0, threshold=0.04, release_seconds=0.12),
        bass=dict(file=pin(recording), frequency_hz=[35, 160]),
        choreography=dict(stagger_beats=0.11, outline_px=2, drift_px=14, flick_px=15,
                          settle=dict(beats_per_bar=4, phase_beats=phase_beats, hold_beats=0.06, recover_beats=0.28)),
        stage_track=dict(default=dict(response=0.66, bass=0.58), cues={
            "Build": dict(state=dict(response=0.85, bass=0.76), transition_seconds=0.45),
            "Drop": dict(state=dict(hats=1, bass=1, response=1), transition_seconds=0.23),
            "Breakdown": dict(state=dict(response=0.55, bass=0.45), transition_seconds=0.48),
        }),
    )
    still = deepcopy(layer)
    still["stage_track"] = dict(default=dict(response=0))
    return [("Read layer only", dict(base, layers=[plate, still])),
            ("Beat and band accents", dict(base, layers=[plate, layer]))]


def fit_layout(size, count, columns=None):
    width, height = size
    cols = columns or count
    rows = (count + cols - 1) // cols
    return (cols * (width + GAP) - GAP, rows * (height + LABEL + GAP) - GAP), [
        (i % cols * (width + GAP), i // cols * (height + LABEL + GAP)) for i in range(count)
    ]


def check_video(ffmpeg, ffprobe, path, size, rate, *, duration=END - START):
    check_media(ffprobe, path, size, rate, duration=duration)
    subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], check=True)
    return audio_digest(ffmpeg, path)


def qualified_video(root, audio, path, projects, size, rate, ffmpeg, ffprobe, *,
                    drop=None, interval=(START, END), columns=None):
    clip_start, clip_end = interval
    frames = round((clip_end - clip_start) * FPS)
    poster = path.with_suffix(".png")
    screen, positions = fit_layout(size, len(projects), columns)
    font = ImageFont.load_default(size=16)
    labels = Image.new("RGB", screen, "#0c162b")
    for (x, y), (label, _) in zip(positions, projects, strict=True):
        ImageDraw.Draw(labels).text((x + 10, y + LABEL // 2), label, font=font, anchor="lm", fill="#aeecff")
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_frames = {0, *range(13, frames, 24)}
    if drop is not None:
        sample_frames.update((drop - 1, drop, drop + 1))
    sample_hashes = {}
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "rawvideo", "-pixel_format",
        "rgb24", "-video_size", f"{screen[0]}x{screen[1]}", "-framerate", str(FPS), "-i", "-",
        "-i", str(audio), "-filter:a", f"atrim=start_sample={round(clip_start * rate)}:"
        f"end_sample={round(clip_end * rate)},asetpts=PTS-STARTPTS",
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-threads", "3", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(path),
    ]
    loaded = []
    for i, (_, data) in enumerate(projects):
        project_file = root / f"{path.parent.name}-{path.stem}-{i}.json"
        write(project_file, data)
        loaded.append(Project.load(project_file))
    cue_proof = {}
    with ExitStack() as stack:
        comps = [stack.enter_context(closing(Compositor(p, layer_cache=False))) for p in loaded]
        if path.parent.name == "beat-ramp":
            musical = comps[1]
            timing = next(row for row in musical.evidence()["performance_score"]["cues"] if row["name"] == "Drop")
            frame = ceil((timing["source_seconds"] - START) * FPS - 1e-8)
            require(timing["snapped"] and timing["transition_beats"] == 0.5, "Expected a quantized half-beat fade")
            require(timing["source_seconds"] > timing["authored_source_seconds"], "Expected audible grid after cue")
            musical.frame(frame - 1)
            require(musical.evidence()["performance_score"]["last_used"]["cue"] != "Drop", "Beat cue arrived early")
            musical.frame(frame)
            require(musical.evidence()["performance_score"]["last_used"]["cue"] == "Drop", "Beat cue arrived late")
            cue_proof = dict(first_quantized_frame=frame, authored_source_seconds=timing["authored_source_seconds"],
                             quantized_source_seconds=timing["source_seconds"], transition_beats=0.5)
            sample_frames.update((frame - 1, frame, frame + 1))
        if path.parent.name == "cue-sync":
            raw, aligned = comps
            marker = next(row for row in aligned.evidence()["midi_controls"]["capture"]["cue_anchors"]
                          if row["label"] == "Drop")
            frame = marker["first_frame"]
            raw_frame = ceil((marker["authored_source_seconds"] - START) * FPS - 1e-8)
            require(raw_frame < frame, "Expected the visual cue after the authored cue")
            aligned.frame(frame - 1)
            require(aligned.evidence()["performance_score"]["last_used"]["cue"] != "Drop",
                    "Visual Drop arrived before its resolved marker")
            aligned.frame(frame)
            report = aligned.evidence()
            require(report["performance_score"]["last_used"]["cue"] == "Drop"
                    and "/midi/cc/1/16" in report["midi_controls"]["last_used"]["active_controls"],
                    "Expected MIDI and visual Drop on the same frame")
            raw.frame(raw_frame)
            raw_report = raw.evidence()
            require(raw_report["performance_score"]["last_used"]["cue"] != "Drop"
                    and "/midi/cc/1/16" in raw_report["midi_controls"]["last_used"]["active_controls"],
                    "Expected original-cue MIDI to lead the quantized visual Drop")
            cue_proof = dict(raw_midi_frame=raw_frame, resolved_midi_and_visual_frame=frame)
            sample_frames.update((raw_frame, frame - 1, frame, frame + 1))
        if path.parent.name == "midi-release":
            held = comps[1]
            take = held.effect_graph_controls.take
            end = next((f for f in range(FRAMES)
                        if 0 < take.report_at(f)["control_weights"].get("/midi/cc/1/16", 0) < 1), None)
            require(end is not None, "Expected a partial release on the rendered beat grid")
            held.frame(end)
            weight = held.evidence()["midi_controls"]["last_used"]["control_weights"]["/midi/cc/1/16"]
            require(0 < weight < 1, "Release must blend with the live score in the native compositor")
            cue_proof = dict(hold_beats=0.5, release_beats=0.25, first_release_frame=end, release_weight=weight)
            sample_frames.update((end - 1, end, end + 1))
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            try:
                for i in range(frames):
                    panels = [comp.frame(i)[0].convert("RGB") for comp in comps]
                    present = labels.copy()
                    for (x, y), panel in zip(positions, panels, strict=True):
                        require(panel.size == size, "Unexpected native panel size")
                        present.paste(panel, (x, y + LABEL))
                    encoder.stdin.write(present.tobytes())
                    if i == (drop - 6 if drop is not None else frames // 2):
                        present.save(poster)
                    if i in sample_frames:
                        hashes = [sha256(panel.tobytes()).hexdigest() for panel in panels]
                        sample_hashes[i] = hashes
            except BaseException:
                encoder.kill()
                raise
            finally:
                encoder.stdin.close()
            require(encoder.wait() == 0, "Gallery FFmpeg encode failed")
        for seek in sorted(sample_frames, reverse=True)[::3]:
            actual = [sha256(c.frame(seek)[0].convert("RGB").tobytes()).hexdigest() for c in comps]
            require(actual == sample_hashes[seek], f"Render after seek differs at frame {seek}")
    for seek in sorted(sample_frames)[len(sample_frames) // 2::100]:
        for j, project in enumerate(loaded):
            with closing(Compositor(project, layer_cache=False)) as cold:
                actual = sha256(cold.frame(seek)[0].convert("RGB").tobytes()).hexdigest()
                require(actual == sample_hashes[seek][j], f"Cold seek differs at frame {seek}")
    for left, right in combinations(range(len(projects)), 2):
        require(any(row[left] != row[right] for row in sample_hashes.values()),
                f"Treatments must visibly differ: {projects[left][0]} vs {projects[right][0]}")
    if drop is not None:
        require(sample_hashes[drop - 1][0] != sample_hashes[drop - 1][2], "Beat Prism must split before the drop")
        require(sample_hashes[drop][0] == sample_hashes[drop][2], "Beat Prism must rejoin at the drop")
        require(sample_hashes[drop + 1][0] == sample_hashes[drop + 1][2], "Beat Prism must hold the reunion")
    return dict(
        source_frames=frames, fps=FPS, panel_size=size, composite_size=screen,
        labels=[label for label, _ in projects],
        sha256=sha256(path.read_bytes()).hexdigest(),
        decoded_pcm_sha256=check_video(ffmpeg, ffprobe, path, screen, rate, duration=clip_end - clip_start),
        native_samples=sample_hashes, cold_and_backward_seek_verified=True, drop_frame=drop, **cue_proof,
    )


def gallery_html(source, clips, drop):
    descriptions = {
        "beat-prism": ("Beat Prism", f"Half-beat trail and snare-band hold reunite at {drop / FPS:.3f}s on the estimated grid."),
        "relight": ("Relight the Set", "Geometry-aware lighting with and without musical response."),
        "type-choreography": ("Type Choreography", "The lead title stays put; its echo reacts around it."),
        "performance-score": ("Performance Score", "One motif; compare file tempo, the song beat grid, and named section markers."),
        "beat-ramp": ("Beat-clocked cues", "Watch the right-hand Drop cue wait for the next beat, then fade over half a beat."),
        "cue-sync": ("MIDI plus visual cues", "The left-hand MIDI follows the original cue. On the right it waits for the visual Drop."),
        "midi-release": ("MIDI holds and releases", "The same gesture returns abruptly on the left and blends back with the live score on the right."),
    }
    sections = []
    for slug, variants in clips.items():
        name, detail = descriptions[slug]
        players = "".join(
            f'<figure class="{aspect}"><figcaption>{aspect.capitalize()}</figcaption>'
            f'<video controls playsinline preload="none" aria-label="{name}, {aspect}" '
            f'poster="{slug}/{aspect}.png" src="{slug}/{aspect}.mp4"></video>'
            f'<a href="{slug}/{aspect}.mp4">Open MP4</a></figure>'
            for aspect in variants
        )
        sections.append(f'<section id="{slug}"><h2>{name}</h2><p>{detail}</p>{players}</section>')
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Visual Performance Suite | FrameRudiments</title>
<style>
body{{margin:auto;max-width:73rem;padding:1.5rem;background:#0b1122;color:#eaf0fd;font:1rem/1.55 system-ui}}
section{{margin:2rem 0}} figure{{margin:1.5rem 0}} video{{display:block;width:100%;background:#070b15}}
.portrait{{max-width:32rem}} a{{color:#9de7fa}}
</style>
<main><h1>Visual Performance Suite</h1>
<p>Original demo artwork over the same seven seconds of <em>{escape(source["title"])}</em>
by {escape(source["artist"])}. These are independent native viewport renders at 60 fps.
Sync uses an estimated grid and band-filtered master signals, not isolated stems.
The cue names and MIDI controller moves were authored for this demo.</p>
{"".join(sections)}
<p><a href="evidence.json">Render verification</a> · <a href="../">All visualisations</a></p></main></html>
"""


def run(output, local_master):
    from relight_suite_demo import relight_demo_layer
    from performance_score_suite_demo import midi_release_demo_projects, performance_demo_projects, score_synced_demo_projects

    ffmpeg, ffprobe = binaries()
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    audio, recording, _, _, clock, source = source_inputs(root, local_master, expanded_percussion=True)
    anchors = json.loads((root / clock["beat_grid"]["path"]).read_text(encoding="utf-8"))["beats"]
    target = min((t for t in anchors if 19.5 < t < 21.5), key=lambda t: abs(t - 20.5))
    drop = ceil((target - START) * FPS - 1e-8)
    cue = root / "suite-cues.lrc"
    cue.write_text(f"[00:18.00]Build\n[00:{target - 0.025:05.2f}]Drop\n[00:22.50]Breakdown\n", encoding="utf-8")
    source["cue_sha256"] = pin(cue)["sha256"]
    local_font = root / "gallery-font.ttf"
    copyfile(FONT, local_font)
    rate = source["sample_rate"]
    lanes = [peak(recording, name, axis) for name, axis in (
        ("Low", "low_peak"), ("Snare", "snare_peak"), ("Hat", "hat_peak"), ("Vocal", "vocal_band")
    )]
    snare_cues, peaks = snare_hold_cues(root, template(CASES["widescreen"], source, audio, clock, cue), cue, lanes[1])
    source["beat_prism_hold_cue_sha256"] = pin(snare_cues)["sha256"]
    source["filtered_master_snare_peak_seconds"] = peaks
    clips = {}
    for aspect, size in CASES.items():
        base = template(size, source, audio, clock, cue)
        base["font"] = pin(local_font)
        plate = clean_plate(root, aspect, size)
        lighting = relight_demo_layer([0, 0, *size], pin(recording), lanes, cue="Drop")
        unlit = relight_demo_layer([0, 0, *size], pin(recording), lanes, reactive=False, cue="Drop")
        performance = performance_demo_projects(root, aspect, base, plate)
        ordinary = performance[0][1]
        beat_score = deepcopy(ordinary)
        beat_score["performance_score"]["cues"]["Build"].pop("transition_seconds")
        beat_score["performance_score"]["cues"]["Build"]["transition_beats"] = 1.5
        beat_score["performance_score"]["cues"]["Drop"].pop("transition_seconds")
        beat_score["performance_score"]["cues"]["Drop"].update(transition_beats=0.5, quantize_beats=1)
        treatments = {
            "beat-prism": beat_prism_projects(base, plate, snare_cues),
            "relight": [("Audio response off", dict(base, layers=[unlit])), ("Depth and normals", dict(base, layers=[lighting]))],
            "type-choreography": typography_demo_projects(base, plate, recording, anchors.index(target) % 4),
            "performance-score": performance,
            "beat-ramp": [("Seconds", ordinary), ("Beat-clocked", beat_score)],
            "cue-sync": score_synced_demo_projects(root, aspect, beat_score),
            "midi-release": midi_release_demo_projects(root, aspect, beat_score),
        }
        for slug, projects in treatments.items():
            clips.setdefault(slug, {})[aspect] = qualified_video(
                root, audio, output / slug / f"{aspect}.mp4", projects, size, rate, ffmpeg, ffprobe,
                drop=drop if slug == "beat-prism" else None,
            )
    audio_hashes = {r["decoded_pcm_sha256"] for variants in clips.values() for r in variants.values()}
    require(len(audio_hashes) == 1, "Comparison soundtrack mismatch")
    write(output / "evidence.json", dict(schema="framerudiments.visual-performance-suite.v1", status="passed",
          source=source, estimated_beat_source_seconds=target, first_visible_drop_frame=drop, clips=clips))
    (output / "index.html").write_text(gallery_html(source, clips, drop), encoding="utf-8")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    run(args.output.resolve(), args.local_master)


if __name__ == "__main__":
    main()
