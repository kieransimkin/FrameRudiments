# Vocal, rhythm and keyboard practice views

Three additional native `type: "notes"` views use the existing pinned
[NoteTimeline](note-visualisers.md), audio programme and layer compositor. They
show where a note belongs and when to play or sing it, without changing the
clock. They do not import game charts, run a microphone, award scores, pause
for the right note, or infer lyrics, fingers or guitar arrangements.

[CI-generated note gallery](https://kieransimkin.github.io/FrameRudiments/note-suite/)
· [Design references](note-visualiser-research.md#singing-and-practice-views-december-2026)

## Vocal guide: pitch bars, syllables and a comparison take

```json
{
  "id": "voice", "type": "notes", "view": "vocal-guide",
  "file": {"path": "lead-notes.json", "sha256": "<LEAD_SHA>"},
  "bounds": [0, 0, 1920, 1080], "tracks": [3], "note_range": [55, 84],
  "history_seconds": 1, "lookahead_seconds": 3,
  "vocal": {
    "notes_sha256": "<LEAD_SHA>",
    "syllables": [{"note_index": 0, "text": "Sing", "accent": true}],
    "performance": {"path": "second-take.json", "sha256": "<TAKE_SHA>"}
  }
}
```

Horizontal position is time and each pitch row is one MIDI semitone, higher
notes higher on screen. The target bar lasts from note-on to sounding end.
Optional syllables attach to **canonical note occurrence indices** (zero-based
in the sorted timeline), not pitches or guessed lyric timestamps. An accent
is a gold target, not a higher score. Words are displayed in a separate timing
row with the current syllable held beneath it. On dense passages the timing
row trims text to fit; the current readout remains available. Omit `syllables`
and `notes_sha256` for a plain pitch guide.

The optional comparison take uses the same note-timeline format and must match
the source audio hash, sample range, sample rate and repeats. It is overlaid
only up to the current playhead; a trace is never drawn for future performance.
The ordinary track/channel filters select **target** notes; the take is a
separate input and shares the configured `note_range`. Trim/filter it before
export if it contains extra parts. The vertical scale includes both inputs'
selected pitches and stays fixed throughout. `performance_colour` changes
the trace colour. This is a discrete saved-note overlay, not a real-time
microphone pitch trace, a pitch-bend plot or automatic vocal transcription.

## Rhythm receptors: directional arrows and holds

```json
{
  "id": "rhythm", "type": "notes", "view": "rhythm-receptors",
  "file": {"path": "rhythm-notes.json", "sha256": "<SHA>"},
  "bounds": [0, 0, 1920, 1080], "tracks": [5], "lookahead_seconds": 2,
  "rhythm": {
    "scroll": "up", "flash_seconds": 0.12,
    "lanes": [
      {"direction": "left", "keys": [60], "label": "Left"},
      {"direction": "down", "keys": [62]},
      {"direction": "up", "keys": [64]},
      {"direction": "right", "keys": [67, 69]}
    ]
  }
}
```

Two to eight lanes; every selected source pitch has exactly one authored lane.
Each lane accepts `keys`, `direction` (`left`, `down`, `up`, `right`), optional
`label` and CSS `colour`. Glyph direction is independent of `scroll`
(`up` towards the top, or `down` towards the bottom). Receptors flash on
source note-on, including zero-duration taps. Holds end at physical key-up,
not MIDI pedal release. Simultaneous onsets light all corresponding lanes.
Adjusting lookahead changes scroll speed, never note timing. Subdivision guides
are fractions of the visible time window, not a replacement for the beat grid.

## Keyboard practice: explicit hands and finger prompts

```json
{
  "id": "keys", "type": "notes", "view": "keyboard-practice",
  "file": {"path": "piano-notes.json", "sha256": "<SHA>"},
  "bounds": [0, 0, 1920, 1080], "tracks": [1, 2], "note_range": [36, 84],
  "practice": {
    "notes_sha256": "<SHA>",
    "parts": [{"hand": "left", "tracks": [1]}, {"hand": "right", "tracks": [2]}],
    "fingers": [{"note_index": 0, "finger": 5}, {"note_index": 1, "finger": 1}]
  }
}
```

One or two hands, with disjoint explicit track assignments and optional CSS
`colour`. For one-hand practice, select just that hand's tracks. For a MIDI
file with both hands on one track, split the take before import rather than
guess from a pitch boundary. Optional numbered fingers (1 thumb to 5 little
finger) follow each authored occurrence. They appear on upcoming blocks and
pressed keys when there is room. A sustained tail can outlive the pressed-key
prompt. Omit `fingers` and `notes_sha256` to show hand colours only.

All three views default to labels and use the pinned project font. Set
`labels: false` for graphics only. Edit or reorder the target take and its
finger and lyric mappings must be rebound against the new SHA.

## Reproduce the gallery

Use a qualified FFmpeg/FFprobe installation and set
`FRAMERUDIMENTS_TEST_FONT` to a pinned font available on your machine, then run:

```sh
python integration/qualify_note_suite.py --output note-suite-proof
```

The CI gallery contains original, silent four-second MIDI fixtures, not audio
from any reference game or lesson. The compared take is deliberately authored
late and briefly off-pitch, not a recorded singer. The qualifier exports and
fully decodes each clip at 60 fps, checks frame hashes and counts, compares
cached and uncached native pixels on seeks, and verifies that staging the
second take preserves the final decoded video. It does not test controller or
microphone latency.
