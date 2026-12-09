# Motion Paint

Glowing colour is deposited in bright moving regions of prepared footage.
Signed pixel motion carries the existing paint into the next frame before it
fades and before fresh paint is added. This is different from translating a
whole feedback layer or fading a stationary afterimage. The [gallery compares
both methods](https://kieransimkin.github.io/FrameRudiments/motion-paint/)
on the same original animated plate, with the same *Star Lights Glow
(Mystery Liquid Kick)* signal and the same exposure. The low-band injections
come from a pinned StemLab master recording, not an isolated drum stem.

## Prepare a shot

For offline flow estimation, install `framerudiments[motion_flow]`. The
renderer itself only needs `framerudiments[materials]` when given prepared
inputs. No OpenCV model, network service or live capture is used by the
compositor.

Create a small RGB PNG proxy of **one continuous shot**, at the frame rate
you want for paint. For example, from a suitably trimmed input:

```sh
mkdir plate
ffmpeg -i shot.mp4 -vf "fps=24,scale=320:240:force_original_aspect_ratio=decrease" -pix_fmt rgb24 plate/%08d.png
python -m framerudiments.sonic_club_footage plate --fps 24
python -m framerudiments.sonic_motion_flow plate/frames.json vectors
```

Use the ordinary frame manifest, plus the generated `vectors/flow.json` and
`vectors/backward.f16`. The estimator uses
[OpenCV Farneback](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html)
in both directions, suppresses inconsistent or out-of-bounds estimates, and
writes signed backward vectors in current-frame pixel units. The sidecar pins
the exact footage manifest. Frame zero has all-zero vectors. The renderer
rejects mismatched footage, dimensions, direction, sizes, non-finite vectors,
and displacements beyond 64 pixels per plate step. The limits are 98,304 grid
pixels and 128 MiB of vectors; trim or scale the shot if needed. Camera cuts,
occlusions and large displacements are not guaranteed to track; this is
estimated image motion, not object tracking or geometry.

## Add the layer

```json
{
  "type": "sonic-visualiser",
  "id": "paint",
  "mode": "motion-paint",
  "bounds": [40, 160, 1040, 920],
  "palette": ["#ffbe96", "#b351ee", "#48518b", "#fff4b8"],
  "motion_paint": {
    "footage": {"path": "plate/frames.json", "sha256": "<frames manifest hash>"},
    "flow": {"path": "vectors/flow.json", "sha256": "<flow manifest hash>"},
    "transport": 1,
    "half_life": 0.45,
    "deposit": 0.22,
    "peak_gain": 0.76,
    "peak_release": 0.16,
    "threshold": 0.22,
    "motion_floor": 0.2,
    "plate_gain": 0.65,
    "show_footage": true
  }
}
```

- Set `transport` to 0 for the fade-only control or up to 2 for an exaggerated
  flow. `half_life` is seconds and applies equally in both modes.
- `deposit` controls baseline paint, `threshold` its luma threshold, and
  `motion_floor` its pixel-motion threshold. The same emission mask is used
  even when transport is off. Disable `show_footage` for transparent paint,
  or change `plate_gain` to vary the visibility of the original plate.
- For beat-like pulses in deposition, use the usual pinned layer `peaks`
  input. Optionally list `peak_lanes` to choose which peak names drive it.
  `peak_gain` controls the extra paint, `peak_release` its decay. This does
  not quantize the peaks to the beat grid or alter the soundtrack.
- Plate frame zero starts at the project's first source sample; the CFR plate
  must cover the entire audio excerpt. Only observed past/current plate frames
  are used. Output frames between plate updates hold the same paint; each
  excerpt repeat starts empty and cold seeks reconstruct deterministically.
  Output aspect ratios contain the footage and paint together (no independent
  crop or vector rescaling).

The gallery tests shared peak envelopes, distinct paint histories, exact
frame mapping and seeks, and identical encoded soundtrack between native
widescreen and portrait. A known-translation test checks both the signed
optical-flow direction and the renderer's fractional-pixel transport.
