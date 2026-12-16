# Live asset monitoring

FrameRudiments starts its own authenticated Socket.IO service when a generation
operation starts. The released VibeFlow package owns the transport, heartbeat
supervisor and desktop archive; FrameRudiments identifies itself as a separate
producer even when RasterMoves is running inside the same process.

- Windows: `\\.\pipe\FrameRudiments-<PID>`
- Linux/macOS: `/tmp/rastermoves-<UID>/FrameRudiments-<PID>.sock`

The account-private registry and singleton tray are shared with RasterMoves.
The existing `moves` group delivers generated PNG bitmaps and registered zoom
fragments. The `assets` group delivers exact file bytes via the `asset` event:
`begin`, contiguous binary `chunk` packets, then a SHA-256-verified `end` (or
`abort`). Each asset carries producer, instance, job, optional workflow,
sequence, name, media type, kind and stage. VibeFlow 0.2.0 archives files of
arbitrary formats, not just PNG. See the [VibeFlow repository](https://github.com/kieransimkin/VibeFlow).

The first-party render pipeline publishes completed/preflight frames, encoded
checkpoints, PNG posters, subtitles, verified video chunks and final videos,
JSON documents and receipts. EXR, OTIO, USD preview, generated demos, video
adapters, flame atlases, vision batches, GStreamer output directories and the
continuous generative zoom writers use the same API. Native subprocess output
is published only after its committed output boundary. Other asset writers
can use the explicit file/bytes/bitmap functions below; files merely opened as
inputs, runtime scratch, and unrelated files are not monitored. Cache contents
and individual internal tensor/layer operations are not universally intercepted.

```python
from framerudiments.asset_ipc import asset_job, asset_file, asset_bytes, asset_bitmap

@asset_job("generate-asset")
def build(output):
    output.write_bytes(b"example asset")
    asset_file(output, kind="data")
```

Call `asset_file` after closing/flushing and committing a generated file, or
`asset_bytes` with an immutable in-memory attachment. `asset_bitmap` is the
existing spatial bitmap path; use it for tiles, rendered frames and image
workflow geometry. `asset_directory` is reserved for new atomically committed
output directories, not input or cache directories.

No TCP listener, external upload, global filesystem interception or model
weights are involved. Discovery is asynchronous; start VibeFlow before a job
if every early output matters. Transfers apply bounded backpressure and can
increase render time and local disk usage, especially when archiving every
frame. No-subscriber publication does not read files or encode images. An IPC
or archive failure does not invalidate the renderer's output. There is no
replay guarantee. Set `VIBEFLOW_AUTOSTART=0` on headless renders: the
producer still registers its local socket but does not start the desktop
tray. `FRAMERUDIMENTS_ASSETS=0` suppresses file and byte attachments only;
it does not stop the socket or generated bitmap events. This separation
requires the corresponding VibeFlow producer update.

FrameRudiments remains MIT-licensed; VibeFlow is an independently distributed
GPL-3.0-only dependency. Verify the exact VibeFlow release before updating the
producer dependency, and retain applicable distribution license obligations.

For a custom streaming MP4 renderer, wrap the job in
`@asset_job("render-name")` so the tray can subscribe during encoding.
Write to a staging path next to the requested output, then call
`framerudiments.video_adapters.finalize_staged_mp4`. It checks dimensions,
frame count, timestamps and a full independent decode, promotes the file
to its final name and publishes one final video asset to VibeFlow. A
failed encode or validation never emits a final-video event. The local
tray must be subscribed to receive the asset; delivery is best-effort.

## Recover a missed zoom

FrameRudiments requests VibeFlow startup when a producer starts. A
registered endpoint alone cannot confirm a live subscription. A sandbox
or a separate desktop can prevent the startup lock or pipe from opening.
Leave account permissions intact. The desktop producer can replay outputs
through the ordinary VibeFlow service.

1. Create a private, empty, ordinary folder accessible to both processes.
   Set `FRAMERUDIMENTS_ZOOM_OUTBOX` to its absolute path in the render
   process. Use one folder per trusted job. Allow extra space for each
   queued PNG and MP4. Leave the variable unset to avoid offline copies.
2. On the signed-in desktop, run
   `framerudiments-zoom-tray /absolute/path/to/folder --watch`.
   This requests tray startup and waits for bitmap and asset subscriptions.
   Omit `--watch` for a single pass. Stop watching with Ctrl+C.
3. Check the confirmed archive IDs and the tray's popup setting. A
   subscriber can archive events while notifications are paused.

The queue covers final registered zoom images up to 16 megapixels and
completed MP4 exports up to 512 MiB. A dedicated render process should
set this option because all its completed MP4s are eligible. It excludes
model intermediates and input paths. `FRAMERUDIMENTS_ASSETS=0` disables
offline copies. Directly subscribed channels stay live.

Use a unique workflow ID for each job. Keep each node tied to one final
image. The desktop checks workflow identity and decoded pixels or the
movie SHA-256 before replacing queued payloads with small .sent receipts.
If the process stops, inspect the partial queue and archive before resuming.
Only remove a stale .zoom-replay.lock after confirming its owner has exited.
Do not load an outbox from an untrusted source.
