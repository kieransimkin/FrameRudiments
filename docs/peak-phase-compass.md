# Peak Phase Compass

The compass folds recent **recorded audio peaks** around a source-clock beat
dial. Each lane has a ring. Dots show where the hits actually landed. A short
link points back to the nearest reference, with a negative offset for early
hits and a positive offset for late hits. The sidebar shows the latest hit
and the median of the visible matched trail for each lane.

Unlike the [MIDI groove microscope](note-groove-microscope.md), this view
uses named, source-pinned StemLab envelope peaks, not MIDI notes. It works
with the project's fixed BPM, saved beat grid or variable beat timeline.
The closest reference is selected in source **seconds**, not by rounding
a beat number; a tie favours the earlier reference. No peak or audio is
quantized, synthesized or shifted.

```json
{
  "id": "compass",
  "type": "sonic-visualiser",
  "mode": "peak-phase-compass",
  "bounds": [0, 0, 1280, 720],
  "peaks": [
    {
      "name": "Hi-hat",
      "axis": "hat_peak",
      "file": {"path": "stem-analysis.json", "sha256": "<recording hash>"},
      "source_sha256": "<stem audio hash>"
    }
  ],
  "phase_compass": {
    "cycle_beats": 1,
    "subdivision": 2,
    "swing": 0.3333333333333333,
    "history_beats": 8,
    "on_time_ms": 8,
    "match_window_ms": 160
  }
}
```

- `cycle_beats` (1–8) sets the dial's rotation; `subdivision` (1–16)
  controls reference cells per beat. `phase_beats` shifts the grid.
  `swing` (0–0.49) delays odd cells by that fraction of a cell and
  requires an even subdivision. One third with eighth notes gives 2:1 swing.
- `history_beats` (0.25–64) controls the trail; only past hits are shown.
  At most 128 hits are drawn, prioritizing the newest, and omitted hits
  are reported. History restarts at the excerpt repeat.
- `on_time_ms` (0–100) is the tolerance around zero. A hit outside
  `match_window_ms` (1–1,000, not shorter than the on-time tolerance), or
  with no reference inside the excerpt, remains visible but unmatched.
- Labels default to on if the project has a pinned font. Existing
  [peak-source settings](sonic-visualisers.md) control lane thresholds,
  minimum spacing and explicitly aligned stem sources.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/peak-phase-compass/)
plays the identical *Arcadians* excerpt against straight and swung eighths.
The demo is a comparison of references, not a claim about the track's intended
swing. Beat phase is estimated, and its lanes are filtered master-audio proxies,
not isolated stems. Reproduce it with
`python integration/qualify_peak_phase_compass.py --output phase-proof`.
