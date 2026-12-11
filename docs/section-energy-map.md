# Section Energy Map

See low, mid and high energy over the entire project excerpt. Use the full
source range to see the whole song. The coloured bands show normalized
StemLab activity, the fine horizontal references mark a quiet threshold,
and the playhead moves on the source clock. Optional peak tracks add onset
ticks underneath the plot.

Vertical boundaries use the original source seconds from project cues. No
structure is inferred: supply your own verse, chorus or production markers
if you want named sections. The footer reports each section's mean level
and change from the preceding section. Use those numbers to compare the
**same** frequency range across time; they aren't decibels, loudness or
cross-band measurements. The opening label of a cut inherits the preceding
cue when there is one. If several cues share a timestamp, the last wins.

```json
{
  "id": "energy",
  "type": "sonic-visualiser",
  "mode": "section-energy-map",
  "bounds": [0, 0, 1920, 1080],
  "spectrum": {
    "file": {"path": "master-fourier.json", "sha256": "<recording hash>"},
    "bands": [[35, 180], [180, 1500], [1500, 9000]]
  },
  "energy_map": {"sample_seconds": 0.05, "quiet_threshold": 0.18, "sections": true}
}
```

- Pin the master spectrum as for the other [sonic visualisers](sonic-visualisers.md).
  The overview reads saved analysis; it doesn't run a new FFT or retime audio.
- `sample_seconds` is the requested display spacing (0.01–2 seconds);
  long projects are reduced to at most 8,192 equal-width bins. Each bin
  samples at its midpoint. Means weight the part of a bin inside the section.
  When multiple bins fall in a display column, the map retains their highest
  sampled value as well as their average.
- `sections: false` uses one section for the whole excerpt. There can be
  up to 256 sections. Labels default to on only when the project has a
  pinned font. The threshold is a normalized display guide, not a detector
  of silence.
- This is a full-extent overview, so the chart intentionally includes
  upcoming material. Repeated excerpts use the same plot and restart the
  playhead. The current section changes on the first scene sample at or
  after its source timestamp, not the nearest encoded frame.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/section-energy-map/)
uses a pinned five-second *Arcadians* excerpt with three authored listening
windows. Its evidence verifies exact source boundaries, section means and
cold-seek equality. Reproduce it with
`python integration/qualify_energy_map.py --output energy-proof`.
