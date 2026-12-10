"""Normalize a saved Standard MIDI performance into the existing finite take."""
from fractions import Fraction
from math import ceil

from .control_take_m15 import MAX_EVENTS, source_identity
from .effect_graph import EffectGraph
from .io import integer, number
from .midi_control_take_m15 import MIDIControlTake, bindings_for, control_key
from .midi_cue_alignment import CueAlignment
from .smf_timing import read_smf


def _beat_frame(project, target):
    """First encoded frame at or after a musical coordinate, or frame_count."""
    lo, hi = 0, project.frame_count
    while lo < hi:
        mid = (lo + hi) // 2
        # Beat maps use floating interpolation, including at exact repeat boundaries.
        if project.continuous_beat(mid) + 1e-9 < target:
            lo = mid + 1
        else:
            hi = mid
    return lo


def import_midi_controls(project, reference, *, bindings, lease_frames, offset_seconds=None,
                         offset_beats=None, cue_markers=False, score_cue_markers=False):
    """Compile device-free CC/pitchbend into the same take hardware uses.

    Seconds alignment follows the SMF conductor tempo. Beat alignment uses the
    SMF tick positions and the project's continuous source beat map instead.
    Existing native take semantics own replay and expiry in both modes.
    """
    if any(key in project.data for key in ("osc_control_take", "midi_control_take")):
        raise ValueError("Import a MIDI performance against a project without an attached finite take")
    if "effect_graph" not in project.data:
        raise ValueError("MIDI control import needs effect_graph")
    lease = integer(lease_frames, "MIDI source-frame lease", minimum=1, maximum=project.frame_count)
    if (type(cue_markers) is not bool or type(score_cue_markers) is not bool or
            sum((offset_seconds is not None, offset_beats is not None, cue_markers, score_cue_markers)) != 1):
        raise ValueError("Specify exactly one MIDI offset or alignment: seconds, beats, cue or score cue markers")
    beat_mode = offset_beats is not None
    midi = read_smf(project, reference)
    cue_map = (CueAlignment(project, midi, score=score_cue_markers)
               if cue_markers or score_cue_markers else None)
    if cue_map is not None:
        first_beat = project.continuous_beat(0)
        timing = cue_map.evidence
    elif beat_mode:
        offset = Fraction(str(number(offset_beats, "MIDI beat offset")))
        first_beat = project.continuous_beat(0)
        timing = {
            "output_offset_beats": float(offset),
            "programme_start_beat": first_beat,
            "alignment": "SMF quarter-note ticks on the continuous project beat grid; "
                         "first encoded frame at or after the target beat",
            "smf_tempo_policy": "validated but not used for beat placement",
        }
    else:
        offset = Fraction(str(number(offset_seconds, "MIDI output offset", minimum=-86400, maximum=86400)))
        timing = {
            "output_offset_seconds": float(offset),
            "alignment": "authored output seconds; first encoded frame not before event",
        }
    graph = EffectGraph(project.effect_graph_spec)
    admitted = bindings_for(project, graph, bindings)
    lookup = {binding.address: binding for binding in admitted}
    rows, mapped, outside, ignored = {}, 0, 0, 0
    for elapsed, tick, _track, message in midi.events:
        if message.type == "control_change" and message.control < 120:
            key = control_key("cc", message.channel + 1, message.control)
            raw = message.value
        elif message.type == "pitchwheel":
            key = control_key("pitchbend", message.channel + 1)
            raw = message.pitch + 8192
        else:
            ignored += 1
            continue
        binding = lookup.get(key)
        if binding is None:
            ignored += 1
            continue
        if cue_map is not None:
            if tick in cue_map.score_frames:
                frame = cue_map.score_frames[tick]
            else:
                target = float(cue_map.at(tick))
                frame = _beat_frame(project, target) if target + 1e-9 >= first_beat else -1
        elif beat_mode:
            relative_beat = Fraction(tick, midi.ppqn) + offset
            frame = (_beat_frame(project, first_beat + float(relative_beat))
                     if relative_beat >= 0 else -1)
        else:
            seconds = elapsed + offset
            frame = ceil(seconds * project.fps) if seconds >= 0 else -1
        if not 0 <= frame < project.frame_count:
            outside += 1
            continue
        pair = frame, key
        if len(rows) == MAX_EVENTS and pair not in rows:
            raise ValueError("SMF control take exceeds the finite take event budget")
        mapped += 1
        rows[pair] = dict(
            frame=frame, control=key, raw=raw, value=binding.map_raw(raw),
            source_seconds=project.source_time(frame), beat=project.continuous_beat(frame),
        )
    if not rows:
        raise ValueError("SMF contains no bound controls inside the encoded programme")
    project.verify_inputs()
    return MIDIControlTake({
        "schema": MIDIControlTake.schema,
        "source": source_identity(project),
        "bindings": [binding.document() for binding in admitted],
        "lease_frames": lease,
        "events": [rows[pair] for pair in sorted(rows)],
        "capture": {
            "kind": ("standard_midi_score_markers" if score_cue_markers else
                     "standard_midi_cue_markers" if cue_markers else "standard_midi_file"),
            "input_closed": True,
            "last_frame": project.frame_count - 1,
            "smf_sha256": midi.reference["sha256"],
            "smf_type": midi.midi_type,
            "parser": midi.parser,
            "ticks_per_quarter": midi.ppqn,
            "tempo_changes": midi.tempo_changes,
            **timing,
            "statistics": {
                "matched_messages": mapped,
                "replaced_same_frame_messages": mapped - len(rows),
                "outside_programme_messages": outside,
                "ignored_messages": ignored,
            },
        },
    }, project, graph)
