"""Render and verify a beat-spaced handoff between two artwork looks."""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
from hashlib import sha256
from html import escape
from pathlib import Path
from subprocess import PIPE, Popen

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_cue_inspection import inspect_artwork_cues
from qualify_impact_effects import CASES, END, FRAMES, FPS, START, demo_plate
from qualify_pressure_emblem import source_inputs
from qualify_sonic_visualisers import pin, write
from qualify_ukf_visual_suite import check_video, peak, require, template

ANCHORS = ((19.62, "Wash"), (20.50, "Glass"), (21.30, "Release"), (21.9, "Clean"))
MIXED_CUES = ((20.18, "Drop"), (22.3, "Quiet"))
CUE_GUARD = {"Drop": {"after_beats": .8}}
LABEL, FOOTER = 47, 59


STYLES = {
    "Wash": {"mode": "contour-ink", "palette": ["#12275a", "#2577ad", "#30c3d6", "#f2f2ea"],
             "amount": .78, "density": .35, "phase": .08, "seed": 142},
    "Glass": {"mode": "contour-ink", "palette": ["#501521", "#b34030", "#ea8f48", "#ffebac"],
              "amount": .96, "density": .76, "phase": .63, "seed": 39},
}


STYLE_SHIFT = (20.8, "Ink Shift")
STYLE_LOCK = (21.15, "Ink Lock")
SHIFT_RULE = {"palette": ["#101b3c", "#486eba", "#6bcfc0", "#eaffda"], "amount": .72,
              "density": .55, "end_cue": STYLE_LOCK[1], "transition_clock": "beats"}


def project(base, size, recording, *, blend, styles, scripted=False):
    timing = dict(source="cue", cue_names=["Wash", "Glass"], lead_seconds=.36,
                  release_cue_names=["Release"], clear_cue_names=["Clean"])
    if blend or scripted:
        timing["handoff_beats"] = .6
    effect = dict(id="art", type="sonic-visualiser", mode="contour-ink" if styles else "stained-glass", bounds=[0, 0, *size],
                  palette=["#ffbe7a", "#61ddd8", "#c48fff", "#ff6b9d"], seed=143,
                  spectrum=dict(file=pin(recording)), show_effect=dict(impact_timing=timing,
                      cue_looks=STYLES if styles else {"Wash": "darkroom-sweep", "Glass": "stained-glass"},
                      amount=.97, density=.52, phase=.13))
    if scripted and blend:
        effect["show_effect"]["cue_looks"] = {
            **STYLES, "Glass": {**STYLES["Glass"], "style_cues": {STYLE_SHIFT[1]: SHIFT_RULE}},
        }
    return dict(base, layers=[effect])


def mixed_project(base, size, recording, *, blend, protected=False):
    lane = peak(recording, "Snare band", "snare_peak")
    lane["minimum_gap_seconds"] = 1.05
    return dict(base, layers=[dict(
        id="art", type="sonic-visualiser", mode="radial-punch", bounds=[0, 0, *size],
        spectrum=dict(file=pin(recording)), peaks=[lane],
        show_effect=dict(
            amount=.96, density=.59, beat_clock="source", peak_lanes=["Snare band"],
            cue_looks={"Drop": {"mode": "radial-punch", "seed": 24},
                       "Snare band": {"mode": "tape-splice", "seed": 39, "density": .7}},
            impact_timing=dict(source="cue+peak", cue_names=["Drop"], lead_beats=.65,
                               tail_seconds=.4, clear_cue_names=["Quiet"],
                               handoff_beats=.5 if blend else 0.,
                               **({"cue_peak_guards": CUE_GUARD} if protected else {})),
        ),
    )])


def run_variant(root, output, base, size, recording, audio, source, ffmpeg, ffprobe, aspect, *,
                styles=False, scripted=False, mixed=False, protected=False):
    mixed = mixed or protected
    panel_w, panel_h = size
    screen = (2*panel_w + 8, panel_h + LABEL + FOOTER)
    paths = [root / f"{output.name}-{aspect}-{kind}.json" for kind in ("cut", "blend", "clean")]
    for path, blend in zip(paths[:2], (False, True), strict=True):
        write(path, mixed_project(base, size, recording, blend=blend or protected, protected=blend and protected)
              if mixed else
              project(base, size, recording, blend=blend, styles=styles, scripted=scripted))
    write(paths[2], dict(base, layers=[]))
    rate = source["sample_rate"]
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "rawvideo", "-pixel_format",
               "rgb24", "-video_size", f"{screen[0]}x{screen[1]}", "-framerate", str(FPS), "-i", "-",
               "-i", str(audio), "-filter:a",
               f"atrim=start_sample={round(START*rate)}:end_sample={round(END*rate)},asetpts=PTS-STARTPTS",
               "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-threads", "3", "-preset", "veryfast",
               "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
               str(output / f"{aspect}.mp4")]
    observed, hits, sampled = [], {}, {}
    best = None
    cue_styles, mixed_impacts, guarded_hits = {}, [], []
    guard_verified = False
    style_samples = []
    incoming_look = "contour-ink" if styles else "stained-glass"
    with ExitStack() as stack:
        cut, blend, clean = [stack.enter_context(closing(Compositor(Project.load(path), layer_cache=False)))
                             for path in paths]
        anchors = MIXED_CUES if mixed else ANCHORS
        aligned = {name: next(f for f in range(FRAMES) if blend.context(f).source_seconds + 1e-9 >= sec)
                   for sec, name in anchors}
        shift_frame = next(f for f in range(FRAMES) if blend.context(f).source_seconds + 1e-9 >= STYLE_SHIFT[0])
        lock_frame = next(f for f in range(FRAMES) if blend.context(f).source_seconds + 1e-9 >= STYLE_LOCK[0])
        marks = dict(aligned)
        if mixed:
            audit = inspect_artwork_cues(paths[0])["layers"][0]
            landed = [r for r in audit["marks"] if r["status"] == "landed" and r["kind"] == "impact"]
            mixed_impacts = [{key: r[key] for key in ("frame", "anchor", "anchor_source", "anchor_source_seconds", "look")}
                             for r in landed]
            require([r["anchor_source"] for r in mixed_impacts] == ["peak", "cue", "peak", "peak"],
                    "Expected three original peaks and one authored Drop in the demo")
            for n, row in enumerate((r for r in mixed_impacts if r["anchor_source"] == "peak"), start=1):
                marks[f"Snare {n}"] = row["frame"]
            if protected:
                protected_audit = inspect_artwork_cues(paths[1])["layers"][0]
                guarded_hits = protected_audit["guarded_peak_impacts"]
                require(len(guarded_hits) == 1 and guarded_hits[0]["protected_cue"] == "Drop"
                        and guarded_hits[0]["would_sample_frame"] == marks["Snare 2"],
                        "The Drop guard did not remove just the intended close peak")
                marks["Skipped snare"] = marks.pop("Snare 2")
                kept = [r["frame"] for r in protected_audit["marks"]
                        if r["status"] == "landed" and r["kind"] == "impact"]
                require(kept == [marks["Snare 1"], marks["Drop"], marks["Snare 3"]],
                        "The cue guard changed another impact")
        if scripted:
            marks.update({STYLE_SHIFT[1]: shift_frame, STYLE_LOCK[1]: lock_frame})
        labels = (("Static cue style", cut, 0), ("Mid-hold style cue", blend, panel_w + 8)) if scripted else (
            ("Direct switch", cut, 0), ("Beat-spaced handoff", blend, panel_w + 8))
        if protected:
            labels = (("All recorded peaks", cut, 0), ("Protect the Drop", blend, panel_w + 8))
        font = ImageFont.load_default(size=15)
        detail = ImageFont.load_default(size=12)

        def read(comp):
            return comp.frame_reports()["art"]["show_effect"]

        def render(frame, target):
            now = blend.context(frame).source_seconds
            page = Image.new("RGB", screen, "#101e33")
            draw = ImageDraw.Draw(page)
            renders = []
            reports = []
            for label, comp, x in labels:
                picture = comp.frame(frame)[0].convert("RGB")
                renders.append(picture)
                page.paste(picture, (x, LABEL))
                result = read(comp)
                timing = result["timing"] or {}
                transition = timing.get("handoff")
                reports.append(result)
                draw.text((x+9, 5), label, font=font, fill="#f0f6ff")
                state = result["look"].replace("-", " ").title()
                if styles and timing and timing["phase"] != "clear":
                    state = "Cool ink" if timing["anchor"] == "Wash" else "Warm ink"
                if transition:
                    destination = (transition["incoming_look"].replace("-", " ").title() if mixed
                                   else "Warm ink" if styles else "Stained Glass")
                    state = f'{transition["mix"]:.0%} toward {destination}'
                shift = result["look_style"]["style_cues"].get("palette")
                if scripted and shift:
                    state = f'Ink shift {shift["progress"]:.0%}'
                draw.text((x+9, 27), f'F{frame:03d}  {timing.get("phase", "idle").upper()}  {state}',
                          font=detail, fill="#a9f4bb" if transition else "#b6cdeb")
            lo, hi = 16, screen[0] - 16
            guide = LABEL + panel_h
            def xpos(value):
                return round(lo + (hi-lo) * value / (FRAMES-1))
            draw.line((lo, guide+15, hi, guide+15), fill="#5e718e", width=1)
            occupied = [-10, -10]
            for label, anchored in sorted(marks.items(), key=lambda pair: pair[1]):
                x = xpos(anchored)
                draw.line((x, guide+10, x, guide+21), fill="#b2d4f3", width=1)
                width = round(detail.getlength(label))
                left = max(2, min(screen[0] - width - 2, x - width // 2))
                row = 0 if left > occupied[0] + 5 else 1
                if left <= occupied[row] + 5:
                    continue
                draw.text((left, guide+27+row*15), label, font=detail, fill="#eaf5ff")
                occupied[row] = left + width
            draw.line((xpos(frame), guide+5, xpos(frame), guide+19), fill="#f6d488", width=2)
            target.write(page.tobytes())
            return now, page, renders, reports

        with Popen(command, stdin=PIPE) as encoder:
            try:
                for f in range(FRAMES):
                    now, page, renders, reports = render(f, encoder.stdin)
                    first, second = reports
                    state = second["timing"] or {}
                    handoff = state.get("handoff")
                    if mixed:
                        # Neither a blend nor look selection should move any
                        # impact. Prove the audible band's target is original time.
                        impact = next((row for row in mixed_impacts if row["frame"] == f), None)
                        if protected and f == marks["Skipped snare"]:
                            require(first["timing"]["source"] == "peak" and first["timing"]["phase"] == "impact"
                                    and state["source"] == "cue" and state["phase"] == "hold" and not handoff
                                    and renders[0].tobytes() != renders[1].tobytes(),
                                    "Protected panel did not keep the Drop look through the close snare")
                            page.save(output / f"{aspect}.png")
                            sampled["centre"] = [f, sha256(renders[1].tobytes()).hexdigest()]
                            best = 0.
                            guard_verified = True
                        elif impact is not None:
                            for picture, result in zip(renders, reports, strict=True):
                                timing = result["timing"]
                                require(timing["phase"] == "impact" and timing["source"] == impact["anchor_source"]
                                        and timing["impact_source_seconds"] == impact["anchor_source_seconds"]
                                        and result["look"] == impact["look"]
                                        and picture.tobytes() != clean.frame(f)[0].convert("RGB").tobytes(),
                                        "A mixed-source impact moved or did not render")
                            require(renders[0].tobytes() == renders[1].tobytes(), "Blend changed an impact frame")
                        if handoff and state["source"] == "cue" and handoff["incoming"]["source"] == "peak":
                            require(state["anchor"] == "Drop" and handoff["incoming_look"] == "tape-splice",
                                    "Unexpected renderer in the Drop-to-snare handoff")
                            if protected or renders[0].tobytes() != renders[1].tobytes():
                                observed.append((f, handoff["mix"], renders[0].tobytes() != renders[1].tobytes()))
                                distance = abs(handoff["mix"] - .5)
                                if best is None or distance < best:
                                    best = distance
                                    page.save(output / f"{aspect}.png")
                                    sampled["centre"] = [f, sha256(renders[1].tobytes()).hexdigest()]
                        if f == aligned["Quiet"]:
                            require(all(r["timing"]["phase"] == "clear" for r in reports)
                                    and all(p.tobytes() == clean.frame(f)[0].convert("RGB").tobytes() for p in renders),
                                    "Quiet cue did not restore the original artwork")
                        continue
                    if handoff and not scripted:
                        same = renders[0].tobytes() == renders[1].tobytes()
                        require(first["timing"]["anchor"] == "Wash" and state["anchor"] == "Wash"
                                and handoff["incoming"]["anchor"] == "Glass"
                                and handoff["incoming_look"] == incoming_look,
                                "Unexpected look in the handoff")
                        if styles:
                            old, new = second["look_style"], handoff["incoming_style"]
                            require(old["mode"] == new["mode"] == "contour-ink" and old["palette"] != new["palette"]
                                    and (old["seed"], new["seed"]) == (STYLES["Wash"]["seed"], STYLES["Glass"]["seed"])
                                    and (old["controls"]["amount"], new["controls"]["amount"])
                                    == (STYLES["Wash"]["amount"], STYLES["Glass"]["amount"]),
                                    "The handoff did not preserve both independent cue styles")
                        observed.append((f, handoff["mix"], not same))
                        distance = abs(handoff["mix"] - .5)
                        if not same and (best is None or distance < best):
                            best = distance
                            page.save(output / f"{aspect}.png")
                            sampled["centre"] = [f, sha256(renders[1].tobytes()).hexdigest()]
                    if scripted and f < shift_frame:
                        require(renders[0].tobytes() == renders[1].tobytes(), "Style cues changed an earlier frame")
                    if scripted and shift_frame <= f < aligned["Release"]:
                        style = second["look_style"]
                        reading = style["style_cues"]["palette"]
                        require(state["anchor"] == "Glass" and state["phase"] == "hold" and style["seed"] == 39,
                                "Style cue restarted or changed the active impact")
                        require(reading["end_cue"] == STYLE_LOCK[1] and reading["end_source_seconds"] == STYLE_LOCK[0],
                                "Style ramp missed its named endpoint")
                        style_samples.append((f, reading["progress"], style["controls"]["amount"]))
                        distance = abs(reading["progress"] - .65)
                        if renders[0].tobytes() != renders[1].tobytes() and (best is None or distance < best):
                            best = distance
                            page.save(output / f"{aspect}.png")
                            sampled["centre"] = [f, sha256(renders[1].tobytes()).hexdigest()]
                    if f not in aligned.values():
                        continue
                    name = next(name for name, expected in aligned.items() if expected == f)
                    require(not handoff, f"{name} must not contain a crossfade on its sampled frame")
                    if name in ("Wash", "Glass"):
                        look = "contour-ink" if styles else ("darkroom-sweep" if name == "Wash" else "stained-glass")
                        require(state.get("phase") == "impact" and second["look"] == look, f"Wrong {name} impact")
                        if styles:
                            value = second["look_style"]
                            require(value["controls"]["density"] == STYLES[name]["density"]
                                    and value["controls"]["phase"] == STYLES[name]["phase"],
                                    f"Wrong {name} style on impact")
                            cue_styles[name] = value
                    elif name == "Release":
                        require(state.get("phase") == "release", "Release cue missing")
                    else:
                        require(state.get("phase") == "clear", "Clean cue missing")
                        require(all(p.tobytes() == clean.frame(f)[0].convert("RGB").tobytes() for p in renders),
                                "The clean cue did not restore the underlying plate")
                    hits[name] = f
                    if not scripted or name != "Release":
                        require(renders[0].tobytes() == renders[1].tobytes(),
                                "Adding the crossfade changed an exact cue frame")
                    require(now >= dict((name, sec) for sec, name in ANCHORS)[name] - 1e-9, "Cue ran early")
            except BaseException:
                encoder.kill()
                raise
            finally:
                encoder.stdin.close()
            require(encoder.wait() == 0, "Gallery encode failed")
        if mixed:
            hits = marks
        if protected:
            require(guard_verified and observed and all(marks["Skipped snare"] < row[0] < marks["Snare 3"]
                                                       for row in observed),
                    "Next eligible peak should still get a normal handoff")
        require((mixed or hits == aligned) and best is not None, "Cue coverage incomplete")
        if scripted:
            require(len(style_samples) >= 5 and style_samples[0][1] == 0 and style_samples[-1][1] == 1
                    and style_samples[-1][2] == SHIFT_RULE["amount"], "The style cue failed to reach its endpoint")
            require(all(a[1] <= b[1] for a, b in zip(style_samples, style_samples[1:])),
                    "Style cue transition unexpectedly went backwards")
            require(next(frame for frame, progress, _ in style_samples if progress == 1.) == lock_frame,
                    "Style did not land on the first frame at Ink Lock")
        else:
            require(len(observed) >= 5 and all(a[1] < b[1] for a, b in zip(observed, observed[1:])),
                    "Blend weight did not increase")
        frame, expected = sampled["centre"]
        actual = sha256(blend.frame(frame)[0].convert("RGB").tobytes()).hexdigest()
        require(actual == expected, "Backward seek changed the overlap frame")

    clip = output / f"{aspect}.mp4"
    if scripted:
        audit = inspect_artwork_cues(paths[1], video=clip, video_sha256=pin(clip)["sha256"], ffprobe=ffprobe,
                                     cue_stills=output / f"{aspect}-stills", ffmpeg=ffmpeg,
                                     cue_names=[STYLE_SHIFT[1], STYLE_LOCK[1], "Release", "Clean"])
        expected = {style_samples[0][0], lock_frame, hits["Release"], hits["Clean"]}
        require({row["frame"] for row in audit["cue_stills"]["frames"]} == expected,
                "Cue stills did not match the rendered frame labels")
        require(audit["exported_video"]["exact_frame_grid"], "Rendered clip disagrees with the planned frame grid")
        landed = [r for r in audit["layers"][0]["marks"] if r["status"] == "landed"]
        require(any(r["kind"] == "style_end" and r["cue"] == STYLE_LOCK[1] and r["frame"] == lock_frame
                    and r["exported_video"]["status"] == "exact" for r in landed), "Cue inspection disagrees with the rendered finish frame")
        require(all(any(r["cue"] == name and r["frame"] == frame for r in landed)
                    for name, frame in hits.items()), "Cue inspection disagrees with the rendered landmarks")
        write(output / f"{aspect}-cues.json", audit)

    return dict(frames=FRAMES, fps=FPS, at_cues=hits, handoff=observed, midpoint_frame=sampled["centre"][0],
                **({"impacts": mixed_impacts, "backward_seek_verified": True} if mixed else {}),
                **({"guarded_peaks": guarded_hits, "held_across_guarded_peak": guard_verified} if protected else {}),
                cue_styles=cue_styles, style_samples=style_samples, style_lock_frame=lock_frame if scripted else None,
                decoded_pcm_sha256=check_video(ffmpeg, ffprobe, clip, screen, rate, duration=END - START))


def run(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    ffmpeg, ffprobe = binaries()
    audio, recording, _, _, clock, source = source_inputs(root, local_master, expanded_percussion=True)
    cues = root / "handoff-cues.lrc"
    cues.write_text("".join(f"[00:{sec:06.3f}]{label}\n" for sec, label in sorted((*ANCHORS, STYLE_SHIFT, STYLE_LOCK, *MIXED_CUES))),
                    encoding="utf-8")
    clips, variant_clips, choreography_clips, mixed_clips, guarded_clips = {}, {}, {}, {}, {}
    variant_dir = output / "styles"
    variant_dir.mkdir()
    choreography_dir = output / "choreography"
    choreography_dir.mkdir()
    mixed_dir = output / "cue-to-snare"
    mixed_dir.mkdir()
    guarded_dir = output / "protected-drop"
    guarded_dir.mkdir()
    for aspect, size in CASES.items():
        base = template(size, source, audio, clock, cues)
        base["audio"].update(start_sample=round(START*source["sample_rate"]),
                             end_sample=round(END*source["sample_rate"]))
        base["background"] = demo_plate(root, aspect, size)
        clips[aspect] = run_variant(root, output, base, size, recording, audio, source, ffmpeg, ffprobe, aspect)
        variant_clips[aspect] = run_variant(root, variant_dir, base, size, recording, audio, source, ffmpeg,
                                            ffprobe, aspect, styles=True)
        choreography_clips[aspect] = run_variant(root, choreography_dir, base, size, recording, audio, source,
                                                 ffmpeg, ffprobe, aspect, styles=True, scripted=True)
        mixed_clips[aspect] = run_variant(root, mixed_dir, base, size, recording, audio, source,
                                          ffmpeg, ffprobe, aspect, mixed=True)
        guarded_clips[aspect] = run_variant(root, guarded_dir, base, size, recording, audio, source,
                                            ffmpeg, ffprobe, aspect, protected=True)
    groups = (clips, variant_clips, choreography_clips, mixed_clips, guarded_clips)
    for group in groups:
        a, b = group.values()
        require(a["at_cues"] == b["at_cues"] and a["handoff"] == b["handoff"]
                and a["cue_styles"] == b["cue_styles"] and a["style_samples"] == b["style_samples"]
                and a.get("impacts") == b.get("impacts") and a.get("guarded_peaks") == b.get("guarded_peaks"),
                "Aspect changed cue timing or settings")
    require(len({c["decoded_pcm_sha256"] for group in groups for c in group.values()}) == 1,
            "Soundtrack mismatch")
    write(output/"evidence.json", dict(status="passed", clips=clips, cue_style_clips=variant_clips,
                                        choreography_clips=choreography_clips, mixed_source_clips=mixed_clips,
                                        guarded_source_clips=guarded_clips,
                                        source=source, cue_sha256=pin(cues)["sha256"]))

    def players(group, path=""):
        sections = []
        for key, clip in group.items():
            player = f"clip-{path.strip('/') or 'handoffs'}-{key}"
            video = f"{path}{key}.mp4"
            marks = dict(clip["at_cues"])
            if clip["style_lock_frame"] is not None:
                marks.update({STYLE_SHIFT[1]: clip["style_samples"][0][0], STYLE_LOCK[1]: clip["style_lock_frame"]})
            jumps = " · ".join(
                f'<a data-player="{player}" data-time="{frame / FPS:.6f}" href="{video}#t={frame / FPS:.6f}">'
                f'{escape(label)} (F{frame:03d})</a>'
                for label, frame in sorted(marks.items(), key=lambda pair: pair[1])
            )
            audit = (f' · <a href="{path}{key}-cues.json">Cue and exported-frame report</a>'
                     if clip["style_lock_frame"] is not None else "")
            stills = ""
            if clip["style_lock_frame"] is not None:
                still_path = f"{path}{key}-stills/"
                stills = ' · '.join(
                    f'<a href="{still_path}frame-{marks[label]:06d}.png">{escape(label)} PNG</a>'
                    for label in (STYLE_SHIFT[1], STYLE_LOCK[1], "Release", "Clean")
                )
                stills = f'<p>Decoded stills: {stills} · <a href="{still_path}stills.json">Stills index</a></p>'
            sections.append(f'<h3>{key.title()}</h3><video id="{player}" controls playsinline preload="none" '
                            f'poster="{path}{key}.png" src="{video}"></video>'
                            f'<p class="cue-jumps">Jump to: {jumps}{audit}</p>{stills}')
        return "".join(sections)

    (output/"index.html").write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Artwork handoffs | FrameRudiments</title>
<style>body{{background:#101e33;color:#eef6ff;max-width:76rem;margin:auto;padding:1rem;font:1rem system-ui}}
video{{display:block;max-width:100%}}a{{color:#8ee4ff}}</style>
<h1>Artwork handoffs</h1><p>Two treatments of {escape(source["title"])}. On the left, the second look
appears on the hit. On the right, the darkroom negative blends into stained glass during the lead-in.
Both use the same original audio, hit, release and clean frames.</p>
<h2>Two effects, one handoff</h2>{players(clips)}
<h2>One effect, two cue styles</h2><p>Contour Ink keeps the same renderer but changes from
a cool, sparse print to a warm, denser print, with a different palette, strength and seed.</p>
{players(variant_clips, "styles/")}
<h2>Land a new style inside a held effect</h2><p>Everything matches until Ink Shift. The right panel
changes colour, intensity and detail on the tempo map, reaching the new settings exactly at Ink Lock.
The held Contour Ink impact and release stay in place.</p>
{players(choreography_clips, "choreography/")}
<h2 id="cue-to-snare">Cue to snare: Radial Punch into Tape Splice</h2>
<p>A named Drop drives the zoom, while unquantised peaks from a filtered snare band drive the
tape cuts. The right panel blends the zoom into the next tape hit. Both land on the same source
frames and return to the original art on Quiet. The snare-band analysis uses the master, not an isolated stem.</p>
{players(mixed_clips, "cue-to-snare/")}
<h2 id="protected-drop">Give the Drop room</h2>
<p>Both panels use the same beat-spaced handoff. The right panel ignores the snare-band peak inside
the first 0.8 beats after Drop, so the zoom has time to read. It still hands off to Tape Splice at
the next eligible original hit. The soundtrack, the Drop and the Quiet cue are untouched.</p>
{players(guarded_clips, "protected-drop/")}<p><a href="evidence.json">Frame verification</a> · <a href="../">Back to On the Hit</a></p>
<script>
document.addEventListener("click", event => {{
  const link = event.target.closest("a[data-player]");
  if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const player = document.getElementById(link.dataset.player);
  if (!player || player.error) return;
  event.preventDefault();
  const seek = () => {{ player.pause(); player.currentTime = Number(link.dataset.time); }};
  if (player.readyState >= 1) seek();
  else {{ player.addEventListener("loadedmetadata", seek, {{once: true}}); player.load(); }}
}});
</script></html>
""", encoding="utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    run(args.output.resolve(), args.local_master)
