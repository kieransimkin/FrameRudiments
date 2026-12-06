# Chunked rendering

FrameRudiments 0.4.10 makes long renders recoverable without changing the
authored frame clock. Projects over 30 seconds use sequential chunks by default.
The planner balances the requested chunk duration, then prefers a nearby cue
from the pinned CUE/LRC structure ledger. Boundaries are start-inclusive and
end-exclusive, covering every project frame once.

![Generated diagram showing cue-aware chunks, replay and final assembly](media/chunked-rendering.svg)

*Generated architecture diagram. It explains the verified pipeline; it is not
a rendered campaign frame or proof of a particular production run.*

## Continuity contract

- Every frame keeps its absolute project number, source time and beat time.
- History-dependent composition and visualiser feedback advance sequentially
  from frame zero. Qualified source-seekable projects can omit prefix painting.
- Resume accepts only an exact project and chunk-plan match. It verifies the
  contiguous completed receipt prefix, chooses the conservative replay or
  qualified seek path below, then writes the first missing chunk.
- Chunks contain H.264 video only, start at timestamp zero and use compatible
  stream parameters. The original programme audio is sliced, repeated and
  faded once during final assembly.
- Final assembly uses FFmpeg's concat demuxer and stream-copies video. The full
  result then receives frame-count, CFR timestamp, codec, dimensions, audio,
  fast-start and full-decode checks. Decoded RGB hashes immediately before and
  after every boundary must match their source chunk frames.

This preserves gap-free playback, source-time alignment and composed frame
continuity. Independently encoded H.264 chunks are not promised to be
byte-identical to one monolithic H.264 encode; decoded seam verification proves
that assembly did not drop, duplicate or alter the boundary frames.

## Low-space pause and resume

Version 0.4.57 makes capacity waiting standard for native render jobs, including
OS-owned background renders. `--min-free-gib` retains its configured free-space
floor; it now pauses below that floor instead of abandoning the active job.
Every paused job checks again after **300 seconds** and resumes automatically
when the required space is available. A check that still finds too little space
starts another five-minute wait. No new scheduling service is required.

![Generated explanation of the storage pause state](media/storage-pause.svg)

*Generated state diagram, not a production screenshot. Focused tests also run
an actual encoded video through a simulated capacity interruption, verifying
unchanged frame order and passing full-decode QA. The five-minute delay is
replaced with a test clock in that fixture; the production delay is 300 seconds.*

The renderer checks before composing each frame and again after composition,
before its checkpoint/encode writes. It stops advancing the source frame and
stops feeding FFmpeg while waiting. The existing encoder can drain its bounded
pending frames, so the free-space floor must include encoder, checkpoint and
status-write headroom. Render quality, audio bounds, lyrics, seeds and feedback
state remain unchanged. The paused interval is excluded from the speed estimate;
the completion ETA is unavailable until rendering resumes.

`render-progress.json` records `state: "paused"`, `phase: "waiting for disk space"`,
the unchanged completed/finalized frame counts, and `storage_wait` fields for
required/free bytes, the 300-second interval and the next check time. Normal
progress heartbeats continue. Cache reservation admission also waits for its
complete allocation, and final assembly waits for the candidate plus the free
floor. Verified cache delivery also checks between copy blocks and retries only
an incomplete destination file after an actual capacity error. Its paused state
is recorded in `work-cache.json`, outside the immutable render tree whose hashes
are being checked. These states are neither successful completion nor artistic approval.

If another writer wins the last-byte race and the encoder actually exits with
an explicit disk-full error, a chunked job uses native resume automatically.
It preserves and verifies its finalized prefix, quarantines the incomplete
chunk, and reconstructs/replays state as required before retrying that chunk.
That recovery may repeat unfinished work; it does not append to a damaged MP4.
Unrelated source, permission and encoder errors still fail with their evidence.

Keep full peak reservations and the original OS ownership policy. A storage
wait does not create disk capacity or authorize deleting other jobs, moving
masters, reducing quality or publishing media. Leave enough scheduler execution
time for both the expected render and capacity waits. Existing frozen runtimes
remain unchanged; adopting this policy for an already-running older runtime
requires a separately verified guard or an explicit recovery boundary.

## Seek-safe resume

Versions 0.4.54 and the compatible 0.4.43.post1 maintenance backport avoid
re-rasterising finalized frames for projects made from
native sprites, text and fog/snow materials, including ordinary native motion,
element transforms and genuine source-time supersampling. The weather engine
reconstructs the same seeded 60 Hz simulation steps on seek; it omits the old
GPU draws, image blends, shutter integration and finishing passes.

The admission rule fails closed. Custom scenes/renderers, external visualisers,
feedback, temporal post effects, effect/vision graphs, word indicators and
unqualified layer types retain complete pixel replay. It does not skip history
merely because an effect has a time parameter. Other material kinds are not yet
admitted. Render quality, dimensions, frame rate and encoder settings stay fixed.

`resume-strategy.json` and the final manifest identify retained frames, skipped
prefix frames and actual replayed frames separately. Aggregate composition
bounds/text states cover only `composition_metadata_scope`; saved prefix
analysis sidecars remain separately hashed and retained. Encoded checkpoints,
all chunk receipts, source checks, full decode, frame-grid QA and decoded seams
still cover the complete assembled video. An ETA measures newly performed work
and remains unknown until the first new frame finishes.

An isolated compatible runtime may relocate the four weather implementation
modules. Admission requires matching metadata, names and hashes, checks both old
and new files, permits no other plan difference, records the relocation and
leaves `plan.json` untouched. A changed module, source, quality option or missing
original file still fails. This does not authorize switching an active job or
upgrading rendering implementations with different hashes.

After an encoding process exits without cleanup, resume can retain that same
job's existing physical final-payload and two margin allocations. The native
runner first acquires the exclusive OS lease, checks every owner/path/budget
field and allocation receipt/size, requires an existing plan and an already
released cache payload, then archives the original status and records adoption.
It performs no replacement allocation. Partial, foreign or mismatched files
are rejected and preserved for inspection. Source/chunk validation still runs
before rendering; this reservation check does not approve the video. Ordinary
failures that already released their reservations use the fresh-allocation path.

The focused real-FFmpeg regression interrupts a native 60 fps render after a
complete chunk, then resumes with 2x spatial and four real temporal samples. It
proves that only suffix frame callbacks run, the saved chunk hash is unchanged,
all decoded frames match an independent reference, and full decode/seams pass.
The [actual native weather demonstration](media/weather.mp4) illustrates the
unchanged effect. A separate before/after visual movie would show identical
pictures; the architecture illustration and execution/pixel checks provide the
useful performance evidence. Host timing is not a universal speed guarantee.

## Fractional frame periods and assembly timing

Version 0.4.24 fixes a final-assembly failure in which every chunk was valid but
the combined file failed the exact frame-rate contract. At 60 fps, one frame
lasts 16,666.666... microseconds. FFmpeg's concat demuxer rescales chunk durations
through microseconds; repeated boundaries can accumulate a small timestamp
offset even though no pictures are missing.

The assembly command now rounds packet presentation and decode timestamps
independently onto the existing project frame grid, and sets each packet's
duration to one frame. Keeping PTS and DTS separate preserves H.264 B-frame
ordering. Video remains stream-copied; there is no video re-encode, duplicated
motion, frame interpolation, audio stretch or relaxed verification tolerance.

The real-FFmpeg regression joins thirteen synthetic eleven-frame H.264 chunks
at 24, 30 and 60 fps. It verifies every decoded timestamp, the full H.264/AAC
decode, exact frame count and fast-start layout through the normal verifier,
then compares every decoded picture with the original chunks. On an affected
FFmpeg 9.0.1 build, the former command fails the 60-fps frame contract; the
corrected command passes with identical pictures. Other muxer builds need not
exhibit the same original rounding failure.

![Measured timestamp error before and after the synthetic 60-fps assembly correction](media/chunk-timestamp-drift.png)

*Actual encoded synthetic fixture measurements, in microseconds. The correction
changes timing metadata while retaining every decoded picture. A moving preview
would not usefully show these sub-frame errors; the measured plot and the
existing chunk architecture diagram provide the relevant visual evidence.*

For a failed older render, preserve its candidate-health record, failure receipt
and finalized chunks before recovery. A repaired assembly must pass the same
full checks and decoded seam comparisons before review eligibility is restored.
An assembly fix does not clear a source-input mismatch or approve creative
output or publication.

## Commands

```powershell
# Automatic for projects longer than 30 seconds
framerudiments render project.json --output render-001

# Force chunking and aim for section cues near 45-second intervals
framerudiments render project.json --output render-001 --chunked --chunk-seconds 45

# Continue the verified finalized prefix after an interruption
framerudiments render project.json --output render-001 --resume --chunk-seconds 45
```

`--min-free-gib` reserves disk space before each new chunk and before final
assembly. An interrupted active chunk is archived on resume; finalized chunks
with valid receipts remain immutable. The shared workflow keeps an invocation
inside Codex unless it is a full-length video or a calibrated preflight predicts
more than 15 minutes. Those two classes use an operating-system scheduler or
service so the render survives the calling application. Decide ownership before
production encoding and never migrate a live render merely because its estimate
changes.

## Regular status

Preflight and render write one atomic `render-progress.json` using schema
`framerudiments.render-progress.v1`. A separate heartbeat thread refreshes it and
flushes the same summary to stderr every 10 seconds even when composition is
still inside one expensive frame. `--progress-seconds` accepts 0.1 through 3600.
The snapshot covers replay, composition, chunk finalization, assembly and QA:

```json
{
  "state": "running",
  "mode": "chunked-sequential",
  "phase": "rendering chunks",
  "completed_frames": 421,
  "total_frames": 873,
  "active_frame": 421,
  "finalized_frames": 360,
  "percent": 48.225,
  "estimated_remaining_seconds": 812.4
}
```

The ETA is derived from observed whole-invocation frame throughput and is not a
guarantee. During resume, `completed_frames` includes replay while
`finalized_frames` identifies the immutable encoded prefix. A failed run writes a
final failed progress snapshot in addition to the authoritative failure and
candidate-health evidence. Monitors should read only this status file, no faster
than the configured heartbeat, rather than repeatedly enumerating frame, chunk or
QA trees and adding disk contention to the render.

## Working-cache placement

Use `--work-cache` with a required `--reserve-gib` estimate to keep checksum-
pinned inputs and the complete high-I/O render tree on a selected fast device.
For a contended final destination, prefer a cache on a different physical device;
drive names and mount points are deployment-specific and do not belong in this
portable workflow. FrameRudiments physically reserves the declared peak plus 2%
at both locations, renders and technically verifies in cache, then performs a
hash/size-verified copy into hidden final-side staging before one directory rename.

On success, the cache job is removed and `cache-promotion.json` remains in the
final output. On interruption, exact chunk state and cache evidence remain while
reservation files are released. Use `framerudiments cache-status --work-cache
PATH --expect-empty` before a new unrelated job and after handoff; a nonempty
cache without a known live owner is a hold for inspection, not permission to
delete it.

Native dependencies may arrive as checksum-pinned `{path, sha256}` records,
including provider implementation modules registered by weather layers.
From 0.4.52 the cache derives a missing byte count before staging, retains it
beside the canonical source identity and completes the live cache reference.
An explicit byte count is still validated rather than replaced; every staged
file must match the pinned hash. The synthetic cache tests cover hash-only
admission, changed source bytes and an incorrect declared size. The architecture
diagram above illustrates this staging boundary; it is not a screenshot of a
particular campaign run.

Newly prepared jobs keep canonical input paths and hashes in `plan.json`,
including dependencies registered during compositor setup. Staged paths are
recorded in `input-cache.json`. A retained job can be checked after moving its
complete cache directory to another cache root while keeping the same final
output path. Plans from older releases still resume at their original cache
location. The [synthetic cache regression](../tests/test_work_cache.py)
checks a relocated cache, an older plan and rejection of a changed asset.

The documentation uses the generated SVG above because chunking and heartbeat
state are execution/evidence contracts rather than an interactive UI. Synthetic
tests exercise the timed heartbeat, encode, interrupt, resume, assemble and fully
decode real video; no private release footage is included.

## Error evidence and candidate health

FrameRudiments 0.4.12 writes `failure.json` with a structured exception record:
exception type and module, a nonempty message, `repr`, causal/context chain,
traceback, a `memory_error` flag, and the active render phase and frame. This
keeps a bare `MemoryError()` distinguishable from an empty or unknown failure.
Evidence collection is best effort under memory or storage exhaustion and
never replaces the original exception in the scheduler log.

`candidate-health.json` is the review gate. Treat a missing health file, any
state other than `technical-QA passed`, or `technical_qa: not-passed` as a hard
hold. The file inventories root candidate/final MP4s and partial chunk files,
marks error-affected artifacts `unapproved-candidate`, and retains the verified
finalized-prefix count separately. A completed file is eligible for attended
review only after automated technical QA; `publication_allowed` remains false
because publication requires separate human approval.

```json
{
  "state": "affected-by-error",
  "affected_by_error": true,
  "phase": "verifying decoded seams",
  "frame": 240,
  "technical_qa": "not-passed",
  "review_allowed": false,
  "publication_allowed": false
}
```

On resume, the prior health record is archived beside the render evidence. A
successful resumed render replaces it with a passed technical-QA record; the
archived failure remains available for diagnosis. The generated architecture
diagram above remains the relevant visual, and the synthetic interruption and
resume integration test provides the executable demonstration. There is no UI
screen to capture without inventing evidence.
