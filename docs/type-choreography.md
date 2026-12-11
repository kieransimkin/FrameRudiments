# Type Choreography

Keep a release title readable while its outline moves independently. This is
a declarative transparent layer, not another lyric highlight: the title fill
and stroke never move. A high-frequency transient runs through the letters
in order, low-band energy bends the two coloured echoes, and the decoration
reunites with the still title on an authored bar downbeat. The source audio is
unchanged.

```json
{
  "id": "main-title",
  "type": "type-choreography",
  "bounds": [60, 140, 1220, 520],
  "text": "STAR LIGHTS",
  "style": {
    "box": [160, 230, 1120, 440],
    "font_size": 112,
    "min_font_size": 68,
    "colour": "#fff7ec",
    "stroke": 1
  },
  "hats": {
    "file": {"path": "recording.json", "sha256": "<SHA-256>"},
    "axes": ["hat_peak"],
    "gain": 3,
    "threshold": 0.04,
    "release_seconds": 0.12
  },
  "bass": {
    "file": {"path": "recording.json", "sha256": "<SHA-256>"},
    "frequency_hz": [35, 160]
  },
  "choreography": {
    "stagger_beats": 0.11,
    "outline_px": 2,
    "drift_px": 22,
    "flick_px": 18,
    "palette": ["#62f5eb", "#ad6bf7", "#ffbd65"],
    "settle": {
      "beats_per_bar": 4,
      "phase_beats": 0,
      "hold_beats": 0.06,
      "recover_beats": 0.28
    }
  },
  "stage_track": {
    "default": {"response": 0.75, "hats": 1, "bass": 0.6},
    "cues": {
      "Drop": {"state": {"response": 1, "hats": 1, "bass": 1}},
      "Breakdown": {"state": {"response": 0}, "transition_seconds": 0.2}
    }
  }
}
```

- Set a pinned project font, or override it with the pinned `style.font`.
  Use integer layer bounds and leave space around the title box for echoes.
  Decoration is clipped at the layer bounds. The main title supports usual
  pinned-font fitting, automatic wraps, stroke and line spacing; put panels
  and textured text effects on separate layers. Antialiased lead pixels are
  protected, including at native vector supersampling.
- Every decorative slot after the first samples its hat pulse one additional
  `stagger_beats` earlier. Delays use the actual project beat map, not frame
  counts or the recording's independent BPM. The delayed gesture contributes
  nothing if its sample would precede the source excerpt. Repeats recover the
  same source phase. If `hats` is omitted, use a straight eighth-note
  pulse; if `bass` is omitted, there are no bass echoes.
- Recorded hats use the existing causal analysis pulse, with optional
  gain, threshold, rise/hold/release seconds and an explicit source offset.
  Bass uses the existing interpolated Fourier-band level. Supply either named
  axes or an Hz range for each input. Both require bipolar data covering the
  excerpt. Axes must match the master hash unless you supply
  `source_sha256` for the intended stem and align it using
  `source_offset_seconds`. Record high-band peaks and low-band spectrum
  from the master for a portable demo; these are not isolated stems.
- Use `phase_beats` to mark the authored bar origin; the feature does not
  infer musical meter. A downbeat resets decorative visibility to zero,
  holds, then recovers smoothly. A pinned LRC or CUE file can independently
  alter overall response or hat/bass gain through `stage_track`; setting
  the response to zero reveals the unchanged lead.
- Plain ASCII letters use glyph positions informed by the pinned font's
  pair kerning. A row with non-ASCII text, joining or recognised ligatures
  instead moves as one shaped decorative unit, keeping accents and joined
  scripts intact. The lead always uses the normal full-row text renderer
  (complex script shaping depends on Pillow's available layout engine).
  This is a release-title layer, not caption editing or live typography.

A frame report includes source seconds and beat, active cue, settle amount,
bass level and the hat levels at delayed glyph slots. The compositor can seek
backwards or render at a different output frame rate without accumulating
phase state.
