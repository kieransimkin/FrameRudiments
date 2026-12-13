# Rigged sprites

Use a `rigged-sprite` layer to animate rigid cutout art attached to a
two-dimensional bone hierarchy. Author the head, torso, arms, legs, hands and
feet as separate pinned RGBA assets. Parts can share a bone, so eyes, props or
a halo can follow a head or hand without duplicating the joint animation.

```json
{
  "id": "actor",
  "type": "rigged-sprite",
  "position": [480, 540],
  "x": {"keys": [{"time": 0, "value": 0}, {"time": 2, "value": 160}]},
  "bones": [
    {"id": "body"},
    {"id": "upper-arm", "parent": "body", "offset": [23, -56],
     "rotation": {"keys": [{"time": 0, "value": -25}, {"time": 0.5, "value": 20}]}},
    {"id": "forearm", "parent": "upper-arm", "offset": [0, 31], "rotation": 25}
  ],
  "parts": [
    {"bone": "body", "asset": {"path": "torso.png", "sha256": "<hash>"},
     "pivot": [40, 76],
     "variants": {"alternate": {"path": "torso-alternate.png", "sha256": "<hash>"}},
     "variant_keys": [{"time": 1, "variant": "alternate"}]},
    {"bone": "upper-arm", "asset": {"path": "upper-arm.png", "sha256": "<hash>"},
     "pivot": [9, 4]},
    {"bone": "forearm", "asset": {"path": "forearm.png", "sha256": "<hash>"},
     "pivot": [8, 3]}
  ]
}
```

The single root has no parent. Bone offsets use local output pixel units.
Positive rotations turn counter-clockwise, with x pointing right and y
down the screen. A child inherits the parent's translated and rotated
coordinate frame. Its own angle rotates its attached art and its children
around the child joint. List parts back to front, independently of bone order.

`position` is the layer origin. Optional `x` and `y` values animate the
layer offset in output pixels. Each of those channels and a bone's
`rotation` accept a constant or a native keyframe envelope. Key times use
canonical source seconds, including when rendering an excerpt. Each key
accepts the established `linear`, `hold` or `smoothstep` easing. Angles
interpolate as authored signed degrees. The first and last values hold
outside their keyed range. Optional `start_seconds` and `end_seconds`
bound the layer on the same clock, with an exclusive end.

Each sprite's `pivot` specifies its anchor in source-image pixel coordinates
from the top left. Variants use that same pivot. Put seam overlap in the
art where two body-part sprites meet. A stepped `variant_keys` entry changes
only the image on that part. Use the same key time on multiple parts to
switch an outfit together. Body or clothing variants can widen painted
silhouettes while the rig's limb lengths and other parts stay fixed.

The layer uses the shared fractional RGBA sampler and evaluates its pose at
the requested time. It supports arbitrary seek order. Rigs use one to 128
bones and up to 256 parts. Pinned inputs and the decoded-pixel budget apply
during project preparation.


![Actual native FrameRudiments frame showing a synthetic cutout character with separate limb sprites](media/rigged-sprites.png)

[Play the silent 60 fps synthetic rig demonstration](media/rigged-sprites.mp4). The torso and thighs change image variants during the walk while the head and shoes keep their original assets. The colours and simplified shapes make the shared pivots and back-to-front rendering visible.

## March in both directions

![Left-facing clockwork bird rendered from right-facing artwork](media/profile-turn.png)

[Play the silent 60 fps example](media/profile-turn.mp4). The bird travels right, turns at the right edge, travels left and turns again at the start. Rebuild with [the example script](../scripts/render_profile_turn.py).

Add these fields to a rigged sprite with a right-facing walk. Repeat the same forward joint cycle on both legs of the trip and cut to the opposite full-width profile on the planted frame. Omit `duration` for this default.

```json
{
  "source_facing": "right",
  "facing": "right",
  "x": {"keys": [
    {"time": 0, "value": 0}, {"time": 1.6, "value": 380},
    {"time": 3.2, "value": 0}
  ]},
  "facing_keys": [
    {"time": 1.6, "facing": "left"},
    {"time": 3.2, "facing": "right"}
  ]
}
```

`source_facing` describes the art and defaults to right. Initial `facing` defaults to the source. Both accept left or right. A difference reflects the character about the current root joint, including offsets, rotated parts, swapped drawings and attached props. Draw order and world travel stay unchanged. Keep readable text on its own layer.

Each of up to 128 keys starts at an absolute source time in seconds. Use increasing times and nonoverlapping intervals. Zero or omitted duration switches instantly. A positive duration requires a different target. It eases the projected width down to 15%, swaps sides halfway and opens back up. Reserve this squeeze for an explicit request. For an animated reversal use dedicated artwork rendered for that character. End the outgoing layer at the first reversal frame, play the registered sequence once at its intended cadence, then start the opposite profile on the exclusive end frame. Match the root, ground contact and silhouette at each handoff. Without that sequence use the cut.

`facing_scale(seconds)` returns signed width relative to the art. `pose(seconds)` returns projected joint positions and handed angles in degrees. For a local marker, rotate the offset by the original bone angle, multiply its resulting X by signed width and add the projected joint. The turn leaves height unchanged. Hold the root over a gathered stance or compensate a planted foot during the pivot. Verify both feet and grips through the change.
