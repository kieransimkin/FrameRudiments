# MIDI motif map

See where a phrase returns, whether at the same pitch or transposed. Coloured
arcs link each return to its first appearance, and the notes underneath stay
at their measured timestamps and actual MIDI pitches. The project playhead
moves across the whole excerpt. A return marked `A +2st` starts two semitones
higher than motif A's first appearance.

```json
{
  "id": "melody-motifs", "type": "notes", "view": "motif-map",
  "file": {"path": "melody-notes.json", "sha256": "<normalized timeline hash>"},
  "tracks": [3], "channels": [1], "bounds": [0, 0, 960, 540],
  "motif": {"length": 4, "rhythm_tolerance": 0.025, "max_gap_seconds": 1.5, "max_families": 6}
}
```

Use FrameRudiments' [MIDI import](note-visualisers.md) with time-synced source
MIDI (including StemLab MIDI), or an authored, source-pinned note timeline.
Select one monophonic MIDI track/channel; the map never guesses a melody from
polyphony. Simultaneous attacks and held-key overlaps are rejected; sustain
pedal tails are not treated as extra voices. A valid melody with no repeats
still displays its notes. The overview spans the entire **project excerpt**,
including any repeats already materialized in its normalized MIDI timeline.

- `length` (3–16, default 4) tests fixed-size windows of consecutive notes.
- `rhythm_tolerance` (0–0.15, default 0.025) bounds each interior onset's error
  as a fraction of the span from first to last onset. Uniformly faster/slower
  performances can match. Use zero for exact relative timing.
- `max_gap_seconds` (0.001–60, default 1.5) excludes windows crossing long
  inter-onset gaps. It is not a note-length filter.
- `max_families` (1–12, default 6) bounds the number of families. The map
  admits up to 4,096 selected notes and at most 160 return links. The shared
  `grid_seconds`, `label_fraction`, `palette` and `labels` control styling.

Matching requires identical signed semitone offsets, including leaps across
octaves. Rhythm compares to a fixed reference, not to the previous return.
Candidates are ranked by number of disjoint repeats, then earliest appearance;
displayed families cannot claim the same note twice. Altered intervals,
reordered pitches and rhythm outside tolerance do not count as matches.
This is a fixed-length pattern view, not a phrase-boundary, harmony or key
estimator. Nothing quantizes or changes the recording.

[Watch the CI gallery example](https://kieransimkin.github.io/FrameRudiments/motif-map/).
It uses an original four-second synthetic melody: the first phrase returns
two semitones higher; the middle phrase keeps the pitches but changes the
rhythm and remains unlinked. Reproduce it with
`python integration/qualify_motif_map.py --output motif-proof` and the usual
pinned test font and FFmpeg.
