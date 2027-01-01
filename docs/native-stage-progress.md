# Verified native-stage VibeFlow progress

Use FrameRudiments as the parent workflow producer for durable native
structure, detail, field assembly and field review stages. RasterMoves
performs model inference and publishes its own regular outputs. When a
long-running worker writes native receipt checkpoints instead of calling
the standard RasterMoves orchestration API, the supervising
FrameRudiments workflow must report its actual verified progress using
the existing VibeFlow transport. Do not start another tray, copy large
preview images, issue a separate native call, replay completed work, or
claim that an IPC queue drain is a tray acknowledgement.

After validating the source plan, attempt identity, every contiguous
terminal receipt and the corresponding image/hash, publish the current
snapshot. The receipt vector must be the genuine ordered SHA-256 values
of receipts verified by the owning supervisor, not values manufactured
by the telemetry layer. For example, the structure below is illustrative;
replace every placeholder with the real SHA-256 value:

```json
{
  "schema": "framerudiments.verified-stage-progress.v1",
  "plan_sha256": "<actual frozen plan SHA-256>",
  "attempt_sha256": "<actual owner attempt identity SHA-256>",
  "stage": "detail-native",
  "subject": "Registered overscan depth 8",
  "maximum": 299,
  "receipt_vector": ["<verified terminal receipt SHA-256>"],
  "state": "running"
}
```

Use `python -m framerudiments.native_stage_progress snapshot.json` to
inspect the exact event, or add `--publish --flush` to send the current
measured checkpoint through VibeFlow. In-process orchestration calls
`publish_verified_stage(snapshot)`. Send stage-start (empty vector),
new verified checkpoints, and a terminal completion only once every
required receipt is present. The stable plan/stage/attempt identity and
count-derived monotonic revision mean a recurring checkpoint update
belongs to the same card; a genuinely new attempt has a new identity.
Coalesce fast tiles at real batch boundaries, never announce historical
stages as if they were running now.

`structure-native` and `detail-native` completion only means the native
tiles are verified. Assembly and visual/technical review remain. Report
`field-assembly` separately. `field-review` has exactly one accepted
field receipt; it can complete only when the actual review is accepted.
The caller must still publish any newly accepted final file through
the existing asset publisher after its writer closes. This helper
does not read any private input media, infer acceptance, generate copies,
or replace the renderer's ordinary notifications. Transport failure must
not invalidate an otherwise verified render.

The standard fast-zoom starting recipe still uses FrameRudiments camera
and layer orchestration, RasterMoves generation, and the normal VibeFlow
asset and cue API. This receipt adapter is for durable native workers whose
verified checkpoints were previously invisible to the tray.
