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

## Stateful signal processing

A native static `gain_db` node applies a gain of −120 to +24 dB (linear
amplitude from decibels, without an implicit mute sentinel). Native lowpass, highpass, bandpass, notch, peaking EQ, low and high shelf
nodes take a static `frequency_hz` below Nyquist. Low/high/bandpass, notch
and peaking EQ use `q` (0.1–20); shelves use `slope` (0.1–1).
Peaking and shelving gains are specified with `gain_db` (−24 to +24 dB).
Stable normalized biquads retain independent channel state per node.

A `delay` node accepts `duration` (exact samples, seconds, beats, ticks or
pips; known musical timing preferred), with `feedback` (0–0.95).
It emits only the delayed signal; join the direct input and delay with
the existing crossfade or sum nodes:

```json
{
  "schema": "framerudiments.audio-effect-graph.v1",
  "beat_clock": {"bpm": 142, "zero_sample": 0},
  "nodes": [
    {"id": "echo", "type": "delay", "inputs": ["input"],
     "duration": {"beats": "1/2"}, "feedback": "1/3"},
    {"id": "out", "type": "crossfade", "inputs": ["input", "echo"], "mix": "1/4"}
  ],
  "output": "out"
}
```

Time is converted using the shared musical unit resolver, exact BPM,
and nearest integer delay samples (half-up). Delay storage is bounded to
10 seconds per node and 64 MiB of total DSP state per mix. The
`compressor` is a stereo-linked peak detector with threshold in dBFS
(`threshold_db`, −80..0), ratio (1..20) and attack/release duration objects.
Attack and release use continuous exponential time constants, not rounded
block counts. No implicit makeup gain, normalization or limiter.

DSP is initialized at the beginning of each clip/master graph and carried
through every contiguous sample block, including an explicitly declared
source-tail silence. Its output is truncated at the clip or programme end;
no extra samples are secretly added. Add a declared tail interval or use
a master graph when effects must decay beyond the source. Graph-level
feedback cycles are still prohibited; the delay's bounded feedback is a
native internal recurrence. Stateful processors currently use static
controls, double precision recurrence and nearest-away PCM output rounding
through the same portable and accelerated paths.

Further extensions: reverb, automation of stateful DSP parameters,
routing between individual tracks/buses, source-clock automation and
third-party effect mapping. Filmora active or unknown audio effects remain
explicitly unmapped until their parameters and behavior are established.


## Connect audio DAG outputs to visual effect graph controls

A graph may declare `visual_outputs`, a list of existing node IDs. A node
may feed the audible output *and* visual effects, or be a visual-only branch
(e.g. a bandpass detector). The audible `output` is unchanged. An otherwise
unreachable node is permitted only when named as a visual output or its
ancestor. Audio nodes are evaluated once per continuous PCM block, including
stateful DSP; no second graph replay or separately exported stem is needed.

```json
{
  "schema": "framerudiments.audio-effect-graph.v1",
  "nodes": [
    {"id":"audible","type":"copy","inputs":["input"]},
    {"id":"bass","type":"lowpass","inputs":["input"],"frequency_hz":180}
  ],
  "output":"audible",
  "visual_outputs":["bass"]
}
```

The ordinary mix materializer embeds bounded sample-clock RMS and peak ports
in the hash-pinned mix receipt. The visual graph connects to an exposed audio
node through its existing control binding, for example:

```json
{
  "node":"glow", "property":"optic_amount",
  "motion":{"kind":"audio-graph","scope":"master","node":"bass"},
  "axis":"rms", "range":[0,1]
}
```

For a clip-scoped graph use `"scope":"clip", "clip":"audio-clip-id"`.
Each port is sampled on exact 120 Hz programme bins (PCM rate must be at least
120 Hz). The most recent completed bin is read at each exact video-frame
source time; the first bin starts quiet; clip silence outside its timeline
extent is preserved. RMS and peak are measured across all channels in integer
PCM32 units, independent of mix chunk boundaries and without normalization.
The control maps unity PCM amplitude to +1 and silence to -1. Values above
unity clamp for this scalar control only, not on the audible audio branch.
The existing control's range, lag, easing and smoothing remain available.
The receipt verifies graph scope, node, sample count and port extent. Captures
are bounded to 32 named ports and one million total bins. No PCM stems are
written as side effects. This is a native typed **audio-to-control** connection;
raw PCM-consuming video shaders and frequency spectra are not implied. Use
an explicit filter branch in the audio graph for band-specific sensitivity.

### Additional native processors

- `modulated_delay`: bounded fractional circular delay; `duration`, `depth`
  and `period` use the existing samples/seconds/beat/tick/pip duration units.
  Optional feedback and opposite stereo modulation phase; minimum delay is one
  sample. Use a native crossfade node for dry/wet chorus.
- `modulation`: `mode` tremolo, ring or stereo pan; `period` uses the
  same time-unit contract, `depth` is 0..1. Phase is continuous across blocks.
- `delay` optionally routes only the left or right stereo channel; other
  channels pass through. This permits a Haas comparison without a new delay.
- `expander` uses the linked detector and below-threshold downward gain;
  `limiter` uses the instantaneous linked ceiling with smoothed release.
- `channel_map` supports stereo swap, duplicate left, duplicate right or mono
  average to both channels, preserving the graph's fixed channel count.

All processors share the existing graph state-memory and PCM headroom
checks. They use the same recurrence in portable and NumPy block processing.

- `pitch_shift`: causal dual-Hann-window granular fractional delay at a
  declared `semitones` value in -12..12, with a bounded `window` duration
  (default 50 ms). It preserves the output sample count and stereo phase,
  bypasses exactly at zero, and has a bounded grain delay at nonzero pitch;
  transients may be coloured and it is not a formant-preserving voice model.
- `declick`: deterministic, zero-lookahead adaptive prediction of isolated
  spikes. `detection_multiplier` and `window_samples` control sensitivity;
  sustained changes are not indefinitely replaced. This is a causal
  comparison rather than retrospective multi-sample restoration.

Both reuse the native sample-clock graph and bounded ring/recurrence
infrastructure; no external audio plugin, model download or separate renderer.

### Branch-based sidechain ducking

The `sidechain_duck` node takes **two graph inputs**, the programme and
detector. Each input names any upstream node, so an EQ detector branch can
drive dynamics without altering the audible programme path. The linked peak
detector uses `threshold_db`, maximum `depth`, and attack/release using the
existing seconds/beats/ticks/pips duration contract. The node returns the
ducked programme only; explicitly sum another branch to hear it.

For cross-track sidechains, the master effect graph may declare up to 16
additional input ports with the exact format `clip:<clip-id>`. The mix
exposes each selected clip on the same programme sample grid after its own
gain, fades and effect graph, with silence outside its interval. The ordinary
`input` port is still the sum of all clips, so do not implicitly add it to
selected branches unless that duplication is intended. Unknown, unused or
unbound ports fail validation. No separate automation timeline or mixer is
created; all routing and ordering are ordinary audio graph connections.

```json
{
  "schema": "framerudiments.audio-effect-graph.v1",
  "inputs": ["clip:music-bed", "clip:dialogue"],
  "nodes": [
    {"id":"detector","type":"highpass","inputs":["clip:dialogue"],"frequency_hz":100},
    {"id":"ducked","type":"sidechain_duck","inputs":["clip:music-bed","detector"],"threshold_db":-30,"depth":"1/2"},
    {"id":"mix","type":"sum","inputs":["ducked","clip:dialogue"]}
  ],
  "output":"mix"
}
```
