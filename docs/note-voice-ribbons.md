# MIDI voice-leading ribbons

The `voice-ribbons` note view follows recognizable melodic lines at their
actual pitches and octaves. In the demo, C4 and E4 continue through the
C-major → A-minor change while the top line moves from G4 to A4. Each line
is a supplied monophonic part, not an inferred voice assignment, and the
audio and timing stay unchanged.

```json
{
  "id":"voice-leading","type":"notes","view":"voice-ribbons",
  "bounds":[0,0,1920,1080],"tracks":[1,2,3,4],
  "file":{"path":"voices.json","sha256":"<NOTE_TIMELINE_SHA>"},
  "ribbons":{
    "time_mode":"overview","gate":"pressed",
    "voices":[
      {"name":"Bass","tracks":[1],"colour":"#70b8f3"},
      {"name":"Inner C","tracks":[2],"colour":"#f4b36e"},
      {"name":"Inner E","tracks":[3],"colour":"#d3a6fb"},
      {"name":"Melody","tracks":[4],"colour":"#6be8cd"}
    ]
  }
}
```

- Without explicit voices, the view groups notes by original MIDI track and
  channel. Every group must be monophonic under the selected gate. With
  explicit voices, each admitted positive-duration note must match exactly
  one voice. Selectors for tracks, channels and note_indices on a voice are
  intersected. Overlapping notes need separate voices; the renderer does not
  guess a voice from pitch order. For chords recorded on a single track,
  assign canonical note_indices explicitly and set ribbons.notes_sha256 to
  the pinned timeline SHA so edits cannot silently reassign the part.
- The default gate is pressed (note onset to physical release). Set sounding
  to count pedal sustain. Unpitched taps and zero-duration events don't
  establish a line. Filter percussion out with the note layer's track/channel
  selection. The same pitch in different octaves is drawn at different
  heights; voices on an exact unison share the same pitch coordinate.
- Held notes remain flat. A change between touching notes draws a step
  at the exact onset, not a glissando. A rest is empty by default. An
  optional join_gap_seconds up to 0.6 draws a dashed visual guide over short
  rests without filling them or altering MIDI. Set mark_motion: false to
  omit the arrowheads.
- time_mode is scroll (default) or overview. The plot retains the
  existing output clock, pitch, and physical releases, and the report
  records each voice's current keys, exact transition time and semitone move.
  The usual history_seconds/lookahead_seconds affect the view, not timing.
  The usual pinned font is required for labels; use labels: false to omit them.

## Reproduce the 60 fps gallery fixture

```sh
python integration/qualify_voice_ribbons.py --output voice-ribbon-proof
```

Set FRAMERUDIMENTS_TEST_FONT as for the other MIDI qualifiers. The demo uses
an authored four-voice note timeline and original synthesized audio. It
checks the transition from G4 to A4 at one second and verifies that C4 and E4
continue without a new onset. It also checks out-of-order seek parity and
fully decodes all 240 frames.

[Voice-leading ribbons on GitHub Pages](https://kieransimkin.github.io/FrameRudiments/voice-ribbons/).
