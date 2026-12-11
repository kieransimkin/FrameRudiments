"""Qualify original optics, matter, kinetic, and depth effects on a pinned song."""
from argparse import ArgumentParser
from contextlib import closing
from copy import deepcopy
from html import escape
import json
from math import ceil
from pathlib import Path

from framerudiments import Compositor, Project
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_show_pack import FAMILIES
from qualify_pressure_emblem import FPS, source_inputs
from qualify_sonic_visualisers import pin, write
from qualify_ukf_visual_suite import clean_plate, peak, qualified_video, require, snare_hold_cues, template

START, END = 19.0, 22.5
CASES = {"widescreen": (384, 216), "portrait": (216, 384)}
PALETTES = {
    "optics": ["#71e4ed", "#a37aff", "#ffe6c4", "#ff836e"],
    "matter": ["#6de5e9", "#f7cc88", "#ba81fa", "#fff3c6"],
    "kinetic": ["#57e8bc", "#ff83a0", "#7e9fff", "#ffe394"],
}
TITLES = {"optics": "Optics", "matter": "Material studies", "kinetic": "Kinetic graphics", "depth-echo": "Depth Echo"}
NAMES = {"moire-gate": "Moire Gate", "ferrofluid-bloom": "Ferrofluid Bloom"}
BANDS = [[35, 180], [180, 1500], [1500, 9000]]


def name(mode):
    return NAMES.get(mode, mode.replace("-", " ").title())


def make_base(size, source, audio, clock, cues):
    base = template(size, source, audio, clock, cues)
    r = source["sample_rate"]
    base["audio"].update(start_sample=round(START*r), end_sample=round(END*r))
    base["title"] = "Star Lights Glow: Visual Effects Pack"
    return base


def project_for(base, size, recording, family, mode, index, *, reactive):
    layer = dict(
        id="show-effect", type="sonic-visualiser", mode=mode, bounds=[0, 0, *size],
        opacity=1, palette=PALETTES[family], seed=24 + index, lifetime_seconds=0.72,
        spectrum=dict(file=pin(recording), bands=BANDS, gain=1.45),
        peaks=[peak(recording, "Kick band", "low_peak"), peak(recording, "Snare band", "snare_peak"),
               peak(recording, "Hat band", "hat_peak")],
        show_effect=dict(amount=.87, speed=.53, density=.66, phase=.1 + index*.13,
                         reactive=reactive, beat_clock="source"),
        stage_track=dict(cues={"Build": {"state": {"amount": 0.64, "density": 0.48}, "transition_beats": 1},
                               "Drop": {"state": {"amount": .98, "density": .76}, "transition_beats": .5}}),
    )
    return dict(base, layers=[layer])


def audio_ab(root, role, project, frames):
    path = root / f"{role}-dry.json"
    dry = deepcopy(project)
    dry["layers"][0]["show_effect"]["reactive"] = False
    write(path, dry)
    wet_path = root / f"{role}-wet.json"
    write(wet_path, project)
    changed = []
    with (closing(Compositor(Project.load(wet_path), layer_cache=False)) as wet,
          closing(Compositor(Project.load(path), layer_cache=False)) as silent):
        for f in frames:
            wet_image = wet.frame(f)[0]
            dry_image = silent.frame(f)[0]
            if wet_image.tobytes() != dry_image.tobytes():
                changed.append(f)
        frame = frames[-1]
        report = wet.frame_reports()["show-effect"]["show_effect"]
        require(bool(changed), f"{role} had no measured change when its audio was disabled")
        require(report["beat"] == wet.context(frame).source_beat, f"{role} must follow source beat")
    return changed


def html(source, families):
    sections = []
    for slug, layouts in families.items():
        heading = TITLES[slug]
        players = "".join(
            f'<figure class="{aspect}"><figcaption>{aspect.capitalize()}</figcaption>'
            f'<video controls playsinline preload="none" aria-label="{heading}, {aspect}" '
            f'poster="{slug}/{aspect}.png" src="{slug}/{aspect}.mp4"></video>'
            f'<a href="{slug}/{aspect}.mp4">Open MP4</a></figure>'
            for aspect in layouts)
        sections.append(f'<section id="{slug}"><h2>{heading}</h2>{players}</section>')
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Show Effects Pack | FrameRudiments</title>
<style>
body{{margin:auto;max-width:73rem;padding:1.5rem;background:#0b1122;color:#eaf0fd;font:1rem/1.55 system-ui}}
section{{margin:2rem 0}} figure{{margin:1.5rem 0}} video{{display:block;width:100%;background:#070b15}}
.portrait{{max-width:38rem}} a{{color:#9de7fa}}
</style>
<main><h1>Show Effects Pack</h1>
<p>Optics, materials, kinetic graphics and depth-based timing over the same excerpt of
<em>{escape(source["title"])}</em> by {escape(source["artist"])}. All panels are native renders
at 60 fps, not crops. This demo drives effects with an estimated beat grid and filtered master
bands, not isolated stems. The soundtrack is identical throughout.</p>
{"".join(sections)}
<p><a href="evidence.json">Render verification</a> · <a href="../">All visualisations</a></p></main></html>"""


def run(output, local_master, *, include_depth=True):
    ffmpeg, ffprobe = binaries()
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    audio, recording, _, _, clock, source = source_inputs(root, local_master, expanded_percussion=True)
    anchors = json.loads((root / clock["beat_grid"]["path"]).read_text(encoding="utf-8"))["beats"]
    target = min((t for t in anchors if 20 < t < 21.8), key=lambda t: abs(t - 20.5))
    drop = ceil((target - START) * FPS - 1e-8)
    cue = root / "show-cues.lrc"
    cue.write_text(f"[00:19.40]Build\n[00:{target - 0.025:05.2f}]Drop\n", encoding="utf-8")
    source.update(source_seconds=[START, END], cue_sha256=pin(cue)["sha256"])
    clips, comparison = {}, {}
    if include_depth:
        snare_cues, hits = snare_hold_cues(root, make_base(CASES["widescreen"], source, audio, clock, cue),
                                         cue, peak(recording, "Snare band", "snare_peak"))
        source.update(depth_hold_cue_sha256=pin(snare_cues)["sha256"], filtered_master_snare_peak_seconds=hits)
    for aspect, size in CASES.items():
        base = make_base(size, source, audio, clock, cue)
        for family, modes, _ in FAMILIES:
            projects = []
            for i, mode in enumerate(modes):
                project = project_for(base, size, recording, family, mode, i, reactive=True)
                compare = audio_ab(root, f"{aspect}-{mode}", project, (11, drop-1, drop, drop+13, drop+27, 172))
                comparison.setdefault(mode, {})[aspect] = compare
                projects.append((name(mode), project))
            clips.setdefault(family, {})[aspect] = qualified_video(
                root, audio, output / family / f"{aspect}.mp4", projects, size,
                source["sample_rate"], ffmpeg, ffprobe, interval=(START, END), columns=2)
        if include_depth:
            from depth_echo_pack_demo import depth_echo_demo_projects
            projects = depth_echo_demo_projects(base, clean_plate(root, f"depth-{aspect}", size), snare_cues)
            clips.setdefault("depth-echo", {})[aspect] = qualified_video(
                root, audio, output / "depth-echo" / f"{aspect}.mp4", projects, size,
                source["sample_rate"], ffmpeg, ffprobe, interval=(START, END), drop=drop)
    hashes = {r["decoded_pcm_sha256"] for rows in clips.values() for r in rows.values()}
    require(len(hashes) == 1, "All comparisons must use the same decoded soundtrack")
    write(output / "evidence.json", dict(schema="framerudiments.show-effects.v1", status="passed",
          source=source, clips=clips, audio_on_off_differing_frames=comparison)
          )
    (output / "index.html").write_text(html(source, clips), encoding="utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-master", type=Path)
    parser.add_argument("--no-depth", action="store_true", help="Develop show artwork without the depth comparison")
    args = parser.parse_args()
    run(args.output.resolve(), args.local_master, include_depth=not args.no_depth)
