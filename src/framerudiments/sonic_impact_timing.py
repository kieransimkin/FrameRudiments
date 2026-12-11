"""Offline anticipation of visual impacts, without moving the source clock."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction
from itertools import chain
from math import ceil, isfinite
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
    trigger: float
    impact_beat: float | None
    release: float
    release_name: str | None
    release_beat: float | None
    tail_span_beats: float | None
    clear_name: str | None
    source: str


@dataclass(frozen=True, slots=True)
class _PulseRateChange:
    rate: float
    transition_beats: float = 0.
    end_cue: str | None = None
    easing: str = "linear"

    @classmethod
    def parse(cls, name, raw):
        field = f"Impact pulse rate for {name!r}"
        if not isinstance(raw, dict):
            return cls(number(raw, field, minimum=0))
        fields(raw, {"rate", "transition_beats", "end_cue", "easing"}, field)
        rate = number(raw.get("rate"), field, minimum=0)
        if "end_cue" in raw and "transition_beats" in raw:
            raise ValueError(f"{field} must choose transition_beats or end_cue")
        end = raw.get("end_cue")
        if "end_cue" in raw and (not isinstance(end, str) or not end or end != end.strip()):
            raise ValueError(f"{field} end_cue needs an exact cue name")
        easing = raw.get("easing", "linear")
        if easing not in ("linear", "smoothstep"):
            raise ValueError(f"{field} easing must be linear or smoothstep")
        return cls(rate, number(raw.get("transition_beats", 0), field + " transition beats", minimum=0),
                   end, easing)


@dataclass(frozen=True, slots=True)
class _PulseRatePoint:
    seconds: float
    beat: float
    travel: float
    start_rate: float
    target_rate: float
    span: float
    easing: str
    cue: str
    end_cue: str | None = None
    end_seconds: float | None = None

    def sample(self, beat):
        """Return integrated travel, instantaneous rate and ramp fraction."""
        elapsed = max(0., beat-self.beat)
        if not self.span:
            return _pulse_travel(self.travel, elapsed, self.target_rate), self.target_rate, 1.
        inside = min(elapsed, self.span)
        u = inside / self.span
        if self.easing == "smoothstep":
            mix = u*u*(3-2*u)
            average_mix = u*u*(1-.5*u)
        else:
            mix = u
            average_mix = .5*u
        average_rate = self.start_rate*(1-average_mix) + self.target_rate*average_mix
        travel = _pulse_travel(self.travel, inside, average_rate)
        travel = _pulse_travel(travel, elapsed-inside, self.target_rate)
        rate = self.start_rate*(1-mix) + self.target_rate*mix
        return travel, rate, u


def _pulse_travel(travel, beats, rate):
    value = travel + beats * rate
    if not isfinite(value):
        raise ValueError("Impact pulse rate and beat span produce non-finite travel")
    return value


def cue_names(config, field):
    labels = config.get(field)
    if (not isinstance(labels, list) or not labels
            or any(not isinstance(label, str) or not label or label != label.strip() for label in labels)
            or len(set(labels)) != len(labels)):
        raise ValueError(f"impact_timing.{field} needs unique exact cue names")
    return set(labels)


@dataclass(frozen=True, slots=True)
class _ProgressCurve:
    """An optional renderer-only time warp, with exact fixed endpoints."""

    stops: tuple[float, ...]
    values: tuple[float, ...]

    @classmethod
    def parse(cls, raw, name):
        if not isinstance(raw, list) or len(raw) < 2 or any(
            not isinstance(point, list) or len(point) != 2 for point in raw
        ):
            raise ValueError(f"impact_timing.{name} needs a list of [time, progress] pairs")
        field = f"impact_timing.{name}"
        stops, values = zip(*(tuple(number(v, field, minimum=0, maximum=1) for v in point) for point in raw))
        if (stops[0], values[0], stops[-1], values[-1]) != (0., 0., 1., 1.):
            raise ValueError(f"{field} must start at [0, 0] and end at [1, 1]")
        if any(b <= a for a, b in zip(stops, stops[1:])):
            raise ValueError(f"{field} time fractions must be strictly increasing")
        return cls(stops, values)

    def sample(self, progress):
        if progress == 0. or progress == 1.:
            return progress
        i = bisect_right(self.stops, progress)
        left, right = self.stops[i-1], self.stops[i]
        a, b = self.values[i-1], self.values[i]
        return a + (b-a) * (progress-left) / (right-left)


def _pulse_progress(offset, period, swing):
    if not swing:
        return (offset % period) / period
    # Odd resets are delayed, just like BeatCells, but a pair always takes
    # exactly two periods. Negative offsets use the same train during lead-in.
    span = 2*period
    pos = (offset % span) / period if isfinite(span) else (offset / period) % 2
    hinge = 1+swing
    if pos < hinge:
        return pos / hinge
    return min(1., (pos-hinge) / (1-swing))


@dataclass(frozen=True, slots=True)
class _PulsePose:
    cue: str
    end_cue: str
    seconds: float
    end_seconds: float
    beat: float
    end_beat: float
    start_offset: float
    settled_offset: float
    delta: float
    target: float
    easing: str
    direction: str
    turns: int

    def sample(self, beat):
        u = min(1., max(0., (beat-self.beat) / (self.end_beat-self.beat)))
        if u == 1.:
            # Whole turns are immaterial once the exact landmark has landed.
            # Canonicalize the settled offset so different routes agree after lock.
            return self.settled_offset, u
        mix = u*u*(3-2*u) if self.easing == "smoothstep" else u
        return self.start_offset + self.delta*mix, u


def _pose_delta(delta, direction, turns):
    if direction == "forward":
        return delta % 1 + turns
    if direction == "backward":
        return -((-delta) % 1 + turns)
    step = (delta + .5) % 1 - .5
    return step + (turns if step >= 0 else -turns)


def _pose_rule(name, raw):
    field = f"Impact pulse pose for {name!r}"
    fields(raw, {"phase", "end_cue", "easing", "direction", "turns"}, field)
    target = number(raw.get("phase"), field + " phase", minimum=0, maximum=1) % 1
    end = raw.get("end_cue")
    if not isinstance(end, str) or not end or end != end.strip():
        raise ValueError(f"{field} end_cue needs an exact cue name")
    ease = raw.get("easing", "smoothstep")
    if ease not in ("linear", "smoothstep"):
        raise ValueError(f"{field} easing must be linear or smoothstep")
    direction = raw.get("direction", "shortest")
    if direction not in ("shortest", "forward", "backward"):
        raise ValueError(f"{field} direction must be shortest, forward or backward")
    turns = raw.get("turns", 0)
    if type(turns) is not int or turns < 0:
        raise ValueError(f"{field} turns must be a nonnegative integer")
    try:
        unit_is_representable = float(turns+1) - float(turns) == 1
    except OverflowError:
        unit_is_representable = False
    if not unit_is_representable:
        raise ValueError(f"{field} turns cannot be represented on the phase clock")
    return target, end, ease, direction, turns


def _guarded_peak_targets(targets, guards, beat_at):
    """Discard peak impacts covered by a named cue's resolved beat window."""
    windows = []
    for hit in targets.values():
        before, after = guards.get(hit.anchor, (0., 0.))
        if hit.source == "cue" and (before or after):
            beat = beat_at(hit.seconds)
            windows.append((beat - before, beat + after, hit.seconds, hit.anchor))
    windows.sort()

    # Build a prefix of windows that extend coverage farther. A shorter
    # overlapping window must not hide the farther end of an earlier one.
    starts, covering = [], []
    for window in windows:
        if not covering or window[1] > covering[-1][1]:
            starts.append(window[0])
            covering.append(window)
    dropped = []
    for at in sorted(targets) if starts else ():
        hit = targets[at]
        if hit.source != "peak":
            continue
        beat = beat_at(at)
        index = bisect_right(starts, beat + EPSILON) - 1
        if index < 0 or beat > covering[index][1] + EPSILON:
            continue
        left, right, cue_at, cue = covering[index]
        dropped.append(dict(anchor=hit.anchor, anchor_source_seconds=hit.anchor_seconds,
                            impact_source_seconds=at, protected_cue=cue, cue_impact_source_seconds=cue_at,
                            window_source_beats=[left, right]))
        del targets[at]
    return dropped


class ImpactTiming:
    """Precompute source targets. Draw any frame without playing earlier frames."""

    def __init__(self, project, config, events, names, lanes):
        fields(config, {
            "source", "alignment", "lead_seconds", "tail_seconds", "nudge_seconds",
            "cue_names", "grid", "snap_to_grid", "rejoin_grid", "lead_beats", "tail_beats",
            "release_cue_names", "clear_cue_names", "recovery_clock", "handoff_seconds", "handoff_beats",
            "pulse_period_beats", "pulse_swing", "pulse_curve", "lead_curve", "recovery_curve",
            "pulse_rate", "pulse_rate_cues", "pulse_pose_cues", "cue_peak_guards",
        }, "impact_timing")
        self.pulse_period_beats = number(config.get("pulse_period_beats", 1), "Impact pulse period beats", minimum=0)
        self.pulse_swing = number(config.get("pulse_swing", 0), "Impact pulse swing", minimum=0, maximum=.49)
        self.pulse_rate = number(config.get("pulse_rate", 1), "Impact pulse rate", minimum=0)
        pulse_rates = config.get("pulse_rate_cues", {})
        if not isinstance(pulse_rates, dict) or any(
            not isinstance(name, str) or not name or name != name.strip() for name in pulse_rates
        ):
            raise ValueError("impact_timing.pulse_rate_cues must map exact cue names to rates")
        pulse_rates = {name: _PulseRateChange.parse(name, rate) for name, rate in pulse_rates.items()}
        if pulse_rates and not self.pulse_period_beats:
            raise ValueError("Use a nonzero pulse_period_beats with pulse_rate_cues; use rate 0 to pause")
        poses = config.get("pulse_pose_cues", {})
        if not isinstance(poses, dict) or any(
            not isinstance(name, str) or not name or name != name.strip() for name in poses
        ):
            raise ValueError("impact_timing.pulse_pose_cues must map exact cue names to poses")
        poses = {name: _pose_rule(name, rule) for name, rule in poses.items()}
        self.lead_curve, self.recovery_curve, self.pulse_curve = (
            _ProgressCurve.parse(config[key], key) if key in config else None
            for key in ("lead_curve", "recovery_curve", "pulse_curve")
        )
        self.source = config.get("source", "peak")
        if self.source not in ("peak", "beat", "cue", "cue+peak"):
            raise ValueError("impact_timing.source must be peak, beat or cue, or cue+peak")
        mixed = self.source == "cue+peak"
        uses_cues = self.source == "cue" or mixed
        uses_peaks = self.source == "peak" or mixed
        self.alignment = config.get("alignment", "impact")
        if self.alignment not in ("impact", "trigger"):
            raise ValueError("impact_timing.alignment must be impact or trigger")
        self.lead = number(config.get("lead_seconds", 0.3), "Impact lead seconds", minimum=0)
        self.tail = number(config.get("tail_seconds", 0.35), "Impact tail seconds", minimum=0)
        self.lead_beats = (number(config["lead_beats"], "Impact lead beats", minimum=0)
                           if "lead_beats" in config else None)
        self.tail_beats = (number(config["tail_beats"], "Impact tail beats", minimum=0)
                           if "tail_beats" in config else None)
        if self.lead_beats is not None and "lead_seconds" in config:
            raise ValueError("Choose lead_beats or lead_seconds, not both")
        if self.tail_beats is not None and "tail_seconds" in config:
            raise ValueError("Choose tail_beats or tail_seconds, not both")
        if "rejoin_grid" in config and ("tail_seconds" in config or self.tail_beats is not None):
            raise ValueError("Choose rejoin_grid, tail_beats or tail_seconds")
        if "handoff_seconds" in config and "handoff_beats" in config:
            raise ValueError("Choose handoff_beats or handoff_seconds, not both")
        self.handoff_seconds = number(config.get("handoff_seconds", 0), "Impact handoff seconds", minimum=0)
        self.handoff_beats = number(config.get("handoff_beats", 0), "Impact handoff beats", minimum=0)
        self.clear_at_cue = "clear_cue_names" in config
        release_at_cue = "release_cue_names" in config
        paired = self.clear_at_cue and release_at_cue
        self.hold = self.clear_at_cue or release_at_cue
        if self.clear_at_cue and "rejoin_grid" in config:
            raise ValueError("Choose clear_cue_names or rejoin_grid")
        if release_at_cue and "rejoin_grid" in config:
            raise ValueError("Choose release_cue_names or rejoin_grid, not both")
        if paired and ("tail_seconds" in config or "tail_beats" in config):
            raise ValueError("Paired release and clear cues define the tail; do not specify tail_seconds or tail_beats")
        recovery_clock = config.get("recovery_clock", "beats")
        if "recovery_clock" in config and not paired:
            raise ValueError("recovery_clock requires both release_cue_names and clear_cue_names")
        if recovery_clock not in ("beats", "seconds"):
            raise ValueError("recovery_clock must be beats or seconds")
        release_labels = cue_names(config, "release_cue_names") if release_at_cue else set()
        clear_labels = cue_names(config, "clear_cue_names") if self.clear_at_cue else set()
        if clear_labels & release_labels:
            raise ValueError("Release and clear names must be distinct")
        rejoin_cells = BeatCells(config["rejoin_grid"]) if "rejoin_grid" in config else None
        nudge = number(config.get("nudge_seconds", 0), "Impact nudge seconds")
        snap = config.get("snap_to_grid", False)
        if type(snap) is not bool or (self.source == "beat" and "snap_to_grid" in config):
            raise ValueError("impact_timing.snap_to_grid is a boolean for peak or cue sources")
        if "grid" in config and self.source != "beat" and not snap:
            raise ValueError("impact_timing.grid requires beat source or snap_to_grid")
        grid = BeatCells(config.get("grid", {}), snap=snap) if self.source == "beat" or snap else None
        if "cue_names" in config and not uses_cues:
            raise ValueError("impact_timing.cue_names requires cue or cue+peak source")
        self.project = project
        self.start = project.start_sample / project.sample_rate
        self.end = project.end_sample / project.sample_rate
        beat_at = project.clock.beat_at
        b0, b1 = beat_at(self.start), beat_at(self.end)
        cue_ref = None
        self.locked_rejoin = rejoin_cells is not None

        def seconds(beat):
            return seconds_for_beat(project.clock, beat, self.start, self.end)

        wanted = cue_names(config, "cue_names") if uses_cues else set()
        guard_config = config.get("cue_peak_guards", {})
        if "cue_peak_guards" in config and not mixed:
            raise ValueError("impact_timing.cue_peak_guards requires cue+peak source")
        fields(guard_config, wanted, "impact_timing.cue_peak_guards")
        guards = {}
        for name, rule in guard_config.items():
            field = f"impact_timing.cue_peak_guards[{name!r}]"
            fields(rule, {"before_beats", "after_beats"}, field)
            guards[name] = tuple(number(rule.get(key, 0), f"{field}.{key}", minimum=0)
                                 for key in ("before_beats", "after_beats"))
        cues = ()
        if uses_cues or self.hold or pulse_rates or poses:
            if "cues" not in project.data:
                raise ValueError("Impact cues require a pinned project cue file")
            cue_ref = project.ref(project.data["cues"])
            path = cue_ref["path"]
            cues = parse_cue(path) if Path(path).suffix.lower() == ".cue" else parse_lrc(path, lyrics=False)
        peak_names = frozenset(names[i] for i in lanes) if uses_peaks else frozenset()
        authored = {c.text for c in cues}
        if uses_peaks and not lanes:
            raise ValueError("Peak impact timing needs a configured peak lane")
        if mixed and wanted & peak_names:
            raise ValueError("Mixed impact cue and peak lane names must be distinct")
        if mixed and wanted - authored:
            raise ValueError("Mixed impact cue names must exist in the pinned cue file")
        cue_anchors = ((c.source_seconds, c.text, 1., None, "cue") for c in cues if c.text in wanted)
        peak_anchors = ((when, names[lane], strength, None, "peak")
                        for when, lane, strength in events if lane in lanes) if uses_peaks else ()
        if self.source == "beat":
            anchors = ((seconds(beat), "Beat grid", strength, beat, "beat") for beat, strength in grid.grid(b0, b1))
        else:
            anchors = chain(cue_anchors, peak_anchors)

        def cue_track(labels, field):
            if labels - authored:
                raise ValueError(f"Impact {field} must exist in the pinned cue file")
            # At coincident eligible cues, keep authored order.
            rows = sorted((c for c in cues if c.text in labels and self.start <= c.source_seconds < self.end),
                          key=lambda c: (c.source_seconds, c.order))
            return rows, tuple(c.source_seconds for c in rows)

        def next_cue(track, after):
            rows, times = track
            index = bisect_right(times, after + EPSILON)
            return rows[index] if index < len(rows) else None

        clear_track = cue_track(clear_labels, "clear_cue_names")
        release_track = cue_track(release_labels, "release_cue_names")

        # Include an exact endpoint only as a possible rejoin boundary; it
        # never becomes an impact or a frame drawn in the next repeat.
        rejoins = tuple(beat for beat, _ in rejoin_cells.grid(b0, b1 + 2 * EPSILON)) if rejoin_cells else ()
        rejoin_times = {}

        targets = {}
        for raw, anchor, strength, beat, source in anchors:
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
            nudged = when + nudge
            beat_length = self.lead_beats is not None or self.tail_beats is not None
            beat_index = beat_at(nudged) if beat_length and self.start <= nudged < self.end else None
            if self.lead_beats and self.alignment == "trigger":
                if beat_index is None:
                    # A nudged start before the excerpt can still land inside it.
                    if not nudged < self.start:
                        continue
                    beat_index = beat_at(nudged)
                trigger = nudged
                impact_beat = beat_index + self.lead_beats
                if not b0 <= impact_beat < b1:
                    continue
                impact = project.clock.seconds_at_beat(impact_beat)
            else:
                impact = nudged + (self.lead if self.alignment == "trigger" and self.lead_beats is None else 0)
                if not self.start <= impact < self.end:
                    continue
                impact_beat = beat_at(impact) if beat_length else None
                trigger = (project.clock.seconds_at_beat(impact_beat - self.lead_beats) if self.lead_beats
                           else impact if self.lead_beats == 0 else impact - self.lead)
            release, release_name, clear_name, rejoin = impact, None, None, None
            tail_span_beats = self.tail_beats
            if self.clear_at_cue:
                clear = next_cue(clear_track, impact)
                if clear is None:
                    release = self.end
                else:
                    rejoin, clear_name = clear.source_seconds, clear.text
                    if paired:
                        cue = next_cue(release_track, impact)
                        if cue is not None and cue.source_seconds < rejoin - EPSILON:
                            release, release_name = cue.source_seconds, cue.text
                            if recovery_clock == "beats":
                                tail_span_beats = beat_at(rejoin) - beat_at(release)
                        else:
                            release = rejoin  # No borrowing a release from another phrase.
                    elif self.tail_beats:
                        end_beat = beat_at(rejoin)
                        impact_source_beat = beat_at(impact)
                        start_beat = max(impact_source_beat, end_beat - self.tail_beats)
                        release = (impact if start_beat == impact_source_beat else
                                   project.clock.seconds_at_beat(start_beat))
                        tail_span_beats = end_beat - start_beat
                    else:
                        release = rejoin if self.tail_beats == 0 else max(impact, rejoin - self.tail)
            elif release_at_cue:
                cue = next_cue(release_track, impact)
                if cue is None:
                    release = self.end
                else:
                    release, release_name = cue.source_seconds, cue.text
            release_beat = ((beat_at(release) if self.hold else impact_beat)
                            if self.tail_beats or tail_span_beats else None)
            if rejoin is None:
                if self.locked_rejoin:
                    index = bisect_right(rejoins, beat_at(impact) + EPSILON)
                    if index == len(rejoins):
                        rejoin = self.end
                    else:
                        rejoin_beat = rejoins[index]
                        if rejoin_beat not in rejoin_times:
                            rejoin_times[rejoin_beat] = seconds(rejoin_beat)
                        rejoin = rejoin_times[rejoin_beat]
                elif self.tail_beats:
                    rejoin = (self.end if release == self.end else
                              project.clock.seconds_at_beat(release_beat + self.tail_beats))
                else:
                    rejoin = release if self.tail_beats == 0 or release == self.end else release + self.tail
            candidate = Impact(impact, raw, anchor, strength, beat, rejoin, trigger, impact_beat,
                               release, release_name, release_beat, tail_span_beats, clear_name, source)
            incumbent = targets.get(impact)
            # When exact targets coincide (including after snapping), preserve
            # the authored hit. Within either source retain the usual ranking.
            if incumbent is None or (source != "cue", -strength, raw, anchor) < (
                incumbent.source != "cue", -incumbent.strength, incumbent.anchor_seconds, incumbent.anchor,
            ):
                targets[impact] = candidate
        self.guarded_peaks = _guarded_peak_targets(targets, guards, beat_at) if guards else []
        self.times = tuple(sorted(targets))
        self.impacts = tuple(targets[when] for when in self.times)
        rate_rows, rate_times = cue_track(pulse_rates.keys(), "pulse_rate_cues")
        end_tracks = {name: cue_track({name}, "pulse rate end_cue")
                      for name in {change.end_cue for change in pulse_rates.values()} if name is not None}
        self.pulse_tracks = {}
        if rate_rows:
            for impact in self.impacts:
                end = self.activation_end(impact)
                start_index = bisect_left(rate_times, impact.seconds)
                stop_index = bisect_left(rate_times, end)
                if stop_index <= start_index:
                    continue
                anchor = beat_at(impact.seconds)
                points = []
                for cue in rate_rows[start_index:stop_index]:
                    change = pulse_rates[cue.text]
                    beat = beat_at(cue.source_seconds)
                    finish = None
                    span = change.transition_beats
                    if change.end_cue is not None:
                        endpoint = next_cue(end_tracks[change.end_cue], cue.source_seconds)
                        if endpoint is None or endpoint.source_seconds >= end:
                            continue
                        finish = endpoint.source_seconds
                        span = beat_at(finish) - beat
                    if points:
                        travel, rate, _ = points[-1].sample(beat)
                    else:
                        rate = self.pulse_rate
                        travel = _pulse_travel(0., beat-anchor, rate)
                    points.append(_PulseRatePoint(cue.source_seconds, beat, travel, rate, change.rate, span,
                                                  change.easing, cue.text, change.end_cue, finish))
                if points:
                    self.pulse_tracks[impact.seconds] = tuple(p.seconds for p in points), tuple(points)
        pose_rows, pose_times = cue_track(poses.keys(), "pulse_pose_cues")
        pose_ends = {name: cue_track({name}, "pulse pose end_cue") for _, name, *_ in poses.values()}
        self.pose_tracks = {}
        if pose_rows:
            for impact in self.impacts:
                end = self.activation_end(impact)
                first, last = bisect_left(pose_times, impact.seconds), bisect_left(pose_times, end)
                points = []
                for cue in pose_rows[first:last]:
                    target, end_cue, ease, direction, turns = poses[cue.text]
                    endpoint = next_cue(pose_ends[end_cue], cue.source_seconds)
                    if endpoint is None or endpoint.source_seconds >= end:
                        continue
                    start, finish = beat_at(cue.source_seconds), beat_at(endpoint.source_seconds)
                    if finish <= start:
                        continue
                    from_offset = points[-1].sample(start)[0] if points else 0.
                    _, unsteered, _, _, _ = self._pulse_sample(impact, endpoint.source_seconds, finish)
                    settled = target-unsteered
                    step = _pose_delta(settled-from_offset, direction, turns)
                    points.append(_PulsePose(cue.text, end_cue, cue.source_seconds, endpoint.source_seconds,
                                            start, finish, from_offset, settled, step, target, ease, direction, turns))
                if points:
                    self.pose_tracks[impact.seconds] = tuple(p.seconds for p in points), tuple(points)
        self.anchor_names = frozenset({"Beat grid"}) if self.source == "beat" else frozenset(wanted) | peak_names
        self.evidence = dict(
            handoff_seconds=self.handoff_seconds, handoff_beats=self.handoff_beats,
            source=self.source, alignment=self.alignment, pulse_period_beats=self.pulse_period_beats,
            lead_curve=config.get("lead_curve"), recovery_curve=config.get("recovery_curve"),
            pulse_swing=self.pulse_swing, pulse_curve=config.get("pulse_curve"),
            pulse_rate=self.pulse_rate, pulse_rate_cues=config.get("pulse_rate_cues", {}),
            pulse_pose_cues=config.get("pulse_pose_cues", {}),
            lead_seconds=self.lead if self.lead_beats is None else None, lead_beats=self.lead_beats,
            tail_seconds=self.tail if self.tail_beats is None and not (self.locked_rejoin or paired) else None,
            tail_beats=self.tail_beats, rejoin_grid=config.get("rejoin_grid"),
            nudge_seconds=nudge, snap_to_grid=snap, cue_file=cue_ref,
            release_cue_names=config.get("release_cue_names"), clear_cue_names=config.get("clear_cue_names"),
            recovery_clock=recovery_clock if paired else None,
            release_policy=("first release before first clear; missing release cuts, missing clear holds" if paired
                            else "first later cue ends recovery; shorten tail to fit or hold to cut" if self.clear_at_cue
                            else "first later cue in the excerpt, or hold to cut" if self.hold else None),
            grid=config.get("grid", {}) if grid is not None else None, cue_names=config.get("cue_names"),
            target_count=len(self.times),
            frame_policy="first sampled frame at or after impact; latest impact wins same sampled frame",
            overlap_policy=("sampled impacts win; locked grid-rejoin tails and rejoin frames outrank anticipation; "
                            "cue holds, locked clears and first release frames outrank anticipation; otherwise closest active wins"),
            time_policy="source clock; original peaks and cue timestamps retained; no repeat carry",
        )
        if mixed:
            self.evidence["coincident_target_policy"] = "named cues outrank recorded peaks at the same target time"
        if "cue_peak_guards" in config:
            self.evidence.update(cue_peak_guards=guard_config, guarded_peak_count=len(self.guarded_peaks))

    def cycle_at(self, frame):
        p = self.project
        output = min(Fraction(frame, p.fps), p.duration - Fraction(1, p.sample_rate))
        return int(output // p.slice_duration)

    def frame_at(self, seconds, cycle):
        """First native output frame at or after a source time in this repeat."""
        return ceil((float(cycle * self.project.slice_duration) + (seconds - self.start))
                    * self.project.fps - EPSILON)

    def activation_end(self, impact):
        following = bisect_right(self.times, impact.seconds)
        next_impact = self.times[following] if following < len(self.times) else self.end
        return min(impact.rejoin, next_impact, self.end)

    @staticmethod
    def _active_point(tracks, impact, now):
        if impact.seconds in tracks:
            times, points = tracks[impact.seconds]
            i = bisect_right(times, now + EPSILON)
            if i:
                return points[i-1]
        return None

    def _pulse_sample(self, impact, now, source_beat, *, reset=False):
        period = self.pulse_period_beats
        point = self._active_point(self.pulse_tracks, impact, now)
        travel, rate, progress = point.sample(source_beat) if point else (0., self.pulse_rate, 1.)
        pulse = 0.
        if period and not reset:
            if point is None:
                anchor = impact.impact_beat
                if anchor is None:
                    anchor = self.project.clock.beat_at(impact.seconds)
                travel = _pulse_travel(0., source_beat-anchor, rate)
            pulse = _pulse_progress(travel, period, self.pulse_swing)
        motion = self.pulse_curve.sample(pulse) if self.pulse_curve else pulse
        return pulse, motion, point, rate if period else 0., progress

    def at(self, ctx):
        p = self.project
        # The same native frame lattice drives the cue inspection report.
        cycle = self.cycle_at(ctx.frame)
        now = ctx.source_seconds
        source_beat = p.clock.beat_at(now)

        def frame(seconds):
            return self.frame_at(seconds, cycle)

        def lead_progress(event):
            return (1 - (event.impact_beat - source_beat) / self.lead_beats
                    if self.lead_beats else 1 - (event.seconds - now) / self.lead)

        def tail_progress(event):
            return ((source_beat - event.release_beat) / event.tail_span_beats
                    if event.tail_span_beats else max(0., now - event.release) / (event.rejoin - event.release))

        def report(active, phase, progress):
            progress = min(1., max(0., progress))
            curve = self.lead_curve if phase == "lead" else self.recovery_curve if phase == "tail" else None
            pulse_phase, base_motion, rate_point, rate, rate_progress = self._pulse_sample(
                active, now, source_beat, reset=phase == "impact"
            )
            pose = self._active_point(self.pose_tracks, active, now)
            locked = False
            pose_progress = None
            motion = base_motion
            if pose is not None and phase not in ("impact", "clear", "rejoin"):
                offset, pose_progress = pose.sample(source_beat)
                locked = frame(pose.end_seconds) == ctx.frame and now + EPSILON >= pose.end_seconds
                motion = pose.target if locked else (base_motion+offset) % 1
            return dict(
                activation_end_source_seconds=self.activation_end(active),
                phase=phase, progress=progress, render_progress=curve.sample(progress) if curve else progress,
                strength=active.strength, source=active.source,
                anchor=active.anchor, source_anchor_seconds=active.anchor_seconds,
                trigger_source_seconds=active.trigger, impact_source_seconds=active.seconds,
                impact_source_beat=active.impact_beat, pulse_phase=pulse_phase, render_pulse_phase=motion,
                pulse_base_motion_phase=base_motion, pulse_pose_cue=pose.cue if pose else None,
                pulse_pose_source_seconds=pose.seconds if pose else None,
                pulse_pose_end_cue=pose.end_cue if pose else None,
                pulse_pose_progress=pose_progress, pulse_pose_target=pose.target if pose else None,
                pulse_pose_direction=pose.direction if pose else None, pulse_pose_turns=pose.turns if pose else None,
                pulse_pose_travel=pose.delta if pose else None,
                pulse_pose_end_source_seconds=pose.end_seconds if pose else None, pulse_pose_locked=locked,
                pulse_rate=rate,
                pulse_rate_target=rate_point.target_rate if rate_point else rate,
                pulse_rate_progress=rate_progress,
                pulse_rate_end_cue=rate_point.end_cue if rate_point else None,
                pulse_rate_end_source_seconds=rate_point.end_seconds if rate_point else None,
                pulse_rate_cue=rate_point.cue if rate_point else None,
                pulse_rate_source_seconds=rate_point.seconds if rate_point else None,
                impact_frame=frame(active.seconds), target_beat=active.target_beat,
                rejoin_source_seconds=active.rejoin,
                rejoin_frame=frame(active.rejoin) if active.rejoin < self.end else None,
                locked_rejoin=self.locked_rejoin, release_cue=active.release_name,
                release_source_seconds=active.release if self.hold else None,
                release_frame=(frame(active.release) if active.release_name is not None
                               or (active.clear_name is not None and active.release < active.rejoin) else None),
                clear_cue=active.clear_name, clear_frame=frame(active.rejoin) if active.clear_name is not None else None,
                clear_source_seconds=active.rejoin if active.clear_name is not None else None,
            )

        i = bisect_right(self.times, now + EPSILON)
        before = self.impacts[i-1] if i else None
        after = self.impacts[i] if i < len(self.impacts) else None
        if before is not None and frame(before.seconds) == ctx.frame:
            active, phase, progress = before, "impact", 1.
        elif before is not None and before.clear_name is not None and frame(before.rejoin) == ctx.frame:
            active, phase, progress = before, "clear", 1.
        elif before is not None and self.locked_rejoin and frame(before.rejoin) == ctx.frame:
            active, phase, progress = before, "rejoin", 1.
        elif before is not None and self.hold and now + EPSILON < before.release:
            active, phase, progress = before, "hold", 1.
        elif (before is not None and (before.release_name is not None or before.clear_name is not None)
              and frame(before.release) == ctx.frame):
            active, phase, progress = before, "release", 1. if before.release >= before.rejoin else 0.
        else:
            options = []
            if before is not None and now + EPSILON < before.rejoin:
                age = max(0., now - before.release)
                distance = -1 if self.locked_rejoin or before.clear_name is not None else age
                options.append((distance, 0, before, "tail", tail_progress(before)))
            if after is not None and after.trigger < after.seconds and now + EPSILON >= after.trigger:
                wait = after.seconds - now
                options.append((wait, 1, after, "lead", lead_progress(after)))
            if not options:
                return None
            _, _, active, phase, progress = min(options)
        ordinary = report(active, phase, progress)
        if (not (self.handoff_seconds or self.handoff_beats) or phase not in ("hold", "tail", "lead")
                or before is None or after is None or not before.seconds < now + EPSILON < before.rejoin
                or not after.trigger < now < after.seconds):
            return ordinary

        # Blend only an extant outgoing pose and the next anticipation.
        # Sampled impacts, releases, and explicitly clean frames always win.
        if self.handoff_beats:
            beat_at = p.clock.beat_at
            target = beat_at(after.seconds)
            start = max(beat_at(after.trigger), target - self.handoff_beats)
            point = beat_at(now)
        else:
            target = after.seconds
            start = max(after.trigger, target - self.handoff_seconds)
            point = now
        if point <= start or target <= start:
            return ordinary
        u = min(1., (point - start) / (target - start))
        holding = now + EPSILON < before.release
        outgoing = report(before, "hold" if holding else "tail", 1. if holding else tail_progress(before))
        outgoing["handoff"] = dict(mix=u*u*(3 - 2*u), incoming=report(after, "lead", lead_progress(after)))
        return outgoing
