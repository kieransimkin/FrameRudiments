# Spectral Fingerprints

Compare two sections of the same source and see **which frequency bands**
gained or lost energy. The filled profile is the current section, the thin
line is the reference, and the diverging bars show the difference in dB.
Unlike the [Section Energy Map](section-energy-map.md), which shows three
normalized envelopes over time, this view compares calibrated Fourier
bands on a logarithmic frequency axis.

```json
{
  "id": "compare-sections",
  "mode": "spectral-fingerprint",
  "type": "sonic-visualiser",
  "bounds": [0, 0, 1920, 1080],
  "fingerprint": {
    "file": {"path": "master-fourier.json", "sha256": "<recording hash>"},
    "axes": ["band_000", "band_001", "band_002", "band_003"],
    "reference_section": "Verse 1",
    "floor_dbfs": -72,
    "delta_scale_db": 12
  }
}
```

- Supply 3–64 ordered, nonoverlapping, **calibrated and unclipped** StemLab
  Fourier axes for the pinned master. The project cue file defines the
  sections at exact source times, without retiming or inferring structure.
- By default the reference is the preceding section. To hold the reference
  fixed, set `reference_section` to a unique cue label. Without cues, the
  map displays one profile for the whole excerpt.
- Each band is averaged in **power**, weighted by the fraction of each
  sampled bin inside the section, and then converted to PCM-unity RMS
  dBFS. This is not a loudness measurement. Bands below `floor_dbfs`
  (default −72) or silent are not used for a displayed difference. The
  reports retain unrounded levels and differences; only the plotted
  bars are clipped to `delta_scale_db`.
- `sample_seconds` (0.01–2, default 0.05) sets requested analysis spacing,
  capped at 8,192 equal-width bins across the excerpt. The whole section is
  summarized, including later events in that section. Seeking or repeating
  never rewinds any analysis state. Labels default to on with a pinned font.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/spectral-fingerprints/)
uses a pinned *Arcadians* excerpt and three authored listening windows,
not inferred verse or chorus boundaries. Its evidence reports the exact
switch frames and the frequency-band differences.
