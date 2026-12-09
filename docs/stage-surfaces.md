# Stage Map: offline display exports

Map one pinned FrameRudiments visual master onto up to eight independently
addressed screens. The [gallery](https://kieransimkin.github.io/FrameRudiments/stage-map/)
uses Pressure Emblem on a centre screen and two angled wings. The preview
shows the screens in perspective; the screen feeds themselves are flat,
rectangular MP4s at the declared pixel sizes. The preview is the only
output that carries the source soundtrack.

Install `framerudiments[materials]` for the projection math and have FFmpeg
and ffprobe available. Put this layout alongside a rendered master:

```json
{
  "schema": "framerudiments.stage-layout.v1",
  "source": {"path": "master.mp4", "sha256": "<full master SHA-256>"},
  "preview": {"size": [1280, 600], "background": "#10182c"},
  "surfaces": [
    {
      "id": "centre", "label": "Centre screen", "size": [896, 504],
      "crop": [0, 0, 1, 1],
      "quad": [[0.278, 0.18], [0.724, 0.18], [0.724, 0.714], [0.278, 0.714]]
    },
    {
      "id": "left-wing", "label": "Left wing", "size": [256, 448],
      "crop": [0.20, 0, 0.48, 1],
      "quad": [[0.07, 0.25], [0.241, 0.16], [0.241, 0.76], [0.07, 0.68]]
    }
  ]
}
```

```sh
python -m framerudiments.stage_surfaces layout.json stage-output
```

- `crop` is the normalized source rectangle (left, top, right, bottom).
  It fills the screen resolution, so choose a matching crop aspect ratio if
  you want undistorted content. Optional `mirror: true` flips that screen only.
- `quad` is normalized within the stage preview, in top-left, top-right,
  bottom-right, bottom-left order. It controls perspective placement in the
  preview, not projector calibration metadata. Later surfaces cover earlier
  ones in overlaps; this is not edge blending.
- Input is a local zero-origin CFR master: one unrotated video and either no
  audio or one zero-origin AAC soundtrack of matching extent. Fractional rates
  such as 30000/1001 are allowed if actual presentation timestamps agree.
  Sources are bounded to 36,000 frames and outputs to even dimensions within
  the aggregate pixel budget. Variable frame rate is rejected rather than
  silently converted or padded.
- Use a new output folder. Once encoding and independent clock checks pass,
  it contains `preview.mp4`, one silent MP4 per surface, a numbered calibration
  still, a preview poster, and an evidence receipt. The preview stream-copies
  audio and verifies the decoded PCM hash. Every output is checked against
  the source's frame count and exact presentation clock.

No display device, venue connection, DMX, live timecode, colour calibration,
edge-blending or hardware playback is used. See
[Resolume’s Advanced Output documentation](https://resolume.com/support/en/advanced-output)
for the distinction between stage layout and live venue output.
