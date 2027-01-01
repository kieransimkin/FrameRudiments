# Source-aware particle fragment reference

Five installed Filmora descriptors (Base Particle Dissolve, Particle Emit,
Sandstorm Text, Beam Particle Converge, Beam Particle Dissipate) now have
native graph comparisons. The installed GUID and descriptor SHA are checked
at catalogue lookup. Existing free-particle emitter functionality remains
the reusable simulation/emission layer; this new layer-transition style
owns a distinct operation: releasing disjoint cutouts of a supplied plate.

`particle_drift` uses the existing source-layer transition dispatch and
alpha-correct fractional placement. A bounded grid partitions source
coverage; each cell receives a seeded analytic release point and motion.
Unreleased cells are composited exactly at source coordinates, released
cells shrink/drift with wind and independent scatter. Source pixels are
never also left behind as duplicates. Final endpoints are exact input and
clear. No optical-flow history, RNG stream state, wall clock or external
assets are needed. All ordinary numerical controls are reusable graph
parameters, including fragment size, normalized wind, scatter, stagger,
shrink and progress; count budget and seed are fixed authored topology.
Existing beat-based transition drivers control normalized progress.

The native count budget (1–4096, default 1024) explicitly bounds work:
the effective cell size increases if necessary to satisfy it. The vendor
500,000/150,000 particle defaults are not claims of exact particle counts.
The Beam stages reuse the prior explicit beam path plate and reverse the
fragment progress for convergence. Particle Emit and Sandstorm Text
require an explicit keyed text/subject plate. Sandstorm uses the existing
outer-glow node on its intermediate fragment output.

Comparisons interpret observed sizes and wind controls in native reference
units; vendor lifetime/count units, exact particle behavior, original
duration, proprietary shader and 3D behavior are unverified. The
`particle_drift` optical recipe demonstrates a generic source-fragment
effect.
