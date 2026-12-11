# Depth Echo

Depth Echo is a camera-aware Beat Prism treatment. Instead of keeping a
rectangle or a pinned screen-space matte fixed, it routes observed frames
through camera-depth bands. A near surface can stay on the live frame,
the middle of a turning sculpture can trail by half a beat, and distant
lights can hold the latest named hit. All temporal bands can rejoin on a
declared beat boundary.

Use a full-frame [Relight the Set](relight-the-set.md) layer as the depth
source. It must provide actual camera-space Z: either an animated native
solid or the existing pinned camera AOV still. Arbitrary footage isn't
analysed for depth. A native solid with a transparent background can be
composited over a moving background plate.

```json
{
  "post_effects": {
    "temporal_fx": {
      "beat_prism": {
        "depth_source": {"layer": "echo-camera"},
        "regions": [
          {"id":"middle", "depth":[2.5, 3.5], "delay_beats":0.5},
          {"id":"far", "depth":[3.5, 10], "hold_cue":"Snare"},
          {"id":"no-surface", "background":true, "hold_cue":"Snare"}
        ],
        "rejoin_cues":["Drop"],
        "rejoin_grid_beats":1,
        "rejoin_hold_beats":1
      }
    }
  }
}
```

`depth: [near, far]` is measured in the layer's camera units, including the
near boundary and excluding the far boundary; zero is never a surface.
`background: true` is the separate zero-depth band. People/objects outside
all bands stay live. Both the current pixel and **each** contributing
historical pixel must be in the selected band. This prevents an old foreground
silhouette from leaking into the held background when an object moves away.
Unmatched pixels stay live. The matte follows the actual projected Z of each
native sample; it does not track a real-world performer without a geometry AOV.

The named layer supplies depth, while the colour taps are the existing native
composited frames. Other layers do not add depth by themselves, so titles or
sprites pasted into an affected band can inherit its timing. Band alignment
uses the authoritative source-time camera sample even if the colour input
combines temporal quality samples. Use the existing Beat Prism opacity, cue,
and repeat controls; colour taps are deduplicated and camera coverage is
charged to the temporal scheduler's existing retained-frame budget. The
soundtrack and cue times are unchanged. See [Beat Prism](beat-prism.md)
for the exact timing and history-selection rules.
