# Four views of a mix

These [native sonic layers](sonic-visualisers.md) can be composited over
other artwork. They use fixed input files and reconstruct each frame from
its time, so rendering a section out of order doesn't change the result.

| Mode | What you see | What drives it |
| --- | --- | --- |
| `standing-wave-sand` | Grains settle along still lines of a vibrating plate. Concurrent tones combine before the plate pattern is drawn. | Time-synced MIDI or calibrated StemLab Fourier band maxima |
| `stereo-silk` | Left and right sheets move together for narrow material, spread for wide material, and pull toward the louder channel. | Saved per-channel RMS, side energy and signed correlation |
| `spectral-tides` | Bass swells move a coastline, mids shape the water and high energy and optional peaks make foam. Backwash persists briefly after the swell. | Pinned master spectrum and optional peak tracks |
| `stem-weather-map` | Independent weather areas show each part's level and recent trail. A matching percussion peak can flash without changing the other tracks. | Aligned StemLab stem recordings or clearly labelled master-band proxies |

## Standing-Wave Sand

Use **one** of `pitch_midi` or `pitch_analysis`. Both use a
`{path,sha256}` file pin inside the settings. Other fields remain the usual
`id`, `bounds`, `palette`, `opacity` and `seed` on the
`type: "sonic-visualiser"` layer.

- `pitch_midi` reads a source-pinned [note timeline](note-visualisers.md).
  Optional `tracks` and `channels` select a part. Sustain-pedal tails stay
  visible through their sounding end. Velocity weights concurrent notes.
- `pitch_analysis` reads the master’s calibrated, unclipped Fourier
  recording. Set `axes` to 3–64 named bands in ascending frequency order
  (for example `["band_000","band_001","band_002"]`). The map uses the
  strongest local maxima and frequency-band centres, **not** inferred notes.
  `floor_db` and `min_contrast_db` reject weak or flat spectral activity.
- Both accept `max_pitches` (1–12, default 8). The plate geometry is
  artistic, not a mechanically calibrated frequency model. Silence draws
  no pitched pattern.

## Stereo Silk

Export directly from the unchanged two-channel master. This offline command
requires `soundfile` and `numpy`; rendering from the resulting file doesn't
reopen the PCM for analysis.

```bash
python -m framerudiments.sonic_mix_inputs master.wav stereo-image.json --start-seconds 0 --end-seconds 30
```

Use the returned pin as `stereo.file` on the layer. `stereo.gain` controls
display amplitude, not the left/right balance or side energy. The default
analysis windows are 25 ms; `--window-seconds` allows 5–250 ms.
Side fraction is side energy divided by total mid-plus-side energy. Identical
channels are narrow; panning one side contributes side energy, and opposing
channels produce the maximum spread. This is a view of the whole stereo
image, not a claim to isolate a vocalist or other source.

## Spectral Tides and Stem Weather Map

- **Tides:** supply the standard low/mid/high `spectrum` recording and add
  optional `peaks` to sharpen surf. `tides.memory_seconds` (0.1–4, default
  1.2) controls the bounded bass history used for retreating water.
- **Weather:** supply 1–8 `weather_tracks`. For each, provide a unique
  `name`, pinned `file`, saved `axis`, and role `bass`, `vocal`,
  `drums` or `other`. `gain` sets display sensitivity. To use a separated
  stem, supply its verified `source_sha256` and any authored
  `source_offset_seconds`. Optional `peaks` with names matching the tracks
  add timed activity. `weather_history_seconds` (0.25–8, default 2.5)
  controls each 24-point trail. History resets at excerpt repeats.

The [CI comparison](https://kieransimkin.github.io/FrameRudiments/mix-visualisers/)
puts Sand and Silk next to one another, with Tides and Weather below. It
uses the same five-second stereo *Arcadians* excerpt throughout. Sand uses
spectral bands, and Weather uses filtered master channels, not separated
stems. Reproduce it with
`python integration/qualify_mix_visualisers.py --output mix-proof`.
