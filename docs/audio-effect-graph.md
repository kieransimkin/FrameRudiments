# Native audio effect graphs

An audio-mix v1 document can contain an optional `effect_graph` on each
clip and on the whole mix (the master bus). They use the same explicit,
acyclic node/edge approach as the visual graph. Graphs are native, not tied
to a third-party project importer.

```json
{
  "schema": "framerudiments.audio-effect-graph.v1",
  "nodes": [
    {"id": "wet", "type": "gain", "inputs": ["input"], "gain": "3/2"},
    {"id": "out", "type": "crossfade", "inputs": ["input", "wet"], "mix": "1/2"}
  ],
  "output": "out"
}
```

The reserved input is the clip's retimed/channel-mapped PCM after legacy
clip gain and fades, or the sum of all clips on the master bus. Nodes may
fan out and reconverge. Supported nodes are copy, gain (0–16 linear
amplitude), stereo balance (-1 left, +1 right, center neutral), polarity,
sum, and linear crossfade (0–1). Each graph has one output, no implicit
clipping, and bounded internal integer headroom. Output is checked for
PCM32 clipping only after the master graph. Existing documents without
graphs keep their original behavior.

Gain, balance and crossfade share native exact keyframe envelopes
(linear, hold, smoothstep and bounded Hermite). For example, a fade over
two beats at 142 BPM:

```json
{
  "schema": "framerudiments.audio-effect-graph.v1",
  "beat_clock": {"bpm": 142, "zero_sample": 0},
  "nodes": [{
    "id": "fade", "type": "gain", "inputs": ["input"],
    "animation": {"clock": "beats", "keys": [
      {"time": 0, "value": 0}, {"time": 2, "value": 1, "ease": "linear"}
    ]}
  }],
  "output": "fade"
}
```

Sample times are evaluated on the exact output sample grid, not per video
frame. Use clip-local seconds (`clip`), programme seconds (`timeline`),
or preferably `beats`, `ticks` (16/beat), and `pips` (64/beat) where the
known constant-BPM clock and beat-zero sample are supplied. A master node
cannot use clip-local time. The graph does not infer tempo, beat phase or
a variable-tempo map. Static nodes use accelerated integer processing if
NumPy is installed; the same nearest-away rounding is used in the portable
path. Animated nodes use exact rational controls at each sample.

Stateful filters, EQ, dynamics, delays, reverb, routing between individual
tracks/buses, source-clock automation and third-party plugin mappings are
next extensions, not assumed supported. Filmora active or unknown audio
effects remain explicitly unmapped until their parameters and behavior
are established.
