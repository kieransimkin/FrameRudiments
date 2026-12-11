"""Immutable droplet launch/contact schedule on the project's source beat clock."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from .io import fields, number
from .note_view_support import text
from .particle_timing import BeatCells, EPSILON, seconds_for_beat


@dataclass(frozen=True, slots=True)
class Droplet:
    launch: float
    impact: float
    axis: int
    strength: float
    beat: float | None = None
    peak: float | None = None

    def report(self, names, now, mode):
        anchor = self.peak if self.peak is not None else self.impact if mode == "beat-impact" else self.launch
        return dict(
            name=names[self.axis],
            source_seconds=anchor,
            launch_source_seconds=self.launch,
            impact_source_seconds=self.impact,
            peak_source_seconds=self.peak,
            target_beat=self.beat,
            trigger=mode,
            strength=self.strength,
            age_seconds=max(0.0, now - self.launch),
        )


class DropTiming:
    modes = ("peak-launch", "beat-launch", "beat-impact", "peak-to-beat")

    def __init__(self, config):
        fields(config, {"mode", "grid", "lanes", "spectrum_mix", "snap", "window_beats"}, "sonic drop timing")
        self.mode = config.get("mode", "peak-launch")
        if self.mode not in self.modes:
            raise ValueError(
                "Sonic drop timing mode must be peak-launch, beat-launch, beat-impact or peak-to-beat"
            )
        if self.mode == "peak-launch" and (config.keys() & {"grid", "lanes", "snap", "window_beats"}):
            raise ValueError("Peak-launch does not accept beat-grid controls")
        if self.mode != "peak-to-beat" and (config.keys() & {"snap", "window_beats"}):
            raise ValueError("Drop snap and window_beats apply only to peak-to-beat")
        if not self.periodic and "lanes" in config:
            raise ValueError("Drop lanes apply only to beat-launch or beat-impact")
        self.cells = BeatCells(config.get("grid", {})) if self.mode != "peak-launch" else None
        lanes = config.get("lanes", ["Beat"])
        if not isinstance(lanes, list) or not 1 <= len(lanes) <= 8:
            raise ValueError("Drop timing needs 1..8 beat lanes")
        self.lanes = tuple(text(name, "Drop lane name", 32) for name in lanes)
        if len(set(self.lanes)) != len(self.lanes):
            raise ValueError("Drop lane names must be unique")
        self.mix = number(config.get("spectrum_mix", 0), "Drop spectrum mix", minimum=0, maximum=1)
        self.snap = config.get("snap", "nearest")
        if self.snap not in ("nearest", "previous", "next"):
            raise ValueError("Drop snap must be nearest, previous or next")
        width = min(2, self.cells.step / 2) if self.cells else 0.25
        self.window = number(config.get("window_beats", width), "Drop snap window", minimum=0, maximum=2)

    @property
    def periodic(self):
        return self.mode in ("beat-launch", "beat-impact")

    def _match(self, beats, probe):
        right = bisect_left(beats, probe - EPSILON)
        left = bisect_right(beats, probe + EPSILON) - 1
        previous = left if left >= 0 else None
        following = right if right < len(beats) else None
        if self.snap == "previous":
            result = previous
        elif self.snap == "next":
            result = following
        elif previous is None:
            result = following
        elif following is None or probe - beats[previous] <= beats[following] - probe + EPSILON:
            result = previous
        else:
            result = following
        if result is None or abs(probe - beats[result]) > self.window + EPSILON:
            return None
        return result

    def events(self, clock, start, end, fall, peaks, bands_at):
        def strength_at(axis, when, strength):
            if not self.mix:
                return strength
            band = bands_at(when)[axis % 3]
            return strength * (1 - self.mix + self.mix * band)

        if self.mode == "peak-launch":
            for when, axis, intensity in peaks:
                strength = strength_at(axis, when, intensity)
                if strength > 0:
                    yield Droplet(when, when + fall, axis, strength, peak=when)
            return

        grid = tuple(self.cells.grid(clock.beat_at(start), clock.beat_at(end)))
        beats = tuple(beat for beat, _ in grid)
        if self.periodic:
            for beat, accent in grid:
                when = seconds_for_beat(clock, beat, start, end)
                cell = round((beat - self.cells.phase) / self.cells.step)
                axis = cell % len(self.lanes)
                strength = strength_at(axis, when, accent)
                if strength > 0:
                    launch = when if self.mode == "beat-launch" else when - fall
                    yield Droplet(
                        launch, launch + fall if self.mode == "beat-launch" else when, axis, strength, beat
                    )
            return

        # One drop per lane per grid cell: the stronger observed source peak
        # wins, with the earlier peak breaking ties. Original peak times stay
        # in the evidence and are never modified in the recording.
        assigned = {}
        for when, axis, strength in peaks:
            index = self._match(beats, clock.beat_at(when))
            if index is None:
                continue
            prior = assigned.get((index, axis))
            if prior is None or strength > prior[0]:
                assigned[index, axis] = strength, when
        contacts = {}
        for (index, axis), (peak_strength, peak) in sorted(assigned.items()):
            beat, accent = grid[index]
            if index not in contacts:
                contacts[index] = seconds_for_beat(clock, beat, start, end)
            contact = contacts[index]
            strength = strength_at(axis, contact, peak_strength * accent)
            if strength > 0:
                yield Droplet(contact - fall, contact, axis, strength, beat, peak)
