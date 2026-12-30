"""Explicit authored time values on the established project musical clock.

This is a compiler for authored *timing*, not a new beat tracker. Numeric
legacy fields keep their original units. No resource timeout or physical
exposure/simulation step is interpreted as musical time.
"""
from __future__ import annotations

from fractions import Fraction
from copy import deepcopy
import math

from .timeline import half_up


# DanceRudiments public native recording clock. Its released wheel is a
# normal production dependency; lightweight source-only tests can still use
# the verified fixed-scale contract without loading native motion.
try:
    from dancerudiments import PIPS_PER_BEAT
except ImportError:
    PIPS_PER_BEAT = 64
if PIPS_PER_BEAT != 64:
    raise ValueError("Unsupported DanceRudiments pip clock")
# DanceMoves browser clock, explicitly not TuneMoves MIDI PPQ.
TICKS_PER_BEAT = 16
_UNITS = frozenset({"seconds", "beats", "frames", "ticks", "pips"})


def rational(value):
    """Exact decimal/fraction syntax; booleans and nonfinite values are invalid."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Fraction)):
        raise ValueError("Timing needs a finite number or rational string")
    if isinstance(value, str) and (len(value) > 64 or not value.strip()):
        raise ValueError("Invalid rational timing value")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Timing must be finite")
    try:
        # Disallow huge exponent strings before constructing unbounded integers.
        if isinstance(value, str) and ("e" in value.lower()):
            raise ValueError("Use a decimal or fraction, not exponent notation")
        result = Fraction(str(value))
        if result.numerator.bit_length() > 256 or result.denominator.bit_length() > 256:
            raise ValueError("Timing rational exceeds the supported precision")
        return result
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Invalid rational timing value") from exc


def unit_value(value, *, allow_anchor=False):
    if not isinstance(value, dict):
        raise ValueError("Explicit timing needs exactly one seconds, beats, frames, ticks or pips unit")
    present = _UNITS & value.keys()
    allowed = _UNITS | ({"at"} if allow_anchor else set())
    if len(present) != 1 or set(value) - allowed:
        raise ValueError("Choose exactly one timing unit; do not mix clock and beat values")
    unit = next(iter(present))
    amount = rational(value[unit])
    if unit in {"ticks", "pips"}:
        if amount.denominator != 1:
            raise ValueError("Ticks and pips require integral counts; use fractional beats for fractions")
        amount /= TICKS_PER_BEAT if unit == "ticks" else PIPS_PER_BEAT
        unit = "beats"
    return unit, amount


class MusicalTiming:
    """Exact source and repeated-excerpt output beat mapping.

    Source beat positions follow the pinned grid's zero/Beat 1 origin.
    Output beat zero is the exact selected source sample; repeated excerpts
    concatenate their actual beat spans. No constant-BPM approximation.
    """
    def __init__(self, clock, fps, source_start=0, source_end=None):
        self.clock = clock
        self.fps = rational(fps)
        if self.fps <= 0:
            raise ValueError("Timing needs a positive output frame rate")
        self.source_start = rational(source_start)
        self.source_end = None if source_end is None else rational(source_end)
        if self.source_end is not None and self.source_end <= self.source_start:
            raise ValueError("Timing needs a positive source excerpt")
        self.variable = bool(getattr(clock, "beats", ()) or getattr(clock, "anchors", ()))

    def _beat(self, seconds):
        if self.clock is None:
            raise ValueError("Beat timing needs a justified BPM or pinned beat map")
        return self.clock.beat_at_exact(seconds)

    def _seconds(self, beat):
        if self.clock is None:
            raise ValueError("Beat timing needs a justified BPM or pinned beat map")
        return self.clock.seconds_at_beat_exact(beat)

    def _output_beat(self, seconds):
        base = self._beat(self.source_start)
        if self.source_end is None:
            return self._beat(self.source_start + seconds) - base
        length = self.source_end - self.source_start
        span = self._beat(self.source_end) - base
        cycle, remainder = divmod(seconds, length)
        return cycle * span + self._beat(self.source_start + remainder) - base

    def _output_seconds(self, beat):
        base = self._beat(self.source_start)
        if self.source_end is None:
            return self._seconds(base + beat) - self.source_start
        length = self.source_end - self.source_start
        span = self._beat(self.source_end) - base
        cycle, remainder = divmod(beat, span)
        return cycle * length + self._seconds(base + remainder) - self.source_start

    def beat_at(self, seconds, *, domain="output"):
        value = rational(seconds)
        if domain == "source":
            return self._beat(value)
        if domain == "output":
            return self._output_beat(value)
        raise ValueError("Unknown timing clock domain")

    def seconds_at_beat(self, beat, *, domain="output"):
        value = rational(beat)
        if domain == "source":
            return self._seconds(value)
        if domain == "output":
            return self._output_seconds(value)
        raise ValueError("Unknown timing clock domain")

    def position(self, value, *, domain="output"):
        unit, amount = unit_value(value)
        if unit == "seconds":
            return amount
        if unit == "frames":
            return amount / self.fps
        return self.seconds_at_beat(amount, domain=domain)

    def duration(self, value, *, start=None, domain="output", backwards=False):
        """Resolve a span at the actual event start (or end for a fade-out).

        For an otherwise unanchored fixed-duration blend on a variable map,
        require explicit `at`. Do not silently sample BPM at time zero.
        """
        unit, amount = unit_value(value, allow_anchor=True)
        if "at" in value:
            anchor = self.position(value["at"], domain=domain)
            if start is not None and anchor != rational(start):
                raise ValueError("Timing anchor conflicts with the event boundary")
            start = anchor
        if unit != "beats":
            if "at" in value:
                raise ValueError("An explicit anchor is only needed for a beat span")
            return amount if unit == "seconds" else amount / self.fps
        if start is None:
            if self.variable:
                raise ValueError("Variable-tempo duration needs its event boundary or explicit at")
            start = 0
        start = rational(start)
        beat = self.beat_at(start, domain=domain)
        sign = -1 if backwards else 1
        end = self.seconds_at_beat(beat + sign * amount, domain=domain)
        return sign * (end - start)

    def beat_value(self, value, *, start=None, domain="source", position=False):
        """Express an explicit unit in an existing native beat-valued field."""
        unit, amount = unit_value(value, allow_anchor=not position)
        if unit == "beats":
            if "at" in value:
                raise ValueError("A native beat value does not require a clock anchor")
            return amount
        seconds = amount if unit == "seconds" else amount / self.fps
        if position:
            return self.beat_at(seconds, domain=domain)
        if "at" in value:
            anchor = self.position(value["at"], domain=domain)
            if start is not None and anchor != rational(start):
                raise ValueError("Timing anchor conflicts with the event boundary")
            start = anchor
        if start is None:
            if self.variable:
                raise ValueError("Clock span in a variable-tempo beat field needs an event boundary or explicit at")
            start = 0
        start = rational(start)
        return self.beat_at(start + seconds, domain=domain) - self.beat_at(start, domain=domain)

    def frames(self, value, *, start=None, domain="output", backwards=False):
        """Round the two exact endpoints, not independently rounded durations."""
        if "at" in value and start is None:
            start = self.position(value["at"], domain=domain)
        duration = self.duration(value, start=start, domain=domain, backwards=backwards)
        start = rational(start if start is not None else 0)
        if backwards:
            return half_up(start * self.fps) - half_up((start - duration) * self.fps)
        return half_up((start + duration) * self.fps) - half_up(start * self.fps)


# Existing authored fields whose legacy values are seconds or encoded frames.
# Traversal is restricted to project-owned authoring documents; imported
# receipts, audio/sample evidence, native analysis data, model settings and
# physical shutter/timeout fields are not reinterpreted.
_SOURCE_POSITIONS = {"start_seconds", "end_seconds", "at_source_seconds"}
_OUTPUT_POSITIONS = {"at_output_seconds"}
_SECOND_DURATIONS = {
    "duration_seconds", "transition_seconds", "hold_seconds", "rise_seconds",
    "release_seconds", "decay_seconds", "fade_seconds", "fade_in_seconds",
    "fade_out_seconds", "attack_seconds", "delay_seconds", "interval_seconds",
    "period_seconds", "lifetime_seconds", "history_seconds", "lookahead_seconds",
    "offset_seconds", "source_offset_seconds", "time_offset_seconds",
    "afterglow_seconds", "bounce_seconds", "flash_seconds", "handoff_seconds",
    "lead_seconds", "memory_seconds", "nudge_seconds", "orbit_seconds",
    "reply_seconds", "ring_seconds", "sweep_seconds", "tail_seconds",
    "together_seconds", "trail_seconds", "travel_seconds",
    "shard_duration", "tear_duration", "lifetime",
}
_NATIVE_BEAT_SPANS = {
    "duration_beats", "transition_beats", "hold_beats", "release_beats",
    "recover_beats", "fade_in_beats", "fade_out_beats", "delay_beats",
    "period_beats", "pulse_period_beats", "rejoin_hold_beats", "cooldown_beats",
    "lifetime_beats", "offset_beats", "phase_beats", "lease_beats",
}
_NATIVE_BEAT_POSITIONS = {"start_beat", "origin_beat"}
_FRAME_DURATIONS = {
    "rastermoves_lod_blend_frames", "lod_blend_frames", "ai_seed_fade_frames",
    "duration_frames", "lifetime_frames", "travel_frames", "fade_frames",
    "hold_frames", "transition_frames", "blend_frames",
}
_AUTHORING_ROOTS = {
    "layers", "word_indicator", "layer_animations", "layer_masks",
    "layer_displacement", "effects", "post_effects", "effect_graph",
    "effect_graph_controls", "performance_score",
    "visualiser_routing", "visualiser_stage_injections", "captions",
    "word_captions", "lyric_art", "identity", "stem_sources",
    "rastermoves_lod_blend_frames",
}


def _explicit(value):
    return isinstance(value, dict) and bool(_UNITS & value.keys())


def compile_project_timing(authored, timing):
    """Resolve explicit fixed spans before legacy validators/renderers consume them.

    Existing native *_beats controls remain native. For dynamic cue/word
    durations with no fixed event anchor, the dedicated consumer owns timing.
    A new explicit unit object cannot be swallowed as an arbitrary geometry
    value: the downstream schema must still accept the original field.
    """
    if not any(key in authored for key in _AUTHORING_ROOTS):
        return authored
    changed = False

    def walk(value, path=(), inherited_domain="output", inherited_clock=None):
        nonlocal changed
        if isinstance(value, list):
            return [walk(row, path, inherited_domain, inherited_clock) for row in value]
        if not isinstance(value, dict):
            return value
        result = dict(value)
        # Layer start/stop, rigged turns and native source preset cues are source
        # clock fields. Keyframe envelopes and score page windows use output time;
        # ISF transition windows are excerpt-relative (output zero).
        path_set = set(path)
        clock_kind = result.get("clock", inherited_clock)
        if not isinstance(clock_kind, str):
            clock_kind = inherited_clock
        if ("facing_keys" in path_set or "variant_keys" in path_set
                or "bones" in path_set or "parts" in path_set):
            domain = "source"
        elif "pages" in path_set or "layer_animations" in path_set or "transition" in path_set or "keys" in path_set:
            domain = "output"
        elif "layers" in path_set and "keys" not in path_set:
            domain = "source"
        else:
            domain = inherited_domain
        if "keyframes" in path_set and clock_kind in {"source_seconds", "output_seconds", "source_beat", "beat"}:
            if _explicit(result.get("at")):
                if clock_kind in {"source_seconds", "output_seconds"}:
                    domain = "source" if clock_kind == "source_seconds" else "output"
                    result["at"] = float(timing.position(result["at"], domain=domain))
                else:
                    result["at"] = float(timing.beat_value(result["at"], domain="source", position=True))
                changed = True
        if "at_source_seconds" in value:
            domain = "source"
        if "at_output_seconds" in value:
            domain = "output"
        # Only the known time fields use this unit syntax; preserve ordinary
        # effect values and arbitrary data. Position values are resolved first.
        for key in _SOURCE_POSITIONS | _OUTPUT_POSITIONS | ({"time"} if "keys" in path_set or
                      "facing_keys" in path_set or "variant_keys" in path_set else set()):
            if _explicit(result.get(key)):
                result[key] = float(timing.position(result[key], domain=domain))
                changed = True
        start = next((result[k] for k in ("at_source_seconds", "at_output_seconds", "start_seconds", "time")
                      if k in result and type(result[k]) in (int, float)), None)
        for key in _NATIVE_BEAT_POSITIONS:
            if _explicit(result.get(key)):
                result[key] = float(timing.beat_value(result[key], domain="source", position=True))
                changed = True
        for key, item in list(result.items()):
            if _explicit(item) and key in _NATIVE_BEAT_SPANS:
                anchor = start
                if "start_beat" in result and type(result["start_beat"]) in (int, float):
                    anchor = timing.seconds_at_beat(result["start_beat"], domain="source")
                result[key] = float(timing.beat_value(item, start=anchor, domain="source"))
                changed = True
            elif _explicit(item) and key == "duration_pips" and "visualiser_routing" in path_set:
                result[key] = float(timing.beat_value(item, start=start, domain="source") * PIPS_PER_BEAT)
                changed = True
            elif (_explicit(item) and key in {"duration_frames", "lifetime_frames", "travel_frames"}
                  and "word_indicator" in path_set and "at" not in item):
                # Native word/cue/particle events occur at different tempos.
                # Their consumer resolves at each event, not at project load.
                unit_value(item)
                continue
            elif _explicit(item) and key in _SECOND_DURATIONS | _FRAME_DURATIONS | (
                    {"duration"} if "facing_keys" in path_set else set()):
                if key in _FRAME_DURATIONS:
                    result[key] = timing.frames(item, start=start, domain=domain)
                else:
                    result[key] = float(timing.duration(item, start=start, domain=domain))
                changed = True
            elif isinstance(item, (dict, list)):
                result[key] = walk(item, (*path, key), domain, clock_kind)
        return result

    result = dict(authored)
    for key in _AUTHORING_ROOTS:
        if key not in authored:
            continue
        value = authored[key]
        if key == "rastermoves_lod_blend_frames" and _explicit(value):
            result[key] = timing.frames(value)
            changed = True
        else:
            result[key] = walk(value, (key,))
    return deepcopy(result) if changed else authored


def resolve_event_frames(project, value, frame, *, minimum=0, maximum, backwards=False):
    """Fixed legacy frames or explicit span resolved at each encoded event.

    Rebuild from the same project clock and actual FPS so virtual high-rate
    compositors do not reinterpret a musical span as the old frame count.
    """
    from .io import integer
    if not isinstance(value, dict):
        return integer(value, "authored frame duration", minimum=minimum, maximum=maximum)
    resolver = MusicalTiming(project.clock, project.fps,
                             Fraction(project.start_sample, project.sample_rate),
                             Fraction(project.end_sample, project.sample_rate))
    result = resolver.frames(value, start=Fraction(frame, project.fps), backwards=backwards)
    return integer(result, "resolved authored frame duration", minimum=minimum, maximum=maximum)


def validate_event_span(value, *, minimum=0, maximum):
    """Validate native event span shape before sampling; returns history bound."""
    from .io import integer
    if not isinstance(value, dict):
        return integer(value, "authored frame duration", minimum=minimum, maximum=maximum)
    unit, amount = unit_value(value)
    if amount < 0 or minimum > 0 and amount == 0:
        raise ValueError("Authored event duration must be nonnegative or positive as required")
    # Resolve actual duration and enforce this same existing encoded-frame
    # budget at each birth/trigger. The bounded lookback cannot overrun.
    return maximum if amount else 0
