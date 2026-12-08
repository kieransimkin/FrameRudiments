# Sprite behaviour mixer

FrameRudiments ships 32 native presets. Each starts from a validated
`sprite-group` recipe, not a hard-coded recording, and its underlying forces
can be independently changed, combined, and animated. The
[atlas](https://kieransimkin.github.io/FrameRudiments/sprite-behaviours/) is
rendered by the existing GitHub Pages workflow.

## Pick a starting point

| Family | Presets |
| --- | --- |
| Local collective motion | `swarm`, `flock`, `shoal`, `school`, `murmuration`, `zonal-school`, `polar-flock`, `morse-mill`, `compact-cluster`, `herd` |
| Targets and flow fields | `scatter-burst`, `beacon-gather`, `ring-orbit`, `counter-ring`, `vortex`, `double-eddy`, `cross-current`, `travelling-wave`, `braided-stream`, `wall-slide` |
| Leadership, formation and routing | `leader-follow`, `procession`, `flight-vee`, `grid-formation`, `diamond-formation`, `spiral-formation`, `orbit-ring-formation`, `follow-the-chain`, `figure-eight`, `ribbon-follow` |
| Rhythmic and predictive | `pulse-swarm`, `crowd-flow` |

Run `framerudiments sprite-behaviours` for the exact fields, legal values,
ranges, predator controls and recipe overrides. For a reproducible sample of
new combinations, run:

```sh
framerudiments sprite-behaviours --generate 128 --seed 42 --output recipes.json
```

The generator blends numeric controls from two different presets and chooses
valid categorical settings, preferring a family's explicit rule settings over
the other family's defaults. It can produce up to 256 different preset pairs
per seed. Results are candidate recipes, not a claim that every hybrid was
auditioned. Copy a candidate's `mode` and `controls` into a
[complete sprite-group layer](sprite-groups.md) with an asset and bounds.
No asset, source or state is fetched by this command.

## Mix the underlying rules

Use group `controls` for default values, and `modulations` with targets
`style.<control>` for saved DanceRudiment matches or peak recordings. The same
controls work on overrides for an individual slot. Blend numeric controls or
use discrete `choices` to switch a mode or policy. Changing a preset supplies
new defaults without resetting the population or replacing explicitly
set/driven controls.

| Layer of behaviour | Tuning |
| --- | --- |
| Neighbour selection | `neighbour_mode`: `metric` uses a radius; `topological` uses the nearest N regardless of their distance; `hybrid` applies both restrictions. Set `neighbours`, `field_of_view` in degrees, and `social_scope` (`all`, `same`, `other`) with per-slot `cohort` tags. |
| Social motion | Mix `cohesion`, `alignment` and `separation` with `zone_weight` (repulsion takes precedence near neighbours, then orientation and attraction), `vicsek_strength` and `vicsek_noise` (local heading consensus with seeded angular noise), and `morse_strength`/`morse_distance` (soft attraction and repulsion). |
| Rhythmic coupling | `phase_rate` sets individual cycles per second; `phase_sync` couples neighbour phases; `beat_lock` attracts phases towards the source beat on `phase_beats`. Use `phase_attraction`, `phase_speed` and `phase_scale` to turn those phases into movement, milling tendency or sprite breathing. |
| Targets and fields | Drive `target_x`/`target_y` (viewport fractions), `target_seek`, `target_flee`, `target_orbit`, `target_radius`, and signed `turn_direction`. Field choices are `uniform`, `vortex`, `radial`, `shear`, `wave`, `saddle`, `eddies`, `channels`. Shape a field with `field_strength`, `field_scale`, `field_phase` and `field_rate`. |
| Leaders and formations | Choose a `leader_slot` and tune `leader_strength`, `leader_distance`, `chain_strength`, `formation_strength` and `formation_spacing`. Formations are `line`, `column`, `vee`, `wedge`, `echelon`, `ring`, `grid`, `diamond`, `spiral`, or `none`. Disabled slots don't follow or lead. |
| Paths | Author a layer-level `route` with 2–64 `[x,y]` viewport-fraction waypoints. `timed` mode follows an arc-length target controlled by `route_phase` and `route_speed` (cycles per beat); `ribbon` finds the nearest point and steers to a signed `route_lookahead` distance along it. Tune `route_strength`, `arrival_radius`, `route_loop`, and `route_leader_only`. A figure-eight is supplied if you don't author a route. |
| Avoidance and edges | Author layer-level circles in `obstacles` as `{"center":[x,y],"radius":0.12}` (radius in short viewport sides). Tune `obstacle_strength`, `obstacle_clearance`, `obstacle_horizon`, and `collision_strength`, `collision_radius`, `collision_horizon` for time-to-closest-approach steering. With a positive `acceleration_limit`, `rule_mix: "priority"` reserves force for obstacle, collision and predator responses. Edge policies: `bounce`, `slide`, `clamp`, `wrap`. Wrapped social neighbourhoods use minimum-image distances. |

The predator clocks, per-group and per-individual controls, beat gates,
direction-facing sprites, and deterministic reconstruction are unchanged.
These are compositing tools, not a calibrated animal simulation. Collision
and obstacle rules are soft steering, not a non-overlap guarantee. Each
layer solves at most 160 sprites; cohorts interact inside a layer, and separate
layers remain isolated. Topological and predictive-collision searches may
scan the full active group. Seeking well into an uncached programme can still
require replay.

## Research and practical adaptations

- [Reynolds, *Boids*](https://www.red3d.com/cwr/boids/) and
  [*Steering Behaviors for Autonomous Characters*](https://www.red3d.com/cwr/papers/1999/gdc99steer.html):
  local separation/alignment/cohesion, arrival, fields, leaders, path following,
  and predicted collisions. The implementation uses independent blendable
  vectors and a priority acceleration budget for animation.
- [Ballerini et al., *Interaction ruling animal collective behavior*](https://pmc.ncbi.nlm.nih.gov/articles/PMC2234121/):
  neighbour rank rather than just distance. The renderer offers both plus a
  bounded hybrid and view cone; its slot count isn't a biological claim.
- [Couzin et al., *Collective Memory and Spatial Sorting in Animal Groups*](https://doi.org/10.1006/jtbi.2002.3065):
  short-range repulsion and longer orientation/attraction zones. The implementation
  interpolates zonal and blended forces instead of trying to reproduce the study.
- [Vicsek et al., *Novel type of phase transition in a system of self-driven particles*](https://arxiv.org/abs/cond-mat/0611743):
  average local headings with noise. The preset adds it as steering rather than
  replacing every velocity with a constant-speed update.
- [D'Orsogna et al., *Self-Propelled Particles with Soft-Core Interactions*](https://journals.aps.org/prl/abstract/10.1103/PhysRevLett.96.104302):
  pairing soft short-range repulsion with longer attraction. The mill preset also
  adds an artistic tangential target, so it doesn't purport to reproduce a
  particular phase diagram.
- [O'Keeffe, Hong and Strogatz, *Oscillators that sync and swarm*](https://www.nature.com/articles/s41467-017-01190-3):
  phase coupling can influence spatial motion; FrameRudiments adds an independent
  source-beat coupling and render-scale output.
- [Nagy et al., *Hierarchical group dynamics in pigeon flocks*](https://www.nature.com/articles/nature08891)
  provides context for leader/follower rules; fixed sprite formations are authored
  choreography. [Khatib, *Real-Time Obstacle Avoidance*](https://journals.sagepub.com/doi/10.1177/027836498600500106)
  motivates additive obstacle repulsion; the compositor adds a finite prediction horizon.
