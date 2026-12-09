# Generate a stave and guitar tab from StemLab MIDI

Use the unmodified `transcription.mid` emitted by
[StemLab's MIDI analysis](https://github.com/kieransimkin/stemlab/blob/v1.15.1/docs/midi.md),
or another time-aligned Standard MIDI File. No model, live MIDI port or
separate audio playback runs in FrameRudiments.

```sh
python -m pip install 'framerudiments[notes]'
framerudiments-midi generate-score song.json midi/01-guitar/transcription.mid \
  --stemlab-report midi/report.json --output song-score.json
framerudiments render song-score.json --output score-render
```

The generated project goes beside the source project so relative media paths
remain valid. Use a new name; neither the source project nor the MIDI file is
touched. It retains the project soundtrack and adds paired stave and tab
layers plus a hash-pinned note timeline. It requires the project's pinned font.
`--stemlab-report` is optional and checks the master audio hash and a completed
report entry matching the chosen MIDI path. If StemLab’s manifest is present,
its byte counts and checksums must also match. This does not certify transcription
accuracy or verify stem latency. The actual MIDI input bytes are separately
hashed and its fingerprint is stored in the resulting timeline.

By default MIDI time zero is source audio time zero, including a project
excerpt with a nonzero start sample. Notes that finish before the excerpt are
discarded instead of turning into false taps; notes still sounding across the
cut remain visible. An explicit `--offset-seconds` replaces the default
output-time offset for an already trimmed or deliberately shifted MIDI file.
Audio repeats require an explicit alignment and a MIDI file covering the whole
repeated programme, not a loop guessed by the tool. The MIDI tempo map decodes
event times; no notes are moved to the nearest beat, and a MIDI file's internal
tempo is not treated as a measurement of the song's beat grid.

## Automatic and manual views

| View | Automatic default | Manual route |
| --- | --- | --- |
| Stave | `midi-stave`: treble, bass or grand staff; chromatic spelling, ledger lines and duration tails; playhead follows the existing project clock. | Existing `score` displays reviewed engraved pages and authored note-to-glyph mappings. This remains the route for publication-quality notation, key and time signatures, rhythmic stems, ties and rests. |
| Guitar tab | `midi-tab`: standard tuning, configurable capo, fret count and maximum fret span; chooses distinct available strings for simultaneous notes and respects held notes. | Supply explicit `fretboard.positions` and `notes_sha256` on `midi-tab`, or use the existing `tablature` / `fretboard` layers. Authored positions override inference; they must match the declared pitch/tuning. |

The generated stave is a pitch-and-time visualisation, not quantised sheet
music or a notation-file export. The generated tab suggests **string and fret**
positions rather than guessing which fingers, bends or other techniques the
musician actually used. Alternatives are searched within bounded budgets; the
search does not claim to find every playable arrangement. If the selected
track is too dense or outside the declared tuning, the tool rejects it rather
than inventing frets or dropping note events. Transcribed instruments can be
separated with `--track` and `--tab-track` (original zero-based SMF track index,
repeatable). Standard General MIDI percussion channel 10 is excluded by the
command. Use `--view stave` for arbitrary polyphony with no guitar tab, or
`--view tab` for tab only. Use `--clef treble`, `--spelling flats`, or for bass
`--tuning 43 38 33 28` (highest string first) as appropriate.

Both layers retain the NoteTimeline pin. Paint, bounds, lookahead and history
use the common note-layer fields. The [note gallery](https://kieransimkin.github.io/FrameRudiments/note-suite/)
uses one authored guitar MIDI track to demonstrate automatic paired output
without a model download. This does not imply any particular StemLab model can
accurately transcribe a given real performance.
