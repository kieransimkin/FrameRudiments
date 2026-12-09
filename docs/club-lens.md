# Club Lens

Add a club-light pass over existing scene art or prepared video footage.
Timed cues change a restrained colour wash. A detected peak or a beat
anchor launches a narrow, tapered sweep. The soundtrack is unchanged.
Protected rectangles or a pinned matte can keep specific regions, such as
a performer or title, outside **both** the wash and the sweeps.

```json
{
  "id": "club-stage",
  "type": "sonic-visualiser",
  "mode": "club-lens",
  "bounds": [0, 0, 1920, 1080],
  "club_lens": {
    "footage": {
      "manifest": {"path": "frames/frames.json", "sha256": "<manifest hash>"},
      "fit": "cover",
      "edge": "hold"
    },
    "protected": [[0.34, 0.20, 0.62, 0.63], [0.08, 0.05, 0.57, 0.17]],
    "feather": 0.025,
    "trigger": "beats",
    "beat_grid": {"subdivision": 1, "accents": [1, 0.7, 0.85, 0.7]},
    "sweep_seconds": 0.62,
    "beam_width": 0.10
  },
  "stage_track": {
    "default": {"grade": 0.28, "hue": 0, "beam": 0.70},
    "cues": {"Drop": {"transition_seconds": 0.35, "state": {"grade": 0.60, "hue": 1, "beam": 0.90}}}
  }
}
```

## Footage and protection

Leave out `footage` to composite over earlier project layers. To use footage,
prepare a constant-rate RGB PNG sequence and pin its manifest. For example,
with FFmpeg installed and a new or empty `frames` directory:

```sh
ffmpeg -i clip.mp4 -an -vf fps=15 -pix_fmt rgb24 frames/%08d.png
python -m framerudiments.sonic_club_footage frames --fps 15
```

Use the returned manifest pin. FrameRudiments reads the prepared frames
by source-excerpt time; it doesn't launch FFmpeg at every scene sample.
The manifest accepts up to 12,000 frames and an exact rational rate.
`offset_seconds` starts partway into the prepared clip; `edge` can
hold the last frame (default), loop, or error. `fit` is cover or contain.
The source video itself supplies no soundtrack to the layer.

Protected rectangles use normalized coordinates **after** fitting the
footage. An optional `protect_mask` is a pinned grayscale PNG with white
for fully protected pixels. The feather extends outward from a protected
core instead of changing the core. These are authored regions, not face
tracking. Use a region that covers the performer throughout the shot,
or composite independently protected shots. Final project-wide effects
applied later are outside the Club Lens mask.

## Sweeps and scene controls

- Set `trigger` to `beats`, `peaks` or `both`. Beat cells use the
  canonical source clock, including variable beat maps, subdivisions and
  swing. Peaks use the original timestamps of the
  [saved peak axes](sonic-visualisers.md). `peak_lanes` can select an
  aligned drum stem; an optional master spectrum can colour accents.
- `sweep_seconds` pairs a smooth onset and fade with local movement.
  `beam_width` scales with the shorter viewport dimension. There is no
  full-frame strobe mode.
- `stage_track` uses the existing
  [cue-controlled scene track](pressure-emblem.md#source-cue-scene-track).
  `grade` sets wash strength, `hue` selects the blend between the two
  leading palette colours, and `beam` controls sweep strength. Their
  values range from 0 to 1. Set `reactive: false` to keep the scene wash
  but turn off sweeps; set both `grade` and `beam` to zero for clean footage.

The [CI demo](https://kieransimkin.github.io/FrameRudiments/club-lens/) uses
an original animated club plate and the same pinned *Star Lights Glow*
master in widescreen and portrait. The motion checks compare naturally
changing protected areas with the corresponding clean footage pixels.
