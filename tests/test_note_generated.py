"""Time-synced MIDI to staff and suggested tab, retaining reviewed authoring."""

from contextlib import closing
from copy import deepcopy
import json

import mido
import pytest

from framerudiments import Compositor, Project
from framerudiments.midi_m15_cli import main
from framerudiments.note_generated import infer_positions
from framerudiments.note_project_import import generate_midi_views
from framerudiments.note_timeline import Note
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


def midi_export(path):
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    control = midi.add_track()
    control.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    control.append(mido.MetaMessage("set_tempo", tempo=1000000, time=480))
    notes = midi.add_track("Guitar")
    notes.append(mido.Message("note_on", note=60, velocity=80, time=480))
    notes.append(mido.Message("note_off", note=60, time=240))
    notes.append(mido.Message("note_on", note=61, velocity=90, time=0))
    notes.append(mido.Message("note_off", note=61, time=240))
    midi.save(path)


def test_cli_reads_report_and_tempo_map_into_matching_stave_and_tab(named, capsys):
    data = deepcopy(named.data)
    data["audio"]["repeats"] = 1
    path = named.base / "base.json"
    path.write_text(json.dumps(data))
    folder = named.base / "basic_pitch" / "01-source-master"
    folder.mkdir(parents=True)
    midi = folder / "transcription.mid"
    midi_export(midi)
    report = named.base / "report.json"
    report.write_text(
        json.dumps(
            dict(
                schema="stemlab.midi-analysis.v1",
                source_sha256=data["audio"]["source"]["sha256"],
                analyses=[dict(status="completed", files={"midi": midi.relative_to(named.base).as_posix()})],
            )
        )
    )
    output = named.base / "generated.json"
    assert (
        main(
            ["generate-score", str(path), str(midi), "--output", str(output), "--stemlab-report", str(report)]
        )
        == 0
    )
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["offset_seconds"] == -0.5 and receipt["stemlab_report_sha256"]
    rendered = Project.load(output)
    with closing(Compositor(rendered, layer_cache=False)) as c:
        first = c.frame(0)[0].tobytes()
        assert c.frame_reports()["midi-stave"]["keys_on_stave"] == [60]
        strings = c.frame_reports()["midi-tab"]["sounding_positions"]
        assert strings and c.frame_reports()["midi-tab"]["fingering_inferred"]
        c.frame(30)
        assert c.frame_reports()["midi-stave"]["keys_on_stave"] == [61]
        assert c.frame(0)[0].tobytes() == first
    assert json.loads(path.read_text())["layers"] == []
    with pytest.raises(FileExistsError):
        generate_midi_views(path, midi, output)


def test_stemlab_wrong_master_rejected_before_writes(named):
    path = named.base / "base.json"
    path.write_text(json.dumps(named.data))
    midi = named.base / "transcription.mid"
    midi_export(midi)
    report = named.base / "report.json"
    report.write_text(json.dumps(dict(schema="stemlab.midi-analysis.v1", source_sha256="0" * 64)))
    output = named.base / "generated.json"
    with pytest.raises(ValueError, match="exact master"):
        generate_midi_views(path, midi, output, stemlab_report=report, offset_seconds=0)
    assert not output.exists() and not output.with_suffix(".midi-notes.json").exists()


def test_tab_uses_distinct_strings_for_chords_and_holds():
    def n(key, start, end):
        return Note(key, 1, 96, 0, start, end, end)

    notes = [(0, n(40, 0.0, 0.5)), (1, n(64, 0.0, 1.0)), (2, n(64, 0.25, 0.75))]
    tuning = [64, 59, 55, 50, 45, 40]
    result = infer_positions(notes, tuning, 0, 24, 5)
    assert len({a["string"] for a in result.values()}) == 3
    for index, note in notes:
        a = result[index]
        assert tuning[a["string"] - 1] + a["fret"] == note.key
    with pytest.raises(ValueError, match="No tablature assignment"):
        infer_positions([(1, n(64, 0, 1)), (2, n(64, 0.5, 1))], [64], 0, 4, 5)
    with pytest.raises(ValueError, match="no string/fret"):
        infer_positions([(0, n(12, 0, 1))], tuning, 0, 24, 5)


def test_manual_tab_override_remains_exact(named):
    pin = write_notes(named, [interval(key=64)])
    explicit = dict(
        notes_sha256=pin["sha256"], tuning=[64, 59], positions=[dict(note_index=0, string=2, fret=5)]
    )
    for view in ("tablature", "midi-tab"):
        with closing(Compositor(project_with(named, pin, view, fretboard=explicit))) as c:
            c.frame(20)
            report = c.frame_reports()["notes"]
            assert not report["fingering_inferred"]
            assert report["sounding_positions"] == [{"string": 2, "fret": 5}]


@pytest.mark.parametrize("clef", ["treble", "bass", "grand"])
def test_stave_pitch_placement_and_exact_duration(named, clef):
    pin = write_notes(named, [interval(key=49), interval(key=61)])
    project = project_with(named, pin, "midi-stave", stave=dict(clef=clef, spelling="flats"))
    with closing(Compositor(project, layer_cache=False)) as c:
        assert c.frame(14)[0].tobytes() != c.frame(15)[0].tobytes()
        assert c.frame_reports()["notes"]["keys_on_stave"] == [49, 61]
        c.frame(45)
        assert c.frame_reports()["notes"]["keys_on_stave"] == []


def test_excerpt_discards_preroll_notes_but_keeps_pedal_sound(named):
    from hashlib import sha256
    from framerudiments.midi_notes import import_midi_notes

    path = named.base / "preroll.mid"
    midi = mido.MidiFile(type=0, ticks_per_beat=480)
    notes = midi.add_track()
    notes.append(mido.Message("note_on", note=62, velocity=80, time=0))
    notes.append(mido.Message("note_off", note=62, time=100))
    notes.append(mido.Message("control_change", control=64, value=127, time=100))
    notes.append(mido.Message("note_on", note=64, velocity=80, time=100))
    notes.append(mido.Message("note_off", note=64, time=100))
    notes.append(mido.Message("control_change", control=64, value=0, time=176))
    midi.save(path)
    take = import_midi_notes(
        named, {"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest()}, offset_seconds=-0.5
    )
    assert {n.key for n in take.notes} == {64}
    assert take.notes[0].start_seconds == take.notes[0].release_seconds == 0
    assert take.notes[0].end_seconds == pytest.approx(0.1)
    assert take.data["provenance"]["notes_ended_before_programme"] == 1


def test_stemlab_manifest_prevents_replaced_transcription(named):
    from hashlib import sha256

    path = named.base / "base.json"
    path.write_text(json.dumps(named.data))
    midi = named.base / "transcription.mid"
    midi_export(midi)
    report = named.base / "report.json"
    report.write_text(
        json.dumps(
            dict(
                schema="stemlab.midi-analysis.v1",
                source_sha256=named.audio_ref["sha256"],
                analyses=[dict(status="completed", files={"midi": midi.name})],
            )
        )
    )
    (named.base / "manifest.json").write_text(
        json.dumps(
            dict(
                files=[
                    dict(path=p.name, sha256=sha256(p.read_bytes()).hexdigest(), bytes=p.stat().st_size)
                    for p in (midi, report)
                ]
            )
        )
    )
    out = named.base / "staff.json"
    generate_midi_views(path, midi, out, view="stave", offset_seconds=-0.5, stemlab_report=report)
    with midi.open("ab") as handle:
        handle.write(b"modified")
    with pytest.raises(ValueError, match="manifest does not match transcription"):
        generate_midi_views(
            path, midi, named.base / "bad.json", view="stave", offset_seconds=-0.5, stemlab_report=report
        )
