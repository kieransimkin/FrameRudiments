"""Inspect MIDI support, explicitly list inputs, or validate a device-free take."""
import argparse
import json
from pathlib import Path

from .io import read_json, sha256
from .midi_notes import import_midi_notes
from .note_view_dispatch import SETTINGS

from .effect_graph import EffectGraph
from .midi_control_take_m15 import MIDIControlTake
from .midi_controls_m15 import capabilities
from .midi_protocol_m15 import APIS, input_ports
from .project import Project


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('inspect')
    ports = commands.add_parser('ports')
    ports.add_argument('--api', choices=APIS, required=True)
    validate = commands.add_parser('validate')
    validate.add_argument('project')
    controls = commands.add_parser('import-controls', help='Convert saved SMF CC/pitch-bend to a finite MIDI take')
    controls.add_argument('project')
    controls.add_argument('midi')
    controls.add_argument('--bindings', required=True, help='JSON list of the existing MIDI binding objects')
    control_clock = controls.add_mutually_exclusive_group(required=True)
    control_clock.add_argument('--offset-seconds', type=float, help='Align tick zero in output seconds using SMF tempo')
    control_clock.add_argument('--offset-beats', type=float, help='Align tick zero in beats from the programme start')
    control_clock.add_argument('--cue-markers', action='store_true', help='Match FR: MIDI markers to pinned cue names')
    control_clock.add_argument('--score-cue-markers', action='store_true', help='Match FR: markers to resolved visual cues')
    holds = controls.add_mutually_exclusive_group(required=True)
    holds.add_argument('--lease-frames', type=int, help='Hold for encoded frames, then immediately return')
    holds.add_argument('--lease-beats', type=float, help='Hold for continuous project beats')
    controls.add_argument('--release-beats', type=float, help='Smooth return in project beats, requires --lease-beats')
    controls.add_argument('--output', required=True)
    notes = commands.add_parser('import-notes', help='Normalize SMF 0/1 notes without opening a device')
    notes.add_argument('project')
    notes.add_argument('midi')
    notes.add_argument('--output', required=True)
    notes.add_argument('--offset-seconds', type=float, required=True)
    score = commands.add_parser('generate-score', help='Generate a stave and suggested guitar tab from timed MIDI')
    score.add_argument('project')
    score.add_argument('midi', help='StemLab transcription.mid or another synchronized SMF 0/1')
    score.add_argument('--output', required=True)
    score.add_argument('--view', choices=('both', 'stave', 'tab'), default='both')
    score.add_argument('--offset-seconds', type=float)
    score.add_argument('--stemlab-report', help='Optional StemLab report.json; verifies the source master and export')
    score.add_argument('--track', type=int, action='append', help='Filter both views by original SMF track index')
    score.add_argument('--tab-track', type=int, action='append', help='Override the track selection for guitar tab')
    score.add_argument('--tuning', type=int, nargs='+', metavar='MIDI_KEY', help='Open strings, string 1 first')
    score.add_argument('--capo', type=int, default=0)
    score.add_argument('--fret-count', type=int, default=24)
    score.add_argument('--max-fret-span', type=int, default=5)
    score.add_argument('--clef', choices=('grand', 'treble', 'bass'), default='grand')
    score.add_argument('--spelling', choices=('sharps', 'flats'), default='sharps')
    note_check = commands.add_parser('validate-notes')
    note_check.add_argument('project')
    args = parser.parse_args(argv)
    if args.command == 'ports':
        result = input_ports(args.api)
    elif args.command == 'import-controls':
        from .midi_control_import import import_midi_controls

        project = Project.load(args.project)
        path = Path(args.midi).resolve()
        take = import_midi_controls(
            project, {'path': str(path), 'sha256': sha256(path)},
            bindings=read_json(args.bindings), offset_seconds=args.offset_seconds, offset_beats=args.offset_beats,
            lease_frames=args.lease_frames, lease_beats=args.lease_beats, release_beats=args.release_beats,
            cue_markers=args.cue_markers, score_cue_markers=args.score_cue_markers,
        )
        result = {'status': 'imported', 'file': take.write(args.output), 'take': take.evidence,
                  'replay_device_activity': False}
    elif args.command == 'import-notes':
        project = Project.load(args.project)
        path = Path(args.midi).resolve()
        take = import_midi_notes(project, {'path': str(path), 'sha256': sha256(path)},
                                 offset_seconds=args.offset_seconds)
        result = {'status': 'imported', 'file': take.write(args.output), 'notes': take.evidence,
                  'replay_device_activity': False}
    elif args.command == 'generate-score':
        from .note_project_import import generate_midi_views

        result = generate_midi_views(
            args.project, args.midi, args.output, view=args.view, offset_seconds=args.offset_seconds,
            tracks=args.track, tab_tracks=args.tab_track, tuning=args.tuning, capo=args.capo,
            fret_count=args.fret_count, max_fret_span=args.max_fret_span, clef=args.clef,
            spelling=args.spelling, stemlab_report=args.stemlab_report,
        )
    elif args.command == 'validate-notes':
        from .compositor import Compositor
        project = Project.load(args.project)
        project.verify_inputs()
        compositor = Compositor(project)
        try:
            rows = [layer.evidence for layer in compositor.layers if hasattr(layer, 'timeline')]
            if not rows:
                parser.error('Project needs at least one type notes layer')
            result = {'status': 'validated', 'note_layers': rows, 'replay_device_activity': False}
            project.verify_inputs()
        finally:
            compositor.close()
    elif args.command == 'validate':
        project = Project.load(args.project)
        project.verify_inputs()
        if project.midi_control_take_ref is None:
            parser.error('Project needs a hash-pinned midi_control_take')
        take = MIDIControlTake.load(project.midi_control_take_ref, project, EffectGraph(project.effect_graph_spec))
        result = {'status': 'validated', 'take': take.evidence, 'replay_device_activity': False}
        project.verify_inputs()
    else:
        result = capabilities()
        result['note_visualisers'] = {'schema': 'framerudiments.note-timeline.v1',
            'views': ['piano-roll (falling or causal rising)', 'note-highway (explicit lanes)', *SETTINGS],
            'capture': 'MIDINoteCapture; same qualified MIDI input ownership',
            'messages': ['note-on/off', 'velocity-zero off', 'CC64 sustain', 'CC120/123 panic/release'],
            'smf': 'Optional notes extra; type 0/1, PPQN and native tempo map',
            'replay_devices': False}
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
