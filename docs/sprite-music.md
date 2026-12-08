# Drive sprite motion with actual music

Use these motion objects in group `modulations` with `style.*`, in
`predator.modulations` with `predator.*`, or in an individual slot override.
All use the existing transfer curves, combinations, smoothing and frame evidence.

| Source | Matching and useful applications |
| --- | --- |
| `beat-envelope` | Follow the project's saved variable-tempo beat grid, or declared BPM. Build subdivision, swing, accent cycles and attack/hold/release gestures. |
| `analysis` | Select native recording axes by name or an Hz range using StemLab's recorded band edges. Steer by bass energy or spectral balance, or react to amplitude rises. |
| Existing `named`, `table`, `match`, `recording`, `composite` | Sample real DanceRudiments motions and saved fits, keeping the fit's source window and phase. Named motions can use the continuous or source-local beat clock. |

The examples are entries in modulation arrays. Replace the hashes with actual
SHA-256 values.

```json
[
  {"target":"style.target_orbit","axis":"pulse","range":[0.8,3.6],
   "motion":{"kind":"beat-envelope","subdivision_beats":0.5,"accents":[1,0.35,0.75,0.35],
             "phase_beats":0,"swing":0.13,"attack":0.015,"hold":0.045,"release":0.2}},
  {"target":"style.speed","axis":"value","range":[0.08,0.72],
   "motion":{"kind":"analysis","file":{"path":"stemlab-spectrum.json","sha256":"<recording SHA-256>"},
             "frequency_hz":[35,180],"reducer":"rms","source_sha256":"<analysed master SHA-256>",
             "outside":"quiet"}},
  {"target":"style.flow_x","axis":"x","range":[-1.4,1.4],
   "motion":{"kind":"named","pattern":"circle","rate":0.5,"interpolate":true}}
]
```

For predator births, set `spawn_mode: "signal"` or `"beat-gated"` and route a
recorded amplitude rise into the trigger. Adjust threshold, hysteresis and
cooldown for the song; a sustained loud section needn't spawn again until a new rise.

```json
{
  "target":"predator.trigger_level","axis":"value","range":[0,1],
  "motion":{"kind":"analysis","file":{"path":"stemlab-peaks.json","sha256":"<recording SHA-256>"},
            "axes":["peak"],"response":"pulse","rise_seconds":0.04,"threshold":0.025,
            "gain":6,"hold_seconds":0.06,"release_seconds":0.14,"outside":"quiet"}
}
```

### Beat and recording semantics

- `subdivision_beats` is the interval before swing (0.5 is an eighth on a
  quarter-note grid). `swing` delays odd subdivisions by a fraction of that interval.
  Accent entries are 0–1; zero skips a hit. Attack, hold and release are in beats
  and must fit the shortest swung interval. `phase_beats` shifts the accent
  origin. The output axes are `pulse`, elapsed `phase`, and current `accent`,
  all bipolar. The default continuous clock stitches repeats; use
  `repeat_clock: "source"` to restart the source phase on repeat.
- A saved `beat_grid` with `source_sha256` must match the project's audio.
  Native `beat_timeline.v1` keeps its full sample, rate and identity validation.
  Neither moves the soundtrack or lyric cues.
- Analysis is sampled in source **seconds** on the recording's own clock, not
  stretched to the project BPM. A signed `source_offset_seconds` shifts a calibrated
  input (positive delays it). For a separate analysed stem, use that stem's
  hash rather than the master hash for `source_sha256`. That check is optional
  for legacy recordings without per-axis source provenance.
- Reducers: `mean` weights selected coordinates, `max` selects the loudest,
  and `rms` combines unipolar envelope levels then maps back to bipolar.
  Hz selections use overlap with saved band edges. `balance` compares the
  high and low halves of the ordered axes; `centroid` gives a relative
  brightness coordinate across the ordered axes, not a calibrated frequency.
- The `value` axis is the chosen response, `level` the unshaped signal, and
  `rise` the current unheld rise. A `pulse` holds and decays recent rises on
  the native recording clock. The detector never reads future samples.
  `outside: "quiet"` yields no energy outside the recording;
  `"neutral"` yields a centered value, and omitted outside policy is an error.
  This processes saved envelopes, not phase-coherent audio or acoustic true peaks.

## CI gallery: three bundled StemLab songs

The [music-sync gallery](https://kieransimkin.github.io/FrameRudiments/sprite-music/)
builds short excerpts of **Arcadians**, **Star Lights Glow (Mystery Liquid Kick)**,
and **The Truth Is a Virus** from [StemLab's pinned demo sources](https://github.com/kieransimkin/stemlab/tree/v1.15.0/examples).

StemLab 1.15.0 extracts native peak and logarithmic FFT-band recordings from
each exact bundled MP3. The Truth Is a Virus uses the saved StemLab
BeatThis/BeatNet consensus, exported through the native beat-map adapter. The
other two use bounded CPU beat estimates on the original audio; Arcadians uses
its documented canonical tempo as a pace prior, not as phase approval.
Each video has a receipt for source/recording hashes, measured driver variation
and observed peak-triggered predator entries. Only five-second renders, posters
and receipts are published, not the full source tracks. The author retains
media rights.

Build with released StemLab and its lightweight analysis dependencies
(NumPy, SciPy, SoundFile and Librosa). There is no Torch, stem separation or
model download requirement for this workflow.

```sh
python scripts/demo_sprite_music_sync.py --output ./music-evidence \
  --ffmpeg /path/to/ffmpeg --pages ./music-site
```

## Change choreography at timed cues

Use the project's pinned `cues` LRC/CD CUE file, or give an individual sprite
layer its own pinned `cue_file`. Time values are **in the original song**,
not relative to the chosen render excerpt. A cue can change group mode, count,
dynamics, appearance, predator scheduling, and per-slot controls without
resetting all sprites or disabling native modulation.

```json
{
  "cue_file": {"path":"sections.lrc","sha256":"<cue file SHA-256>"},
  "cue_actions": {
    "Verse": {"style":{"mode":"school","speed":0.21}},
    "Drop": {
      "style":{"mode":"scatter-burst","count":48},
      "individuals":[{"index":0,"controls":{"width":38}}],
      "predator":{"max_active":3,"spawn_count":2,"spawn_edge":"left"},
      "spawn_predator":true
    }
  }
}
```

A matching file could contain `[00:14.00]Verse` and `[00:31.50]Drop`.
A blank or unmapped cue ends the prior overlay. The layer evaluates cues on
the 60 Hz simulation clock, not on rounded encoded frames; if several events
land on one tick, the last effective cue wins. On excerpts, controls from a
cue before the in-point carry in, but its one-shot spawn does not fire again.
Cues inside a repeated excerpt fire each time the playhead crosses them.
A cue spawn observes the predator bank's enable, cap, overflow and cooldown;
`predator.spawn_mode: "cue"` disables other spawn sources.

Static group settings are the baseline, the active cue overrides them, and
continuous modulation still operates on that result. A configured individual
then takes its authored overrides, its active cue overrides, and its own
modulators. Variant artwork can be selected with `asset_index` but files and
sprite identity stay pinned.

To author timestamps and settings in the same file, use a `.json` cue file
with `schema: "framerudiments.sprite-cues.v1"` and `events`. Each event has
`seconds`, an optional text `label`, and an optional `update` using the same
fields as a labelled action. Inline control values take precedence over the
label's matching `cue_actions` control values. An optional top-level
`source_sha256` disallows using the file with a different master.

```json
{
  "schema":"framerudiments.sprite-cues.v1",
  "source_sha256":"<soundtrack SHA-256>",
  "events":[
    {"seconds":14,"label":"Verse","update":{"style":{"mode":"school"}}},
    {"seconds":31.5,"label":"Drop","update":{"style":{"mode":"scatter-burst"},"spawn_predator":true}},
    {"seconds":40}
  ]
}
```

The gallery also demonstrates the native-Rudiment panel switching from an orbit
to a breakout on a scripted LRC cue halfway through each song excerpt.
