# Kinetic MIDI sculpture

`kinetic-instrument` puts a small bell, string or drum target in a real
depth-tested 3D scene for each selected bank/pitch pair. A marble approaches,
touches the target on the original MIDI onset, then bounces. The target
brightens on contact and decays independently. MIDI velocity affects marble
size and the strength of the response. There is no collision simulation or
frame-dependent state: given the same output timestamp, a seek, an ordinary
render and a chunk render reconstruct the same motion.

```json
{
  "id": "machine", "type": "notes", "view": "kinetic-instrument",
  "file": {"path": "notes.json", "sha256": "<NOTE_TIMELINE_SHA>"},
  "tracks": [1, 2, 3, 4], "bounds": [0, 0, 1920, 1080],
  "kinetic": {
    "camera": "orbit", "orbit_seconds": 12,
    "track_instruments": {"1": "strings", "4": "drums"},
    "travel_seconds": 0.48, "bounce_seconds": 0.32,
    "ring_seconds": 0.33, "arc_height": 1.13
  }
}
```

Use the same aligned MIDI as the [other note views](note-suite.md), including
StemLab extracts normalised with `framerudiments-midi import-notes`. The
project soundtrack stays unchanged; the renderer does not synthesize or
replace audio. The gallery demo has original synthetic audio prepared
explicitly from the fixture MIDI before rendering.

- `track_instruments` maps source SMF track indices to `bells`, `strings` or
  `drums`. Without a mapping, MIDI channel 10 uses drums and other channels
  use bells. This is a scene layout, not an instrument transcription.
- Travel starts before the note, but approach never triggers the target.
  Touch points are defined in 3D at the original onset, including chords,
  repeated pitches and zero-duration drum taps. A note between encoded frames
  still has its original fractional onset; its visual response is sampled
  by the normal video clock, not rounded to the nearest video frame.
- `ring_seconds` is the visual decay length, independent of MIDI note length
  and pedal state. Multiple events on one target retain separate marbles;
  the brightest currently ringing event determines the target brightness.
- The camera is either `fixed` or `orbit`. Only the orbit accepts
  `orbit_seconds` (3–60 seconds). Camera motion does not alter note timing.
- The depth backend also powers the [walk-through score](note-spatial-score.md)
  and [3D instruments](note-instruments-3d.md). No optional GPU or model
  is required. Choose a few tracks for legibility. The scene allows 1–64
  distinct targets and up to `max_events` visible or ringing events at once
  (96 by default, 256 at most). Larger configurations fail rather than drop
  attacks. For high-resolution previews, smaller bounds or a lower vector
  spatial scale reduce the depth-buffer cost.

## CI example

```sh
python integration/qualify_kinetic_instrument.py --output kinetic-proof
```

Set `FRAMERUDIMENTS_TEST_FONT` as for the other qualifiers. The native clip is
240 frames at 60 fps. The checker verifies no premature hit, a coincident
multi-bank fixture, out-of-order seek parity and complete video decoding.

[Watch the sculpture](https://kieransimkin.github.io/FrameRudiments/midi-kinetic/).
