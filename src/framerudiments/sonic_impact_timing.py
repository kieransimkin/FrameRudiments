"""Offline anticipation of visual impacts, without moving the source clock."""

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from pathlib import Path

from .io import fields, number
from .particle_timing import EPSILON, BeatCells, seconds_for_beat
from .timeline import parse_cue, parse_lrc


@dataclass(frozen=True, slots=True)
class Impact:
    seconds: float
    anchor_seconds: float
    anchor: str
    strength: float
    target_beat: float | None
    rejoin: float


class ImpactTiming:
    """Precompute source targets. Draw any frame without playing earlier frames."""

    def __init__(self, project, config, events, names, lanes):
        fields(config, {
            "source", "alignment", "lead_seconds", "tail_seconds", "nudge_seconds",
            "cue_names", "grid", "snap_to_grid", "rejoin_grid",
        }, "impact_timing")
        self.source = config.get("source", "peak")
        if self.source not in ("peak", "beat", "cue"):
            raise ValueError("impact_timing.source must be peak, beat or cue")
        self.alignment = config.get("alignment", "impact")
        if self.alignment not in ("impact", "trigger"):
            raise ValueError("impact_timing.alignment must be impact or trigger")
        self.lead = number(config.get("lead_seconds", 0.3), "Impact lead seconds", minimum=0)
        self.tail = number(config.get("tail_seconds", 0.35), "Impact tail seconds", minimum=0)
        if "rejoin_grid" in config and "tail_seconds" in config:
            raise ValueError("Choose rejoin_grid or tail_seconds, not both")
        rejoin_cells = BeatCells(config["rejoin_grid"]) if "rejoin_grid" in config else None
        nudge = number(config.get("nudge_seconds", 0), "Impact nudge seconds")
        snap = config.get("snap_to_grid", False)
        if type(snap) is not bool or (self.source == "beat" and "snap_to_grid" in config):
            raise ValueError("impact_timing.snap_to_grid is a boolean for peak or cue sources")
        if "grid" in config and self.source != "beat" and not snap:
            raise ValueError("impact_timing.grid requires beat source or snap_to_grid")
        grid = BeatCells(config.get("grid", {}), snap=snap) if self.source == "beat" or snap else None
        if "cue_names" in config and self.source != "cue":
            raise ValueError("impact_timing.cue_names requires cue source")
        self.project = project
        self.start = project.start_sample / project.sample_rate
        self.end = project.end_sample / project.sample_rate
        beat_at = project.clock.beat_at
        b0, b1 = beat_at(self.start), beat_at(self.end)
        cue_ref = None
        self.locked_rejoin = rejoin_cells is not None

        def seconds(beat):
            return seconds_for_beat(project.clock, beat, self.start, self.end)

        if self.source == "cue":
            labels = config.get("cue_names")
            if (not isinstance(labels, list) or not labels
                    or any(not isinstance(label, str) or not label or label != label.strip() for label in labels)
                    or len(set(labels)) != len(labels)):
                raise ValueError("impact_timing.cue_names needs unique exact cue names")
            if "cues" not in project.data:
                raise ValueError("Impact cues require a pinned project cue file")
            cue_ref = project.ref(project.data["cues"])
            path = cue_ref["path"]
            cues = parse_cue(path) if Path(path).suffix.lower() == ".cue" else parse_lrc(path, lyrics=False)
            wanted = set(labels)
            anchors = ((c.source_seconds, c.text, 1., None) for c in cues if c.text in wanted)
        elif self.source == "beat":
            anchors = ((seconds(beat), "Beat grid", strength, beat) for beat, strength in grid.grid(b0, b1))
        else:
            if not lanes:
                raise ValueError("Peak impact timing needs a configured peak lane")
            anchors = ((when, names[lane], strength, None) for when, lane, strength in events if lane in lanes)

        # Include an exact endpoint only as a possible rejoin boundary; it
        # never becomes an impact or a frame drawn in the next repeat.
        rejoins = tuple(beat for beat, _ in rejoin_cells.grid(b0, b1 + 2 * EPSILON)) if rejoin_cells else ()
        rejoin_times = {}

        targets = {}
        for raw, anchor, strength, beat in anchors:
            if not self.start <= raw < self.end or not strength:
                continue
            when = raw
            if snap:
                native_beat = beat_at(raw)
                snapped = grid.snap(native_beat)
                if not b0 <= snapped < b1:
                    continue
                if snapped != native_beat:
                    beat, when = snapped, seconds(snapped)
                # An exact grid hit or a miss keeps the original seconds,
                # rather than round-tripping through a beat-map inversion.
            impact = when + nudge + (self.lead if self.alignment == "trigger" else 0)
            if not self.start <= impact < self.end:
                continue
            if self.locked_rejoin:
                index = bisect_right(rejoins, beat_at(impact) + EPSILON)
                if index == len(rejoins):
                    rejoin = self.end
                else:
                    rejoin_beat = rejoins[index]
                    if rejoin_beat not in rejoin_times:
                        rejoin_times[rejoin_beat] = seconds(rejoin_beat)
                    rejoin = rejoin_times[rejoin_beat]
            else:
                rejoin = impact + self.tail
            candidate = Impact(impact, raw, anchor, strength, beat, rejoin)
            incumbent = targets.get(impact)
            if incumbent is None or (-strength, raw, anchor) < (
                -incumbent.strength, incumbent.anchor_seconds, incumbent.anchor,
            ):
                targets[impact] = candidate
        self.times = tuple(sorted(targets))
        self.impacts = tuple(targets[when] for when in self.times)
        self.evidence = dict(
            source=self.source, alignment=self.alignment, lead_seconds=self.lead,
            tail_seconds=None if self.locked_rejoin else self.tail, rejoin_grid=config.get("rejoin_grid"),
            nudge_seconds=nudge, snap_to_grid=snap, cue_file=cue_ref,
            grid=config.get("grid", {}) if grid is not None else None, cue_names=config.get("cue_names"),
            target_count=len(self.times),
            frame_policy="first sampled frame at or after impact; latest impact wins same sampled frame",
            overlap_policy=("sampled impacts win; locked shatter tails and rejoin frames outrank anticipation; "
                            "otherwise closest active impact wins"),
            time_policy="source clock; original peaks and cue timestamps retained; no repeat carry",
        )

    def at(self, ctx):
        p = self.project
        # Use the compositor's output-frame lattice, including subframe runs and
        # fractional-duration excerpt repeats (which need not start on a frame).
        output = min(Fraction(ctx.frame, p.fps), p.duration - Fraction(1, p.sample_rate))
        cycle = output // p.slice_duration
        cycle_time = cycle * p.slice_duration
        now = ctx.source_seconds

        def frame(seconds):
            return ceil((float(cycle_time) + (seconds - self.start)) * p.fps - EPSILON)

        i = bisect_right(self.times, now + EPSILON)
        before = self.impacts[i-1] if i else None
        after = self.impacts[i] if i < len(self.impacts) else None
        if before is not None and frame(before.seconds) == ctx.frame:
            active, phase, progress = before, "impact", 1.
        elif before is not None and self.locked_rejoin and frame(before.rejoin) == ctx.frame:
            active, phase, progress = before, "rejoin", 1.
        else:
            options = []
            if before is not None and now + EPSILON < before.rejoin:
                age = max(0., now - before.seconds)
                distance = -1 if self.locked_rejoin else age
                options.append((distance, 0, before, "tail", age / (before.rejoin - before.seconds)))
            if after is not None and self.lead and after.seconds - now <= self.lead + EPSILON:
                wait = after.seconds - now
                options.append((wait, 1, after, "lead", max(0., 1 - wait / self.lead)))
            if not options:
                return None
            _, _, active, phase, progress = min(options)
        return dict(
            phase=phase, progress=progress, strength=active.strength, source=self.source,
            anchor=active.anchor, source_anchor_seconds=active.anchor_seconds,
            trigger_source_seconds=active.seconds-self.lead, impact_source_seconds=active.seconds,
            impact_frame=frame(active.seconds), target_beat=active.target_beat,
            rejoin_source_seconds=active.rejoin,
            rejoin_frame=frame(active.rejoin) if active.rejoin < self.end else None,
            locked_rejoin=self.locked_rejoin,
        )
