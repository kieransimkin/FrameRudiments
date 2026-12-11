"""MIDI numeric mappings and finite takes; no native MIDI import on replay."""
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from math import floor

from .control_take_m15 import FiniteControlTake, MAX_TAKE_BYTES, Binding, numeric_bindings_for
from .io import fields, integer, number

SCHEMA = 'framerudiments.midi-control-take.v1'
BEAT_EPSILON = 1e-9


def first_frame_at_beat(project, target):
    """Lower bound on the continuous beat of encoded samples, including repeats."""
    lo, hi = 0, project.frame_count
    while lo < hi:
        mid = (lo + hi) // 2
        if project.continuous_beat(mid) + BEAT_EPSILON < target:
            lo = mid + 1
        else:
            hi = mid
    return lo


def midi_lease(project, *, lease_frames=None, lease_beats=None, release_beats=None):
    if (lease_frames is None) == (lease_beats is None):
        raise ValueError("Specify exactly one MIDI hold: frames or beats")
    if lease_frames is not None:
        if release_beats is not None:
            raise ValueError("A beat-length release requires a beat-length hold")
        return {"lease_frames": integer(lease_frames, "MIDI source-frame lease",
                                        minimum=1, maximum=project.frame_count)}
    hold = number(lease_beats, "MIDI hold beats", minimum=0)
    if hold == 0:
        raise ValueError("MIDI hold beats must be positive")
    return {"lease_beats": hold,
            "release_beats": number(0 if release_beats is None else release_beats,
                                    "MIDI release beats", minimum=0)}



def control_key(kind, channel, controller=None):
    integer(channel, 'MIDI channel', minimum=1, maximum=16)
    if kind == 'cc':
        integer(controller, 'MIDI controller', maximum=119)
        return f'/midi/cc/{channel}/{controller}'
    if kind == 'pitchbend' and controller is None:
        return f'/midi/pitchbend/{channel}'
    raise ValueError('MIDI supports explicit CC 0..119 and pitchbend only')


@dataclass(frozen=True)
class MIDIBinding:
    native: Binding
    message: str
    channel: int
    controller: int | None
    minimum: int | float
    maximum: int | float

    @property
    def address(self):
        return self.native.address

    @property
    def target(self):
        return self.native.target

    def value(self, value):
        return self.native.value(value)

    def map_raw(self, raw):
        limit = 127 if self.message == 'cc' else 16383
        integer(raw, 'MIDI raw control value', maximum=limit)
        # Rational scaling gives exact integer endpoints and defined half-up
        # rounding, including negative ranges. Float targets stay native floats.
        mapped = Fraction(self.minimum) + Fraction(raw, limit) * (Fraction(self.maximum)-Fraction(self.minimum))
        if self.native.kind == 'integer':
            mapped = (2 * mapped.numerator + mapped.denominator) // (2 * mapped.denominator)
        else:
            mapped = float(mapped)
        return self.value(mapped)

    def document(self):
        result = {'message': self.message, 'channel': self.channel, 'node': self.native.node,
                  'property': self.native.property, 'minimum': self.minimum, 'maximum': self.maximum}
        if self.controller is not None:
            result['controller'] = self.controller
        return result


def bindings_for(project, graph, rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise ValueError('MIDI needs 1 to 64 explicit bindings')
    normal, configs = [], []
    for row in rows:
        allowed = {'message', 'channel', 'controller', 'node', 'property', 'minimum', 'maximum'}
        fields(row, allowed, 'MIDI binding')
        required = allowed if row.get('message') == 'cc' else allowed - {'controller'}
        if set(row) != required:
            raise ValueError('MIDI binding fields are incomplete or unsupported')
        key = control_key(row['message'], row['channel'], row.get('controller'))
        normal.append({'address': key, 'node': row['node'], 'property': row['property']})
        configs.append(row)
    admitted = numeric_bindings_for(project, graph, normal)
    result = []
    for native, row in zip(admitted, configs):
        for key in ('minimum', 'maximum'):
            number(row[key], f'MIDI mapping {key}', minimum=native.lower, maximum=native.upper)
            if native.kind == 'integer' and type(row[key]) is not int:
                raise ValueError('MIDI integer target mapping endpoints must be integers')
        result.append(MIDIBinding(native, row['message'], row['channel'], row.get('controller'),
                                  row['minimum'], row['maximum']))
    return tuple(result)


class MIDIControlTake(FiniteControlTake):
    schema = SCHEMA
    protocol = 'MIDI'
    event_key = 'control'
    closed_key = 'input_closed'
    active_key = 'active_controls'
    expired_key = 'expired_controls'
    extra_event_fields = {'raw'}
    make_bindings = staticmethod(bindings_for)

    def __init__(self, document, project, graph):
        self._project, self._graph = project, graph
        super().__init__(document, project, graph)
        capture = document["capture"]
        kind = capture.get("kind")
        if kind in ("standard_midi_cue_markers", "standard_midi_score_markers"):
            cue_file = project.data.get("cues")
            if not cue_file or project.ref(cue_file)["sha256"] != capture.get("cue_sha256"):
                raise ValueError("Cue-aligned MIDI take needs its original cue pin; re-import after cue edits")
        if kind == "standard_midi_score_markers":
            from .midi_cue_alignment import validate_score_marker_timing

            validate_score_marker_timing(project, capture)

    def _lease_keys(self, document):
        if "lease_beats" in document or "release_beats" in document:
            return {"lease_beats", "release_beats"}
        return super()._lease_keys(document)

    def _configure_lease(self, document, project):
        self.beat_lease = "lease_beats" in document
        if self.beat_lease:
            release = number(document["release_beats"], "MIDI release beats", minimum=0)
            lease = midi_lease(project, lease_beats=document["lease_beats"], release_beats=release)
            self.lease_beats, self.release_beats = lease["lease_beats"], lease["release_beats"]
        else:
            super()._configure_lease(document, project)

    def _lease_report(self):
        if self.beat_lease:
            return {"lease_beats": self.lease_beats, "release_beats": self.release_beats}
        return super()._lease_report()

    def _event_boundaries(self, frame):
        if not self.beat_lease:
            return super()._event_boundaries(frame)
        beat = self._project.continuous_beat(frame)
        onset = first_frame_at_beat(self._project, beat + self.lease_beats)
        end = first_frame_at_beat(self._project, beat + self.lease_beats + self.release_beats)
        return (frame, min(self.frame_count - 1, onset), min(self.frame_count - 1, end))

    def beat_overlay(self, frame, beat, graph, base_values):
        """Apply the last event for each address over the current native/score values."""
        integer(frame, "MIDI playback frame", maximum=self.frame_count - 1)
        values, active, expired, weights = {}, [], [], {}
        for binding in self.bindings:
            address = binding.address
            index = bisect_right(self._indices[address], frame) - 1
            if index < 0:
                continue
            at, value = self._events[address][index]
            age = beat - self._project.continuous_beat(at)
            beyond = age - self.lease_beats
            if beyond <= BEAT_EPSILON:
                weight = 1.0
            elif not self.release_beats or beyond >= self.release_beats - BEAT_EPSILON:
                expired.append(address)
                continue
            else:
                remaining = 1 - beyond / self.release_beats
                weight = remaining * remaining * (3 - 2 * remaining)
                base = (base_values[binding.target] if binding.target in base_values
                        else graph.base_control_value(*binding.target))
                value = base + (value - base) * weight
                if binding.native.kind == "integer":
                    value = floor(value + 0.5)
            values[binding.target] = binding.value(value)
            active.append(address)
            weights[address] = weight
        return values, {
            "encoded_frame": frame, self.active_key: active, self.expired_key: expired,
            "control_weights": weights, "expiry_policy": "smooth_release_to_live_native_base",
            **self._lease_report(),
        }

    def values_at(self, frame):
        if self.beat_lease:
            return self.beat_overlay(frame, self._project.continuous_beat(frame), self._graph, {})[0]
        return super().values_at(frame)

    def report_at(self, frame):
        if self.beat_lease:
            return self.beat_overlay(frame, self._project.continuous_beat(frame), self._graph, {})[1]
        return super().report_at(frame)

    def validate_event(self, row, binding):
        if binding.map_raw(row['raw']) != row['value']:
            raise ValueError('MIDI raw value does not reproduce the mapped native value')


def prepare_take_reference(project, value):
    fields(value, {'path', 'sha256'}, 'MIDI take reference')
    if set(value) != {'path', 'sha256'} or 'effect_graph' not in project.data:
        raise ValueError('midi_control_take needs effect_graph and a complete file pin')
    if (project.base / value['path']).stat().st_size > MAX_TAKE_BYTES:
        raise ValueError('MIDI take exceeds its byte budget')
    return project.ref(value)


class RecordedMIDIControls:
    def __init__(self, project, graph, native):
        original = getattr(project, '_midi_control_source_project', project)
        self.take = MIDIControlTake.load(project.midi_control_take_ref, original, graph)
        self.native = native
        self.factor = getattr(project, '_time_sampling_factor', 1)
        self.last_report = None

    def __getattr__(self, name):
        return getattr(self.native, name)

    def values(self, context, graph):
        encoded = context.frame // self.factor
        result = self.native.values(context, graph)
        if self.take.beat_lease:
            overlay, self.last_report = self.take.beat_overlay(encoded, context.beat, graph, result)
            result.update(overlay)
        else:
            result.update(self.take.values_at(encoded))
            self.last_report = self.take.report_at(encoded)
        return result

    @property
    def midi_evidence(self):
        return {**self.take.evidence, 'last_used': deepcopy(self.last_report),
                'native_subframes_per_encoded_frame': self.factor,
                'replay_device_activity': False}
