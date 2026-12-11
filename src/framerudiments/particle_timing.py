"""Particle launch/target scheduling on the canonical source beat clock."""
from bisect import bisect_left
from dataclasses import dataclass
import math

from .io import fields, integer, number
from .motion import Motion

EPSILON = 1e-9
MAX_ROOTS = 100_000
MAX_SIGNAL_SAMPLES = 360_000


@dataclass(frozen=True, slots=True)
class ParticleTarget:
    launch: float
    target: float
    beat: float
    accent: float
    event: str | None
    trigger: str

    def report(self):
        return dict(launch_seconds=self.launch, target_seconds=self.target, beat=self.beat,
                    accent=self.accent, event=self.event, trigger=self.trigger)


def seconds_for_beat(clock, value, first, last):
    if abs(clock.beat_at(first)-value) < EPSILON:
        return first
    if abs(clock.beat_at(last)-value) < EPSILON:
        return last
    for _ in range(48):
        mid = (first+last)/2
        if clock.beat_at(mid) < value:
            first = mid
        else:
            last = mid
    return (first+last)/2


class BeatCells:
    """Shared phase and odd-cell swing for cadence and cue quantisation."""

    def __init__(self, config, *, snap=False):
        common = {"subdivision", "phase_beats", "swing"}
        fields(config, common | ({"mode", "window_beats"} if snap else {"every_beats", "accents"}),
               "particle beat quantisation" if snap else "particle beat grid")
        division = integer(config.get("subdivision", 1), "particle beat subdivisions", minimum=1, maximum=32)
        self.step = number(config.get("every_beats", 1), "particle beat interval", minimum=1/32, maximum=128)/division
        if self.step < 1/64:
            raise ValueError("Particle beat cells must be at least 1/64 beat")
        self.phase = number(config.get("phase_beats", 0), "particle beat phase", minimum=-4096, maximum=4096)
        self.swing = number(config.get("swing", 0), "particle beat swing", minimum=0, maximum=.49)
        accents = config.get("accents", [1])
        if not isinstance(accents, list) or not 1 <= len(accents) <= 64:
            raise ValueError("Particle beat grid needs 1–64 accent levels")
        self.accents = tuple(number(value, "particle beat accent", minimum=0, maximum=1) for value in accents)
        self.mode = config.get("mode", "nearest")
        if self.mode not in ("nearest", "previous", "next"):
            raise ValueError("Particle quantisation mode must be nearest, previous or next")
        self.window = number(config.get("window_beats", self.step), "particle quantisation window",
                             minimum=0, maximum=2)

    def cell(self, n):
        return self.phase+self.step*(n+(self.swing if n%2 else 0))

    def grid(self, start, end):
        a = math.floor((start-self.phase)/self.step)-1
        b = math.ceil((end-self.phase)/self.step)+1
        if b-a > MAX_ROOTS:
            raise ValueError("Particle beat grid exceeds the scheduling budget")
        for index in range(a,b+1):
            beat, accent = self.cell(index), self.accents[index % len(self.accents)]
            if start-EPSILON <= beat < end-EPSILON and accent:
                yield beat, accent

    def snap(self, beat):
        n = math.floor((beat-self.phase)/self.step)
        candidates = [self.cell(i) for i in range(n-2,n+4)]
        if self.mode == "previous":
            result = max(x for x in candidates if x <= beat+EPSILON)
        elif self.mode == "next":
            result = min(x for x in candidates if x >= beat-EPSILON)
        else:
            result = min(candidates, key=lambda x: (abs(x-beat), x))
        return result if abs(result-beat) <= self.window+EPSILON else beat


class SignalSchedule:
    """Hysteretic rising crossings of a native recorded or procedural axis."""

    def __init__(self, config, project):
        fields(config, {"motion", "axis", "threshold", "release", "cooldown_beats", "sample_hz", "fire_at_start"},
               "particle signal scheduler")
        if "motion" not in config:
            raise ValueError("Particle signal scheduler requires a native motion")
        self.motion = Motion(config["motion"], project.base, project.clock)
        self.threshold = number(config.get("threshold", .6), "particle signal threshold", minimum=-.99, maximum=1)
        self.release = number(config.get("release", .2), "particle signal release", minimum=-1, maximum=self.threshold)
        if self.release >= self.threshold:
            raise ValueError("Particle signal release must be below threshold")
        self.cooldown = number(config.get("cooldown_beats", .5), "particle signal cooldown", minimum=0, maximum=64)
        self.fire_at_start = config.get("fire_at_start", False)
        if type(self.fire_at_start) is not bool:
            raise ValueError("Particle signal fire_at_start must be boolean")
        self.hz = integer(config.get("sample_hz", 120), "particle signal Hz", minimum=10, maximum=120)
        axis = config.get("axis", 0)
        if isinstance(axis, str):
            if axis not in self.motion.value_dimensions:
                raise ValueError("Particle signal axis does not exist in the native motion")
            axis = self.motion.value_dimensions.index(axis)
        self.axis = integer(axis, "particle signal axis", maximum=len(self.motion.value_dimensions)-1)

    def crossings(self, clock, start, end, shift):
        span = end-start
        last = math.ceil(span*self.hz)
        last_beat, older, armed = -math.inf, None, True
        for i in range(last):
            seconds = start+i/self.hz
            beat = clock.beat_at(seconds)+shift
            value = self.motion.values(seconds, continuous_beat=beat)[self.axis]
            if not i and value >= self.threshold and not self.fire_at_start:
                armed = False
            if value <= self.release:
                armed = True
            if armed and value >= self.threshold:
                armed = False
                fraction = ((self.threshold-older)/(value-older)
                            if older is not None and older < self.threshold < value else 1)
                t = seconds-(1-fraction)/self.hz if i else seconds
                hit = clock.beat_at(t)+shift
                if hit-last_beat+EPSILON >= self.cooldown:
                    last_beat = hit
                    yield hit
            older = value


def schedule_particle_targets(config, owner, event_lead):
    from .particle_engine import _read_cues, _selected

    p = owner.project
    p0, p1 = p.start_sample/p.sample_rate, p.end_sample/p.sample_rate
    duration = p1-p0
    start_beat, end_beat = p.clock.beat_at(p0), p.clock.beat_at(p1)
    scope = config.get("clock", "source")
    if scope not in ("source", "continuous"):
        raise ValueError("Particle beat clock must be source or continuous")
    align = config.get("align_event")
    if "align_event" in config and align not in ("apex", "death"):
        raise ValueError("Particle alignment event must be apex or death")
    if align is not None and "lead_seconds" in config:
        raise ValueError("Use either align_event or lead_seconds, not both")
    lead = number(config.get("lead_seconds", 0), "particle event lead seconds", minimum=0, maximum=12)

    beats = grid = cues = signal = snap = None
    if "quantize" in config:
        if "cue_labels" not in config and "signal" not in config:
            raise ValueError("Only cue and signal schedules can be quantised")
        snap = BeatCells(config["quantize"], snap=True)
    if "cue_labels" in config:
        patterns = config["cue_labels"]
        if (not isinstance(patterns, list) or not 1 <= len(patterns) <= 64 or
                any(not isinstance(label, str) or not label for label in patterns)):
            raise ValueError("Particle cue schedule needs 1–64 label patterns")
        ref = p.data.get("cues")
        if ref is None:
            raise ValueError("Particle cue schedule needs pinned project cues")
        cues = [(p.clock.beat_at(float(event.second)), float(event.second))
                for event in _read_cues(p.ref(ref)["path"], source_sha=p.audio_ref["sha256"])
                if p0 <= event.second < p1 and _selected(event, patterns)]
    elif "grid" in config:
        grid = BeatCells(config["grid"])
    elif "signal" in config:
        signal = SignalSchedule(config["signal"], p)
        if math.ceil(duration*signal.hz)*(p.repeats if scope == "continuous" else 1) > MAX_SIGNAL_SAMPLES:
            raise ValueError("Particle signal scheduling exceeds 360,000 samples; narrow the excerpt or lower sample_hz")
        p.inputs.extend(signal.motion.files)
    else:
        raw = config["beats"]
        if not isinstance(raw, list) or not 1 <= len(raw) <= 4096:
            raise ValueError("Particle beat schedule needs 1–4096 beat numbers")
        beats = sorted(number(value, "particle schedule beat") for value in raw)

    result = []
    cached_source_hits = None
    precomputed = None
    for cycle in range(p.repeats):
        shift = cycle*(end_beat-start_beat) if scope == "continuous" else 0
        lo, hi = start_beat+shift, end_beat+shift
        if shift == 0 and precomputed is not None:
            timings = precomputed
        else:
            if cues is not None:
                nominal = [(beat+shift, 1., seconds, "cue") for beat,seconds in cues]
            elif grid is not None:
                nominal = [(beat, accent, None, "grid") for beat,accent in grid.grid(lo,hi)]
            elif signal is not None:
                if not shift and cached_source_hits is not None:
                    hits = cached_source_hits
                else:
                    hits = tuple(signal.crossings(p.clock,p0,p1,shift))
                    if not shift:
                        cached_source_hits = hits
                nominal = [(beat,1.,None,"signal") for beat in hits]
            else:
                a,b = bisect_left(beats,lo-EPSILON),bisect_left(beats,hi-EPSILON)
                nominal = [(beat,1.,None,"beat") for beat in beats[a:b]]
            timings, seen = [], set()
            for beat, accent, source, trigger in nominal:
                snapped = snap.snap(beat) if snap is not None else beat
                # A snap beyond the current excerpt never teleports a cue to another repeat.
                if not lo-EPSILON <= snapped < hi-EPSILON:
                    snapped = beat
                if snap is not None and round(snapped,10) in seen:
                    continue
                seen.add(round(snapped,10))
                seconds = (source if source is not None and snapped == beat else
                           seconds_for_beat(p.clock,snapped-shift,p0,p1))
                timings.append((seconds,snapped,accent,trigger))
            if shift == 0:
                precomputed = timings

        for when, beat, accent, trigger in timings:
            target = max(0.,when-p0)+cycle*duration
            anticipation = event_lead(align,target) if align else lead
            launch = when-anticipation
            if p0-EPSILON <= launch < p1-EPSILON and owner.start-EPSILON <= launch < owner.end:
                result.append(ParticleTarget(max(0.,launch-p0)+cycle*duration,target,beat,accent,align,trigger))
                if len(result) > MAX_ROOTS:
                    raise ValueError("Particle program schedules too many root events")
    return tuple(sorted(result, key=lambda event: (event.launch,event.target)))
