# Circuit Atlas

Circuit Atlas illustrates a patchbay whose wiring you author. Each saved
audio peak can launch a pulse along one or more paths; its strength affects
the light. Section cues change which routes are available to new pulses.
An existing pulse finishes the route it took at launch, even if that trace
dims when the next section starts. No instrument identities or routes
are inferred from the mix.

```json
{
  "id": "patchbay",
  "type": "sonic-visualiser",
  "mode": "circuit-atlas",
  "bounds": [0, 0, 1920, 1080],
  "peaks": [{
    "name": "Drums",
    "axis": "drum_peak",
    "file": {"path": "drums-analysis.json", "sha256": "<recording hash>"},
    "source_sha256": "<aligned stem audio hash>"
  }],
  "circuit": {
    "nodes": [
      {"id": "input", "label": "DRUMS", "at": [0.11, 0.5]},
      {"id": "delay", "label": "FILL BUS", "at": [0.51, 0.23]},
      {"id": "output", "label": "OUT", "at": [0.88, 0.5]}
    ],
    "routes": [
      {"id": "direct", "lane": "Drums", "via": ["input", "output"], "travel_seconds": 0.55},
      {"id": "fill", "lane": "Drums", "via": ["input", "delay", "output"], "travel_seconds": 0.9, "gain": 0}
    ]
  },
  "stage_track": {
    "cues": {
      "Drop": {"state": {"route_direct": 0, "route_fill": 1}}
    }
  }
}
```

- Supply 2–32 distinct nodes at normalized viewport positions. Names have
  optional labels (defaulting to their IDs), with labels enabled by default
  if the project has a pinned font.
- Supply 1–24 routes. Each follows 2–12 distinct existing nodes and names
  a configured peak lane. A route's travel takes 0.05–2.5 source seconds.
  Multiple routes from a lane allow a peak to branch. `gain` defaults to 1.
- In the shared [scene track](pressure-emblem.md#source-cue-scene-track),
  use `route_<id>` (0–1) to open or close that route. `traces` and
  `glow` (0–2) control the drawing. If routes crossfade, new pulses use the
  gains in effect at their exact launch time. In-flight gains remain latched.
- `afterglow_seconds` (0.02–0.8) controls how long arriving pulses stay at the
  terminal. Reports include original launch, scheduled arrival, current
  progress, and latched route gain. Dense views retain the most recent 96
  relevant hits and 128 packets and report omissions.
- Use real, aligned StemLab stem peaks for isolated instruments, or name
  a filtered full-mix channel accordingly. The chosen analysis never
  replaces the soundtrack. A saved master spectrum can add background
  accents. `reactive: false` keeps the authored wiring changes without
  launching audio-driven pulses.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/circuit-atlas/)
uses the same *Star Lights Glow* master excerpt in both layouts. Named
filtered bands are proxies, **not** isolated instrumental stems. The
qualification shows that a packet launched before the Reroute cue can
coexist with a new packet on the new wire, then finish at its original destination.
