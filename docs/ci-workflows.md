# Routine CI, release validation, and the public gallery

| Event | What runs |
| --- | --- |
| PR update or push to `main` | Patch validation, Ruff, and one Linux/Python 3.13 smoke job with actual FFmpeg and a pinned-project compositor exercise. Specialist jobs run when their inputs change. No full render matrix or public gallery build. |
| Manually run **FrameRudiments CI** | Full Windows/Linux CPU matrix and native GPU, MIDI and preview qualification at the selected ref. Does not publish or build the public gallery. |
| Push a stable `vX.Y.Z` tag | Full core validation and specialist integration workflows at the tag commit, followed by wheel/sdist admission, clean installed-wheel testing and the existing publication steps. The package job does not rerun the already-passed CPU matrix. |
| Successful release workflow | Build and verify the public gallery from the exact tagged commit of the latest stable published GitHub release. Deploy separately through the existing `github-pages` environment. |

Standalone specialist workflows can still be run manually. A normal feature PR
should add focused regression coverage for its changed area. Broad hardware and
browser qualification is not inferred from passing smoke checks. The installed
wheel, GitHub Release, PyPI and live Pages site are separately observable states.

For manual release recovery, dispatch **Release FrameRudiments** on the actual
version tag (for example, `--ref vX.Y.Z -f tag=vX.Y.Z`), not on a branch. The
workflow verifies the selected commit against tag, version and `main` ancestry
before calling any validation jobs; existing release assets are not overwritten.

The gallery runs from the default branch so the existing main-only Pages policy
still applies. It verifies the release workflow's source receipt against the
published GitHub release, checks out the tag rather than rendering `main`, and
rechecks latest-release status before deployment. Replaying an older release
does not replace a newer gallery. Runs and tags created before this policy do
not have the new gallery handoff artifact. Ordinary CI does not wait for Pages; a gallery
failure does not turn a published package back into a candidate. To diagnose a
specific scene without a release, run the generator or qualifier documented for
that scene. All media and verification checks remain in the release gallery.

Native setup and qualification have [separate time budgets](ci-setup-budget.md).