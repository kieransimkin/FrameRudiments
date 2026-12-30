# FrameRudiments development

Read README.md, docs/project-format.md and docs/extraction.md first. Preserve
source audio/clock identity and separation of technical QA from perceptual
approval. Use released DanceRudiments APIs and saved StemLab outputs; do not
copy movement definitions or DSP. Keep creative scene decisions in adapters.

Update README and relevant docs with feature changes. Add focused regression
coverage and run it locally through `scripts/Invoke-Tests.ps1` with the needed
FFmpeg/font integration. GitHub CI runs smoke and relevant specialist checks on
routine changes. The full CPU, platform and required native/GPU matrices run on
the exact release commit; full core CI can also be requested manually. Run a
local full suite only for an explicitly diagnosed whole-suite or
environment problem. Run ruff, build wheel and sdist, and smoke-test the installed
wheel before a release. Keep credentials,
private media, song text, local paths and campaign evidence out of distributions.
Respect immutable tags, public deployment gates and explicit name ownership.
Submit focused improvements to https://github.com/kieransimkin/FrameRudiments/pulls.
Validate exact-head CI and immutable matching releases; do not rewrite tags or
assets. GitHub and PyPI publication are separately verified states. Website:
https://kieransimkin.co.uk/danceflow/.

Future v* tags publish automatically after CI. Keep the pypi environment free
of human reviewer gates; preserve tests, source/tag identity, checksum validation
and immutable assets. New publication destinations still require user authority.

## Prefer musical timing when BPM is known

For authored blend, transition, fade, hold, cue, animation and camera durations
prefer beat-based timing whenever a justified BPM or pinned beat map exists.
Use explicit beats (including rational fractions), DanceMoves ticks (16/beat)
or DanceRudiments pips (64/beat), not assumed MIDI ticks. Resolve variable tempo
at the event boundary on the existing source/output clock; preserve already
authored numeric seconds/frames, exact sample clocks and immutable jobs. Use
clock time for genuinely physical shutter, analysis or resource timing, or when
there is no justified musical grid. Do not infer a BPM or replace a known map
with a constant average. See `docs/project-format.md#explicit-musical-timing`.

## Full ecosystem and release preflight

Before every new workflow run, check the latest stable official release and observe the actual runtime used by the job. Follow [the shared preflight](https://github.com/kieransimkin/DanceFlow/blob/main/docs/workflows/release-preflight.md) and this project's [people-and-agent guide](docs/ECOSYSTEM.md). Review the complete relevant capability inventory rather than only a familiar command. Consider every DanceFlow component against the actual task; use and compose all applicable supported capabilities, and improve a concrete reusable gap in its canonical repository. Record why existing capabilities suffice when no change is justified. No catalogue checklist expands the task, authorises model downloads/training, or proves integration. Preserve exact source/package identity, clocks, model-local storage, privacy, costs, immutable releases and separate deployment gates.

## Preflight temporary-directory access

Before any long, costly, model-backed, media-rendering, build, test, packaging or release command that creates private or atomic temporary directories, run a disposable preflight with the exact runtime, user or sandbox, and intended output parent. The probe must create a unique directory, write and read a file, atomically rename it, then remove the file and directory.

Keep temporary data and caches under the owning project on `Z:`; model weights and model-specific caches remain under that project's ignored `models/`. If the probe returns `WinError 5`, access denied, a rename failure or a cleanup failure, stop before the expensive command. Preserve the exact error and use the documented narrowly approved unrestricted recovery from the outset only when the task requires it. Use a fresh output directory and do not repeat the already-failing full job in the restricted shell.

After any unrestricted recovery, verify that the final output is readable and writable from the normal managed environment. If it is not, copy the completed bytes into a pre-created project-local directory that passed the probe, verify hashes, and retain the original failure and recovery evidence. Do not edit global ACLs, switch caches to `C:`, terminate unrelated processes or claim the underlying permission problem is fixed. Repositories that own temporary-directory creation should provide and test a reusable preflight helper rather than relying only on this instruction.

FrameRudiments pytest runs must use `scripts/Invoke-Tests.ps1`. On Windows it
preflights and creates one unique owned `--basetemp` below Local AppData, avoiding
stale `%TEMP%` and workspace/sandbox ACL inheritance; elsewhere it uses the
project-local fallback. It removes that exact tree in
`finally` immediately after pytest exits, including failures. Keep diagnostic
text in the console or durable logs; do not retain generated pytest trees as
evidence. A cleanup failure is a failed workflow and must be reported before a
later substantial test, build or render starts.

## Observable long-running operations (shared DanceFlow standard)

- Treat every remote-host operation (including loopback services), model load/download/inference, CPU/GPU-heavy task, large disk scan/copy/hash/archive, subprocess, and retry/polling wait as potentially slow. Announce the actual phase before starting; emit elapsed-time heartbeats during indeterminate waits (aim for 10–15 seconds), and real byte/item/frame/step counts when known. Do not fabricate percentages, ETAs, or completion.
- Preserve existing native progress callbacks and job IDs. CLI progress belongs on stderr (or the documented opt-in diagnostic stream); MCP/JSON stdout remains protocol-only. GUI work must stay off the UI thread, marshal progress safely to the UI, display a meaningful phase and elapsed time, and expose cancellation only where supported. Stop heartbeat/timers on success, failure and cancellation.
- Report the safe service/operation, retry attempt, reason/status, remaining deadline and next delay when applicable. Never log credentials, signed URLs, request bodies, private input names or raw sensitive upstream errors. Preserve explicit network/model/paid-use consent, bounded retry/timeouts and cancellation; never add an automatic retry of a billable or non-idempotent request merely to report progress.
- Keep durable artifacts, exact source/runtime identity, review and registry gates distinct from progress. Reuse the canonical component APIs and project-local ignored model caches. Before expensive temporary-file work, verify create/write/read/rename/delete in the intended parent under the actual runtime; do not weaken security settings or move existing caches silently.
- Update README and relevant tests for behavior changes. Use synthetic/mocked slow operations to verify early progress, monotonic elapsed time, clean machine-readable output, and truthful success/failure/cancellation. For GUI changes verify real rendered feedback and responsiveness where the host is available; distinguish unverified host acceptance from passing unit tests.
