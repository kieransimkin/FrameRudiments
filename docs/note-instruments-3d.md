# 3D MIDI instruments

The `keyboard-3d` and `guitar-3d` note layers share the same pinned
[NoteTimeline](note-suite.md) as the stave, tab and [walk-through score](note-spatial-score.md).
Use a saved performance or an aligned StemLab MIDI export. The existing project audio remains the soundtrack;
these views never open an input device or start a second clock.

```json
{
  "id": "piano", "type": "notes", "view": "keyboard-3d",
  "file": {"path": "notes.json", "sha256": "<TIMELINE_SHA>"},
  "bounds": [0, 0, 1920, 1080], "note_range": [36, 81], "tracks": [1, 2],
  "instrument": {"camera": "orbit", "orbit_degrees": 18, "orbit_seconds": 12}
}
```

White and black keys use the existing piano key geometry. Pressed keys move
down and light up; a note still sounding after physical release gets a dimmer
colour, with the key back at rest. Overlapping voices on the same key select
the highest velocity for colour. Choose a narrower pitch range for a close-up.
The default range is MIDI keys 21–108.

```json
{
  "id": "guitar", "type": "notes", "view": "guitar-3d",
  "file": {"path": "notes.json", "sha256": "<TIMELINE_SHA>"},
  "bounds": [0, 0, 1920, 1080], "tracks": [5],
  "instrument": {
    "camera": "fixed",
    "fingering": {"tuning": [64, 59, 55, 50, 45, 40], "capo": 0, "fret_count": 12}
  }
}
```

Guitar highlights the actual string and fret of an authored mapping, including
open strings. Supply `notes_sha256` and `positions` inside `instrument.fingering`
to reuse the [manual guitar mapping](midi-generated-score.md#automatic-and-manual-views).
With no explicit positions, the same bounded suggestion engine as `midi-tab`
uses the tuning, capo, fret count and optional `max_fret_span`. The overlay
labels this as **suggested**: it represents a string/fret arrangement, not a
claim about the player's actual fingering. Select the guitar part, not an
entire multi-instrument mix. Incompatible mappings fail rather than invent
positions. Markers last through the sounding interval. No virtual hands,
fret buzz, string vibration or inferred techniques are rendered.

Both views have a fixed view and a periodic orbit. `yaw_degrees` and
`pitch_degrees` set the camera pose; on an orbit, `orbit_degrees` sets its
amplitude and `orbit_seconds` sets its period. Anchored geometry is projected
through the same perspective and per-pixel depth math as the spatial score.
Labels require the usual project font; use `labels: false` for an unlabelled
layer. High-resolution CPU renders can be costly, especially with temporal
supersampling. Smaller layer bounds or lower vector spatial scale are available
for preview or when the depth buffer exceeds the limit.

## CI examples

```sh
python integration/qualify_instrument_views.py --output instrument-proof
```

Set `FRAMERUDIMENTS_TEST_FONT` as for the other note qualifiers. Both
four-second clips render the same original authored MIDI and synthetic
audio; the piano and the guitar select different parts. The gallery checks
the exact keyboard chord and guitar pitch/string/fret at a known frame,
out-of-order seek parity, and 240 decoded 60 fps frames per clip.
