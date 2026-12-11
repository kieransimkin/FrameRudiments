# 3D harmonic lattice

The `harmonic-lattice` MIDI note view uses a triangular
[Tonnetz](https://collaborate.princeton.edu/en/publications/the-generalized-tonnetz/)
to show what changes and what stays when several notes play. Horizontal neighbours are a perfect fifth apart.
Diagonal neighbours are a major or minor third apart. Versions of the same
pitch class can recur at the edges of the finite lattice; those sites always
light together and are counted only once. The renderer does not identify
chords, keys, inversions or individual voice trajectories.

```json
{
  "id": "harmony", "type": "notes", "view": "harmonic-lattice",
  "tracks": [1, 2],
  "file": {"path":"notes.json", "sha256":"<NOTE_TIMELINE_SHA>"},
  "bounds": [0, 0, 1920, 1080],
  "harmony": {
    "anchor_pitch_class": 0, "gate": "sounding",
    "camera": "orbit", "orbit_seconds": 10,
    "trail_seconds": 0.42, "height_by": "voices"
  }
}
```

- **Blue** is present now but wasn't in the prior distinct set. **Gold** is
  present in both. **Purple** is in the last departed set and fades out.
  These compare pitch classes, not physical voices: C4 changing to C5 can
  retain the same C site. A silence clears the sounding set.
- With `gate: "sounding"`, notes remain on through pedal sustain; use
  `"pressed"` to end at physical key-up. Exact simultaneous starts and
  ends are processed together. A zero-duration trigger doesn't establish
  a harmony state. Select only pitched tracks if your MIDI includes drums.
- The height of each site follows the number of sounding voices
  (`height_by: "voices"`), the strongest MIDI velocity (`"velocity"`),
  or a constant height for sounding sites (`"fixed"`). The frame report
  retains the actual keys by pitch class, including octave doublings.
- `anchor_pitch_class` only rotates the layout's assignment (0=C to 11=B);
  it is not taken as the music's key. `trail_seconds: 0` disables purple
  traces. The track, channel and range filters work as for all note views.
- The camera can be `fixed` or `orbit`; only the latter takes
  `orbit_seconds` (3–60 seconds). Both use the same native perspective and
  depth buffer as the [walk-through score](note-spatial-score.md) and
  the same output clock as the audio. No GPU or optional model is required.
  Choose a smaller layer or lower vector spatial scale if its depth buffer
  exceeds the memory limit.

## Reproduce the gallery

Set `FRAMERUDIMENTS_TEST_FONT` to the pinned font used by the note qualifiers.

```sh
python integration/qualify_harmonic_lattice.py --output harmonic-lattice-proof
```

The four-second example uses an authored C → Am → F → G progression and
original synthesized audio. The known progression labels are test data,
not output from a chord-recognition algorithm. The qualifier checks each
boundary (C and E share the first change; C and A share the second),
out-of-order seek parity, and all 240 decoded frames at 60 fps.

[Watch the 3D harmonic lattice](https://kieransimkin.github.io/FrameRudiments/midi-harmony/).
