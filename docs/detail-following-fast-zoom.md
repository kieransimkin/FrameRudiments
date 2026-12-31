# Detail-following fast AI zoom targets

When a fast AI zoom target is not explicitly locked, examine the actual
accepted, unblended full field before choosing the next nominal crop.
Use `choose_detail_target(image, nominal_size)`. The deterministic low-detail
risk test uses area-reduced luminance edge strength and visible fraction;
rank nearby supported crops by edge strength plus a small contrast term.
The score recognizes sparse *image detail* rather than identifying semantic
objects. Dark imagery and illuminated fine structure are not rejected merely
for lacking overall brightness. Require sufficient improvement; otherwise
keep the current target. Thresholds and grid are explicit overridable
heuristics, not general creative qualification. Review the actual motif and
select an authored exact crop if appropriate; an explicit authored crop or
locked target is preserved, never optimized over.

The decision binds full and selected unblended crop pixel hashes, exact
integer edges, and actual RGB dimensions. After review, use
`extract_reviewed_target`; the next RasterMoves native job must use this
exact accepted crop, with full world extent equal to that crop's nominal
bounds. Existing RasterMoves `AdaptiveOverscanGeometry` takes the dyadic
child zoom and `decision.anchor` and can extract the same exact integer
pixel crop; pin full native receipt/actual raw file hashes separately.
Never recrop earlier held outputs or reuse descendants generated for
incompatible world coordinates. Preserve original sources and journals.

Construct the physical chain with `plan_detail_following` and its successive
actual target decisions. On the integrated fast renderer, this plan type
automatically chooses the squared quintic log-octave pan between successive
nominal centers. The exact reverse path, endpoint hold and existing beat-first
clock remain intact; use explicit authored pose override unchanged. The
centered legacy plan remains available for locked or previously authored
workflows. Before native descendants or rendering, run
`prepare_detail_following_camera`; the full integrated positive-contribution
viewport proof covers actual fractional shutter samples. Geometry is only
a preflight, not actual native source or artistic acceptance. A too-extreme
or otherwise unsupported proposal holds, rather than clipping a field or
silently adjusting an authored target. Genuine 2x nominal source and one
composite downsample remain required; inherited older integrated field
contributions retain their actual lower native density.

With all real reviewed images, `open_detail_following_compositor` verifies
selected field/crop pixel identities and uses the existing integrated blend.
Review exact native parent lineage and receipts independently; supply a
bounded disk display workspace through the existing integrated workspace
API for large chains. Run unchanged calibrated direct-world clean temporal
checks, actual visual motif review and final encoded proof. The geometric
planner is not a guarantee that stochastic generation or the heuristic
candidate is aesthetically suitable.

For panned plans the historic static broad/fine parent-match taper is centered
on **each field's own declared nominal crop center** in that field's full
pixel grid. It is not a single root-world target clipped to subsequent fields.
Preserve the exact actual backward residual crop and fixed historical taper
constants. Both in-memory and disk-backed routes record this distinct display
profile and each normalized field anchor, preventing old derivative reuse.
Centered historical plans stay pixel-identical. An explicit legacy display
anchor override remains separate from a locked authored crop (whose actual
registered target is used without optimization). Keep source images immutable;
review actual panned crossings before accepting the render.
