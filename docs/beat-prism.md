# Beat Prism

Beat Prism reads independent times for authored **spatial regions of the same
native shot**. A rectangle can trail by half a beat, a mask can hold the last
named onset, and untouched pixels remain on the live frame. A timed cue can
reunite the regions on a declared beat boundary. The audio and source clock do
not change. Temporal interpolation uses actual rendered frames, not optical flow.

```json
{
  "post_effects": {
    "temporal_fx": {
      "beat_prism": {
        "regions": [
          {"id": "trail", "rect": [0, 0, 0.38, 1], "delay_beats": 0.5},
          {"id": "backbeat", "rect": [0.66, 0, 1, 1], "snap_beats": 2, "phase_beats": 1},
          {"id": "onset", "rect": [0.81, 0.62, 0.97, 0.94], "hold_cue": "Snare"}
        ],
        "rejoin_cues": ["Drop"],
        "rejoin_grid_beats": 4,
        "rejoin_phase_beats": 0,
        "rejoin_hold_beats": 1
      }
    }
  }
}
```

- **Where:** Each region uses one normalized ordered rectangle or a pinned
  `"mask": {"path": "prism.png", "sha256": "..."}` grayscale PNG at the exact
  project dimensions. Black leaves underlying pixels intact; white replaces
  them; intermediate values feather the coverage. `opacity` scales coverage
  (0–1, default 1). Later regions overlay earlier regions.
- **Moving delay:** `delay_beats` subtracts a nonnegative amount from the
  project's continuous beat position; the two observed frame taps are blended
  in linear light when the delayed time falls between frames. Variable tempo
  changes the amount of elapsed time, not the requested beat delay.
- **Grid hold:** `snap_beats` selects the most recent subdivision of the
  local source grid. Fractional and multi-beat values are both valid. A
  nonnegative `phase_beats` below the subdivision changes the grid origin.
  The hold reads the latest observed frame at or before the anchor.
- **Event hold:** `hold_cue` uses the last matching label in the project's
  pinned cue file. Supply StemLab-derived snare times as named cues if the
  intent is to follow real snare onsets; Beat Prism does no detection itself.
  Until the first matching event in the source cycle, the region leaves the
  underlying frame alone. If a cue falls between frames, the hold starts on
  the first encoded frame at or after the cue, sampling its preceding
  observed frame (or the first frame of that cycle).
- **Reunion:** The named source cue snaps forward to the next
  `rejoin_grid_beats` boundary (default 1, with phase 0). An exact on-grid cue
  stays on that boundary. The first encoded frame on/after the unrounded
  anchor skips all Prism taps at once. `rejoin_hold_beats` is the duration
  after the anchor; 0 selects only the crossing frame. Set a 4-beat grid and
  an appropriate phase for bar downbeats. This does not infer which beat is a
  musically verified downbeat.

By default taps do not cross source repeats. With the existing
`"boundary": "programme"` mode, beat delays and grid holds can use observed
frames from earlier repeats; named events and reunion cues still reset by
cycle. Missing frame history leaves that region untouched. Protect releases'
titles or lyrics by leaving them outside delayed masks.

Beat Prism shares M11.3 frame-tap deduplication and its existing retained
native RGB budget; it adds no new arbitrary cap. It applies after ordinary
slit scan and before feedback and final output antialiasing. Its historical
regions always use native samples before other temporal effects; reunion
removes only Beat Prism and leaves any configured underlying effects intact.
Frame reports include the observed taps, drawn regions and active reunion cue.
Out-of-order and cold-seek renders use the same taps. Preview invalidation
uses a conservative source-cycle (or programme) window.

[Compare untreated, ordinary slit scan and Beat Prism on the CI gallery](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/#beat-prism).
