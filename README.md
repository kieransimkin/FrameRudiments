# FrameRudiments

[Third-party project conversion](docs/project-importers.md) adds experimental Filmora WFP inspection (including real 15.4.2 timeline graphs), scoped media relinking and reference metadata audits, strictly bounded native conversion candidates including forward 1x exact-clock video trims with bounded sequential decoding, exact-sample PCM mix preparation and decoded audiovisual parity comparison. Static PIP opacity includes validated empty keyframe containers. Source and canvas effects preserve authored order via the native effect graph, including pinned LUTs. Still source mattes also use pinned native graph inputs; optical controls may use pinned programme audio analysis. Real Filmora output parity remains unqualified.

[Native audio effect graphs](docs/audio-effect-graph.md) support clip and master PCM processing, parallel signal paths, and sample-accurate musical automation.

[Simulate a lava lamp in any alpha mask and cast its light onto a room](docs/lava-lamp.md).

[Track a named subject with SAM](docs/sam-matte.md) anywhere in an effect graph.
Reuse its moving alpha mask on another layer or invert it to treat the background.
[AI detail without zooming](docs/ai-redetail.md) takes an image and optional
masks. [Source structure guidance](docs/rastermoves-zoom.md#keep-the-existing-image-structure)
uses Canny edges, or Tile plus Canny, in both AI detail and AI zoom. The
**Keep source structure** editor lets you choose independent guide weights
and denoising windows. Guides follow each pass's actual image and crop, including
fixed backgrounds and deeper zoom levels. This source feature requires the
RasterMoves 0.9.1 tiled-refiner update; existing projects retain their Tile route.
[Reimagine a background](docs/ai-redetail.md#reimagine-a-background)
with a prompt, keep the generated image fixed behind a moving subject and
fade its strength, structure and detail at different rates.
[Animate two prompts and control the seeds independently](docs/ai-redetail.md#generate-between-prompts)
to keep large shapes still while the fine texture changes. A
[fractional seed](docs/ai-redetail.md#change-texture-while-keeping-the-shapes)
such as `1842.5` generates a new image halfway along the noise path
between seeds 1842 and 1843. Use
[Crossfade](docs/ai-redetail.md#crossfade-two-masks-or-images) to blend any two
images or masks with keyframes or DanceRudiments.
[Watch the 60 fps texture comparison](docs/media/ai-redetail.mp4).

![Graph editor showing the same scene connected to SAM and AI detail, with SAM driving the mask port](docs/media/sam-wiring.png)

![Input, independent upscaling and motion-tracked reconstruction of the same skyline](docs/media/ai-redetail.png)

[Optical effects, transition examples and speed keyframes](docs/optical.md)

[Browse 421 editable graph recipes](docs/optical.md#editable-graph-library) or
[watch the six-second study](docs/media/optical-library.mp4). Version 1.9 adds
soft shape masks, title motion, lighting, colour looks and beat-timed joins.

![Heart tunnel, violet shock, powder burst and spinning zoom at midpoint](docs/media/optical-library.png)

[Live asset monitoring](docs/asset-ipc.md) publishes generated frames and files
through FrameRudiments' own authenticated local Socket.IO endpoint to
[VibeFlow](https://github.com/kieransimkin/VibeFlow). The existing zoom-fragment
workflow uses the RasterMoves Python package for its optional raster detail integration.
Use matching VibeFlow producer/tray versions (0.3.4+ for stable progress cards);
headless production retains the producer socket with `VIBEFLOW_AUTOSTART=0`.
An older running tray may have a different local registry; upgrading source code
alone does not verify desktop delivery. Notifications are best-effort and never
replace output verification.
[Depth-tree keyframes](docs/rastermoves-zoom.md#branch-the-depth-tree-with-a-model-keyframe)
change RasterMoves settings for deeper zoom detail without replacing parent images.
[Beat-synced AI camera flights](docs/rastermoves-zoom.md#choreograph-the-camera-to-the-beat)
combine a keyframed flight with native DanceRudiments zoom pulses and pan.
[Registered overscan fast zoom](docs/rastermoves-zoom.md#registered-overscan-fast-zoom)
is the native path for new fast AI zooms with real 2× world-overscan depth
images. It preflights every fractional camera viewport before whole-view
scale blending and integrates continuous 216° exposure with gradual sharp
apex/hold recovery. Existing integrated, tiled and frozen projects are unchanged.
[Integrated zoom](docs/rastermoves-zoom.md#integrate-the-levels-of-a-fast-zoom)
is the default for planned, opaque 2× stacks with a fixed anchor. It reveals
fine texture gradually and keeps the wide view steady between branches.
Set `rastermoves_zoom.lod_reveal` to `"coverage"` for the previous area blend.
[Watch the 60 fps comparison](docs/media/integrated-zoom.mp4).

For native structure/detail generation running in a separate durable worker, use the [verified native stage progress publisher](docs/native-stage-progress.md) at its real receipt checkpoints. FrameRudiments owns parent-stage notifications; completed native tiles are not yet an accepted layer.

![Fixed and integrated zoom showing the centre of a synthetic amber ornament](docs/media/integrated-zoom.png)
Each change restarts the strength ramp on the first new child depth.
[Deep Plateau 75](docs/rastermoves-zoom.md#plan-a-plateau) pairs a 5–75%
structure ramp with a 50–75% detail ramp and four more doublings at peak.
Use its curved option for a faster start. For isolated renders, the
[desktop replay command](docs/asset-ipc.md#recover-a-missed-zoom) can recover
finished images and videos without running the model again.

[Procedural imagery](docs/procedural-imagery.md) extends the compositor's
fractal palette and adds deterministic 1D, 2D and 3D cellular automata. The
[gallery](https://kieransimkin.github.io/FrameRudiments/procedural-imagery/)
compares twenty-nine fractals and forty-one cellular treatments, including
authored seeds, root basins, rotating voxel fractals and reaction–diffusion.
[Beat choreography](docs/procedural-imagery.md#beat-choreography) locks repeat
cycles to the song and lets saved peaks and native motions inject cells.
Use swing and accent patterns, or give each song section its own look with
[cue-triggered cuts and fades](docs/procedural-imagery.md#give-each-song-section-its-own-look).
[Timed rule changes](docs/procedural-imagery.md#change-the-rules-without-clearing-the-simulation)
change how existing cells evolve without clearing the lattice.
[Orbit traps](docs/fractal-library.md#orbit-traps) reveal detail inside escape-time
and root-basin fractals, with shapes that can move to the beat.
[Magnet, Phoenix and Spider maps](docs/fractal-library.md#rational-and-memory-bearing-planar-maps)
add new parameter and Julia-plane views.
[3D volume studies](docs/fractal-library.md#folded-bulbs-quaternion-parameters-and-3d-lattices)
add folded bulbs, quaternion parameters and periodic lattices, with smoothly swept slices and slabs.
[Camera flights](docs/fractal-library.md#camera-flights-pan-and-zoom)
keyframe pan and zoom, with beat and peak modulation for fractals and any rendered node.
[Deep bitmap zoom](docs/project-format.md#deep-zoom-on-large-bitmap-images) reads source-detail tiles instead of enlarging a preview, even for gigapixel mosaics.
[RasterMoves deep raster zoom](docs/rastermoves-zoom.md) supports streaming detail beyond the native pixel limit and fixed-camera depth stacks. Locked views default to whole-frame upscaling, structure-and-detail refinement, and opacity driven by how much of the frame each level covers. See the [Christmas Tat zoom project](examples/christmas-tat-zoom/). The [fixed-depth pan example](examples/raster-pan/) retargets overlapping crops after a 32× zoom. [Keyframed pan and zoom](docs/rastermoves-zoom.md#plan-depth-coverage-from-a-keyframed-camera) plans the needed tiles at each depth automatically. The [continuous Christmas Tat flight](examples/christmas-tat-continuous-pan/) builds a 32× → 8× → 32× ping-pong flight from just the cover and camera keys, including the generated depth tiles.
  [Fixed zoom atlases](docs/rastermoves-zoom.md#fixed-zoom-atlas-edges) keep the edge blend anchored to each tile during zooms and pullbacks.
  The [prompt choreography guide](docs/rastermoves-zoom.md#prompt-and-embedding-choreography) covers keyed text and model-encoded prompt blends.
Seed-aware models and refiners have independent seeds, and structure lock can limit broad colour drift.
The [continuous zoom monitoring workflow](examples/christmas-tat-continuous-pan/#live-generative-image-monitoring)
registers image trees and progressive pan mosaics in the RasterMoves tray.
[Survey space flights](docs/space-flythrough.md) fly past parallax stars and
spectroscopic galaxy cutouts registered to a real sky image, with a keyframed
camera that can respond to music.

[Channel-only colour grading](docs/channel-grade-performance.md) uses native
lookup tables for brightness, contrast, gamma and posterization, preserving the
scalar path's exact pixels and transparency. The guide includes a reproducible
synthetic UHD benchmark and explains the remaining CPU/GPU boundaries.

[Backlit rain](docs/water-and-rain.md#backlit-droplets) adds wind gusts, soft highlights and a short bounce at impact. [Watch the synthetic 60 fps study](docs/media/droplets.mp4).

[Rigged sprites](docs/rigged-sprites.md) render separate body-part PNGs on a hierarchical joint rig, with source-clocked poses and costume swaps. Version **1.4.0** adds [mirrored profiles and direction cuts](docs/rigged-sprites.md#march-in-both-directions). [Watch the 60 fps example](docs/media/profile-turn.mp4).

Version **1.3.0** adds [finite H.264 RTP/TCP capture](docs/rtp-tcp-m15.md), which receives
an explicitly consented local stream and records its real timestamps without
changing any project or audio clock. [Restartable capture sessions](docs/rtp-session-m15.md)
retain verified segments after a pause or failed connection.
[Single-connection recording](docs/rtp-recording-m15.md) captures a longer span
without resetting the receiver clock between segments.

The [WebGPU dissolve qualifier](docs/webgpu-m15.md) compares one trusted WGSL
operation with the existing CPU and OpenGL implementations. It does not change
production backend selection.
The [native Vulkan fixture](docs/vulkan-m15.md) runs the same dissolve through
SPIR-V on an explicitly selected device and checks the returned pixels.
[Directional wipe qualification](docs/gpu-wipe-m15.md) extends both routes to
hard and feathered wipes in four directions. [Radial reveal qualification](docs/gpu-radial-m15.md)
tests centered, off-center and corner origins on both backends.
Version **1.3.0** also adds the offline [WebGPU](docs/webgpu-transition-m15.md)
and [Vulkan](docs/vulkan-transition-m15.md) adapters, with [geometric zoom](docs/gpu-zoom-m15.md) and
[pinned matte reveals with RGB or OKLab multi-colour keying and gamma control](docs/gpu-matte-m15.md).
Both read the same checksum-pinned local PNG manifest without changing project
clocks. `framerudiments-vulkan --list-devices --work-dir .` reports Vulkan device
ordinals and classes without rendering or
selecting a device. Offline Vulkan renders can also opt into a driver memory
budget snapshot with `--memory-budget`.
To guard against device reordering, add `--include-device-uuids` to discovery
and supply the chosen UUID with `--device-uuid` when rendering.

Circular Reveal and Ripple Wipe now ship as pinned two-source transitions. See the [shader catalogue and 60 fps comparison](docs/bundled-gl-transitions.md).

Version **1.2.0** keeps karaoke highlights visible through short release gaps
between consecutive words in the same lyric line. `captions.word_gap_policy`
defaults to `bridge` for highlight/progressive modes; `hide` retains acoustic
release visibility. Sung-word timings, exports and marker triggers are unchanged.
See the [native before/after demonstration](docs/word-highlight-gaps.md).
Maximum-quality annular visualisers also preserve their normalized angular gaps.

Version **1.1.1** adds an explicit, bounded retained-RGB allowance for native
temporal effects at UHD resolutions. Existing projects keep the 256 MiB default;
authors can declare 64–2048 MiB and inspect admission before drawing pixels.
See [UHD temporal-effect admission](docs/temporal-fx-m11-3.md#uhd-resource-admission).

Version **1.1.0** adds sparse blue alcohol flames above an authored curved
surface. It also fixes explicit palettes being ignored by procedural fire.
Existing defaults retain their appearance. See the [native 60 fps comparison,
surface contract and examples](docs/alcohol-fire.md).

![Actual native blue alcohol flame and palette comparison](docs/media/alcohol-fire.png)

Version **1.0.1** supports word-following markers up to 256 native pixels,
including a 180px cursor in a 3840×2160 composition. Configuration and native
modulation now share the existing bounded sprite-raster size. See the
[actual 4K frame and 60 fps synthetic demonstration](docs/rich-lyric-effects.md#4k-word-marker-sizing).

Version **1.0.0** brought source-timed visual performance, trusted ISF shaders,
MIDI instrument views, sprite groups and chained particle programmes into one
release. See the [release notes](RELEASE_NOTES.md) for the changes since 0.4.57,
and the actual rendered demonstrations below. Install the published core with
`python -m pip install framerudiments==1.2.0`; native engines and optional
analysis features keep their documented extras and host requirements.

[Artwork impacts](docs/impact-effects.md) land a visual change on a recorded
peak, beat or authored cue without moving the soundtrack. Shape the lead and
recovery, steer the beat cycle, and hand off between looks on one artwork layer.

[Watch the latest eight looks](https://kieransimkin.github.io/FrameRudiments/impact-effects/#twist-loop):
Twist Loop, Perspective Carpet, Folded Corners, Prism Petals, Tilted Planes,
Pixel Embers, Cellular Reveal and Chromatic Bleed. The gallery compares starting
an effect on the hit with landing its strongest pose on the hit. For cue-by-cue
review, see the [artwork handoffs and decoded cue stills](https://kieransimkin.github.io/FrameRudiments/impact-effects/handoffs/).

[Show Effects Pack](docs/show-effects.md) adds twelve original optical, material and kinetic renderers
plus moving native depth masks in [Depth Echo](docs/depth-echo.md).
[Compare all four families on one StemLab excerpt](https://kieransimkin.github.io/FrameRudiments/show-effects/).

[Visual Performance Suite](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/)
compares four treatments on StemLab's pinned *Star Lights Glow*: [Beat Prism](docs/beat-prism.md)
samples different times through masks, [Relight the Set](docs/relight-the-set.md) follows geometry,
[Type Choreography](docs/type-choreography.md) animates playable accents around a steady title, and
[Performance Score](docs/performance-score.md) layers an authored control take over cue states, with optional StemLab beat-map or named cue-marker alignment, and supports beat-duration fades, resolved-cue MIDI alignment, and musical holds with smooth releases.

[Checked legacy headers and helpers, scoped values and palettes, bounded controls and pinned clocks](docs/isf-audio.md#upstream-compatibility) expand the checked upstream ISF subset.

The [reviewed legacy ISF gallery](https://kieransimkin.github.io/FrameRudiments/isf-legacy/) covers the remaining 19 files from the [pinned VIDVOX collection](https://github.com/VIDVOX/ISF-Files/tree/395072d48b3ce7351ccb20a5fda54470591324df/ISF/). The catalogue recognises 327/327 files: 308 through the structural guard and 19 through exact-source compatibility profiles.

[Timed ISF transitions](docs/isf-transitions.md) cut between two pinned stills or clips.
[Watch eleven cuts, including Amber Zoom, Honeycomb Glass and magnetic tape](https://kieransimkin.github.io/FrameRudiments/isf-transitions/).

[ISF image filters](docs/isf-filters.md) treat pinned PNG artwork and source-timed footage.
[See Ink Register, Amber Repeater, Duotone Ember and ten-pass feedback](https://kieransimkin.github.io/FrameRudiments/isf-filters/).

[ISF Audio Bank](docs/isf-audio.md) includes 22 ready-to-render shaders (including Neon Breadcrumbs and Spectral Beacon), bounded control flow, and deterministic persistent feedback.
[Watch them together with a feedback-off comparison](https://kieransimkin.github.io/FrameRudiments/isf-bank/).

[Stage Map](docs/stage-surfaces.md) slices a visual master into frame-aligned display feeds.
[Preview a centre screen and angled wings](https://kieransimkin.github.io/FrameRudiments/stage-map/).

[Trusted ISF audio generators](docs/isf-audio.md) read stereo waveform and FFT textures on the source clock.
[Watch Signal Prism with and without audio response](https://kieransimkin.github.io/FrameRudiments/isf-audio/).

[Song Echo Map](docs/song-echo-map.md) draws separate arcs for recurring harmony and rhythm.
[Watch the full-song map follow Star Lights Glow](https://kieransimkin.github.io/FrameRudiments/song-echo-map/).

[Motion Paint](docs/motion-paint.md) carries colour through footage using optical flow.
[Compare motion-following paint against a stationary trail](https://kieransimkin.github.io/FrameRudiments/motion-paint/).

[Living Ink](docs/living-ink.md) grows coral and marble patterns from source-timed peaks.
[Watch the two growth rules on Star Lights Glow](https://kieransimkin.github.io/FrameRudiments/living-ink/).

[Phosphor Scope](docs/phosphor-scope.md) draws a glowing XY trace from the original stereo samples.
[Compare stereo, mono fold-down and known phase relationships](https://kieransimkin.github.io/FrameRudiments/phosphor-scope/).

[Release Visuals Show Pack](docs/release-visuals.md) compares four music-reactive looks against one soundtrack.
[Watch the four-way comparison](https://kieransimkin.github.io/FrameRudiments/release-visuals/).

[Club Lens](docs/club-lens.md) adds cue-driven colour and local light sweeps over protected footage.
[Watch Club Lens in both aspect ratios](https://kieransimkin.github.io/FrameRudiments/club-lens/).

[Circuit Atlas](docs/circuit-atlas.md) sends source-timed pulses through an authored patchbay that can change at cue boundaries.
[Watch Circuit Atlas](https://kieransimkin.github.io/FrameRudiments/circuit-atlas/).

[Infinity Shutters](docs/infinity-shutters.md) projects a bass-responsive tunnel with exact source-cued holds.
[Watch the widescreen and portrait comparison](https://kieransimkin.github.io/FrameRudiments/infinity-shutters/).

[Pressure Emblem](docs/pressure-emblem.md) pairs a stable release mark with audio-reactive edges and source-cued scene changes.
[Watch the widescreen, portrait and reactivity-off comparison](https://kieransimkin.github.io/FrameRudiments/pressure-emblem/).

[Spectral Fingerprints](docs/spectral-fingerprints.md) compare calibrated frequency-band profiles between cue-defined sections.
[Watch the Arcadians comparison](https://kieransimkin.github.io/FrameRudiments/spectral-fingerprints/).

[Peak Phase Compass](docs/peak-phase-compass.md) shows audio hits around the source beat dial, in signed milliseconds.
[Compare straight and swung references](https://kieransimkin.github.io/FrameRudiments/peak-phase-compass/).

[Section Energy Map](docs/section-energy-map.md) compares low, mid and high activity across source-timed song sections.
[Watch the Arcadians overview](https://kieransimkin.github.io/FrameRudiments/section-energy-map/).

[Stem Conversation](docs/stem-conversation.md) shows who hits together, who follows and where the onsets leave space.
[Watch the Arcadians timing view](https://kieransimkin.github.io/FrameRudiments/stem-conversation/).

[Four views of a mix](docs/sonic-mix-visualisers.md): nodal sand, stereo silk, spectral tides and stem weather.
[Compare all four on Arcadians](https://kieransimkin.github.io/FrameRudiments/mix-visualisers/).

[Beat-synced droplets](docs/beat-synced-droplets.md) add glass, fountain and viscous drop art and put launches or contacts on the beat.
[Watch the four-way beat comparison](https://kieransimkin.github.io/FrameRudiments/beat-droplets/).

[Music-reactive fluid visualisers](docs/sonic-fluid-visualisers.md): interfering ripples, falling droplets, ink and currents.
[Compare all four on Arcadians](https://kieransimkin.github.io/FrameRudiments/fluid-visualisers/).

[Six peak and spectrum visualisers](docs/sonic-visualisers.md) turn the same saved StemLab analysis into refracting light, band-driven weather and timed impacts.
[Watch all six on Arcadians](https://kieransimkin.github.io/FrameRudiments/sonic-visualisers/).

[MIDI motif map](docs/note-motif-map.md): see phrases return at the same pitch or transposed.
[Watch the motif map demo](https://kieransimkin.github.io/FrameRudiments/motif-map/).

[Groove microscope](docs/note-groove-microscope.md): compare MIDI attacks against straight or swung source-grid references without retiming the take.
[Watch both groove comparisons](https://kieransimkin.github.io/FrameRudiments/groove-microscope/).

[Voice-leading ribbons](docs/note-voice-ribbons.md) show sustained and moving voices at their actual MIDI pitches and octaves.
[Watch the voice-leading demo](https://kieransimkin.github.io/FrameRudiments/voice-ribbons/).

[Calibrated photo fretboard](docs/note-photo-fretboard.md): render source-timed MIDI markers directly on a photograph of a guitar or bass.
[Watch the synthetic board and purple Squier demos](https://kieransimkin.github.io/FrameRudiments/photo-fretboard/).

[3D harmonic lattice](docs/note-harmonic-lattice.md): see common tones, note arrivals and releases on a triangular interval map.
[Watch the harmony demo](https://kieransimkin.github.io/FrameRudiments/midi-harmony/).

[Kinetic MIDI sculpture](docs/note-kinetic-instrument.md): marbles strike 3D instrument targets at MIDI note onsets.
[Watch the sculpture](https://kieransimkin.github.io/FrameRudiments/midi-kinetic/).

[3D MIDI instruments](docs/note-instruments-3d.md): a perspective piano keyboard and guitar fretboard that follow the same timed MIDI.
[Watch both instrument demos](https://kieransimkin.github.io/FrameRudiments/midi-instruments/).

[Walk through a 3D MIDI score](docs/note-spatial-score.md) with solid note bars,
one depth plane per part, and fixed or orbiting cameras.
[Watch the native camera demos](https://kieransimkin.github.io/FrameRudiments/spatial-score/).

[Generate a stave and guitar tab directly from StemLab MIDI](docs/midi-generated-score.md),
or use reviewed notation and manually assigned frets.

[MIDI practice visualisations](docs/note-practice.md): follow a sung melody with
pitch bars and syllables, read directional rhythm lanes, or practise piano
hands separately with authored finger prompts.
[Watch the CI note gallery](https://kieransimkin.github.io/FrameRudiments/note-suite/).

[Hosted Ubuntu CI dependency setup and troubleshooting](docs/ci-render-dependencies.md).

New 0.4.57: [low-space pause and automatic resume](docs/chunked-rendering.md#low-space-pause-and-resume).
Background renders keep their completed chunks, source clock and quality, wait
five minutes between capacity checks, then continue automatically. Progress says
`paused`, rather than reporting a storage wait as completion or a render failure.

New 0.4.56: [subpixel camera/layer transforms, coherent thin rain and grouped
shooting-star entrances](docs/subpixel-motion.md), preserving fractional motion
from DanceRudiments, recordings, keyframes and other controls through sampling.
[Actual four-panel 60fps demonstration](docs/media/subpixel-meteor.mp4).

![Actual native subpixel motion, rain and meteor reveal](docs/media/subpixel-meteor.png)

0.4.55 audits the [complete effect and transition control catalogue](docs/effect-controls-catalogue.md).
Reuse StemLab FFT/peak recordings and native DanceRudiments for ice, shatter/tear
movement/timing, bounded temporal parameters, renderer appearance choices, and
full-frame engine input mix/palette grading. Existing graph, material and
post-effect controls retain their source clocks. Export the actual registries
with `framerudiments effect-controls --output controls.json`.
The catalogue lists the project asset requirements for Deep Zoom cameras and
survey flights. Inventory works without opening a project manifest or its media.
The bitmap camera takes the exact source-pixel crop at integer offsets on every
supported Python version and retains fractional sampling between those offsets.

[![Actual catalogue controls at 60 fps](docs/media/catalogue-controls.png)](docs/effect-controls-catalogue.md)

0.4.54 resumes qualified native sprite/text/fog/snow projects at the first
missing chunk, preserving the verified encoded prefix. Sequential visualisers
and unqualified features still replay. Source clocks, quality and final QA stay
unchanged. See [resume admission and evidence](docs/chunked-rendering.md#seek-safe-resume).

0.4.53 adds a reusable two-half tear exit for RGBA layers: a seeded jagged rip,
followed by separation, rotation and analytic gravity. Use it for a sign or
another isolated layer, then choreograph its intact slide-up return in the
programme. See [layer transitions](docs/layer-transitions.md) and the native
60 fps demonstration. Existing shatter exits remain available.

0.4.52 stages checksum-pinned native dependencies that omit an optional byte
count, including weather implementation modules, in the ordinary working cache.
Hashes and explicitly declared sizes remain checked. See the
[working-cache contract](docs/chunked-rendering.md#working-cache-placement).

New 0.4.51: [FFT, peak and DanceRudiments modulation for rain, fog, snow and
fire methods](docs/material-modulation.md). Combine independent drivers
with validated controls on the existing source clock.
[Actual four-panel 60 fps demonstration](docs/media/material-modulation.mp4).

![Actual music-driven rain, fog, snow and fire](docs/media/material-modulation.png)

New: [layer shatter with gravity](docs/layer-transitions.md) cuts a transparent
text/sprite layer into seeded triangular shards, retaining its paint and alpha.
Source-time ballistic motion is deterministic on seek and chunk replay.
[Actual silent 60 fps demonstration](docs/media/layer-shatter.mp4).

0.4.49 fixes word-follower dropouts during explicit sung-word release gaps.
`travel_mode: "between_words"` now keeps the decorative cursor and its live
particles travelling between word onsets, while highlights still clear at the
original releases. [Gap policy, limits and native comparison](docs/word-indicator-gaps.md).

[![Actual synthetic comparison of a disappearing and continuous follower](docs/media/word-indicator-gaps.png)](docs/word-indicator-gaps.md)

SRT sidecars preserve the frame ledger's plain UTF-8 text, including apostrophes,
quotes and non-ASCII characters. See [subtitle text and delivery](docs/subtitle-text.md)
for the file contract and checks before replacing an existing caption track.

New: [source-clocked shooting stars](docs/shooting-star.md) move a supplied
transparent sprite with a seeded origin and fading path-matched after-images.
Local sprite rotation preserves its aspect and anchor; seeking and chunked
renders reproduce the same trajectory. [Actual 60 fps demo](docs/media/shooting-star.mp4).

[Chained particle programmes](docs/particle-programs.md) add event-driven fireworks,
fountains, spells, breaking waves, bubble pops, glitter lyrics, portals and vortex smoke.
[Watch the eight-example CI gallery](https://kieransimkin.github.io/FrameRudiments/particle-programs/).

[Beat-synced sprite sheets](docs/sprite-animation.md) let sprites, group members,
predators and particles share the song’s tempo with independent frame offsets.
[Watch the CI gallery](https://kieransimkin.github.io/FrameRudiments/sprite-animations/).

Render swarms, flocks, shoals and schools with the native [sprite-group layer](docs/sprite-groups.md).
Sprites turn to face their velocity. Apply saved Rudiment matches or peak recordings
to a whole group, individual sprites, or predator slots. Predators can enter on beat
crossings, signal peaks, or both. The [behaviour mixer](docs/sprite-behaviours.md)
adds 32 total presets and a seeded generator for new combinations.

**Beat-synchronised visualisation, compositing and video rendering — driven by real DanceRudiments motion and source-pinned StemLab timing.**

New 0.4.47: [modulate water from StemLab FFT bands, peak recordings and native
DanceRudiments](docs/water-and-rain.md#wave-modulation). Independently bind wave
height, choppiness, wind and surface controls on the original source clock.
[Actual 60 fps comparison](docs/media/water-modulation.mp4).

![Actual FFT, peak, named-motion and combined water modulation](docs/media/water-modulation.png)

New 0.4.44: [Gerstner/FFT water and exposure-aware depth rain](docs/water-and-rain.md)
as ordinary native 4K material layers, with source-time intensity envelopes,
optional pinned backplate reflections and existing fog/matte/effect composition.
[Actual 60 fps demonstration](docs/media/water-weather.mp4).

[![Actual water and rain method gallery](docs/media/water-weather.png)](docs/water-and-rain.md)
Reusable [painted-text recipe](docs/textured-lettering.md): masked pigment grain,
seeded uneven edges, bevel and shadow using the existing native text/effect graph.

New 0.4.43: [native 4K fog and snow](docs/weather.md#native-4k-weather), including DPR 2,
bounded canvases and a hardware texture-limit check. Source equations and clocks stay unchanged.

New 0.4.42: [sample-aligned Canvas presentation and fast translucent layers](docs/canvas-presentation.md).
The encoded 60 fps sample clock and approved audio remain unchanged.

New 0.4.41: [the original flowing fog and depth snow from the Santa Flies Tonight EPK](docs/weather.md),
with source-clocked wind, replayable pointer input and explicit drive windows.
[Watch the actual 60 fps demonstration](docs/media/weather.mp4).

[![Actual native fog and snow](docs/media/weather.png)](docs/weather.md)

New 0.4.40: [scrolling and overview arrangements, drums/pads, pitch wheel,
authored fretboard/tab, reviewed score highlights and note-triggered particles](docs/note-suite.md).
[Watch all twelve native 60 fps presentations](https://kieransimkin.github.io/FrameRudiments/note-suite/).

[![Actual five-part arrangement overview](docs/media/arrangement-overview-native.png)](https://kieransimkin.github.io/FrameRudiments/note-suite/)

0.4.38 adds [separate native layer caches](docs/layer-frame-cache.md):
reuse unchanged rasters after edits, across preview/Q5 owners and ordinary renders.
Keep an explicit persistent cache with `--layer-cache DIRECTORY`.
[Actual native cache comparison](https://kieransimkin.github.io/FrameRudiments/layer-cache/).

New 0.4.39: [bottom piano keyboard, falling/rising notes and a perspective note highway](docs/note-visualisers.md),
with pinned MIDI intervals, optional `.mid` import and qualified note capture.
[Actual 60 fps note demonstrations](https://kieransimkin.github.io/FrameRudiments/note-visualisers/)
· [Research and implemented views](docs/note-visualiser-research.md).

Experimental 0.4.36: [capture MIDI CC/pitchbend as finite source-clocked takes](docs/midi-controls-m15.md)
and replay through the ordinary compositor, alongside the released [OSC route](docs/osc-controls-m15.md).
Native MIDI capture uses an explicitly selected input on qualified Python 3.11/3.12 hosts;
ordinary rendering, including Python 3.13, opens no MIDI input or network socket.
[Actual 60 fps MIDI demonstration](https://kieransimkin.github.io/FrameRudiments/m15-5-midi/).

Create procedural music visuals, character composites, animated typography, particles, fractals, spatial effects and transitions. Preview the same render pipeline on the [CI-generated demo site](https://kieransimkin.github.io/FrameRudiments/).

[**Explore all visualisers**](https://kieransimkin.github.io/FrameRudiments/) · [**Interactive timeline viewer**](https://kieransimkin.github.io/FrameRudiments/timeline/) · [**Character ⇄ visualiser showcase**](https://kieransimkin.github.io/FrameRudiments/m11-5/) · [**Source**](https://github.com/kieransimkin/FrameRudiments) · [**Documentation**](docs/project-format.md)

[![Visualisation gallery CI](https://github.com/kieransimkin/FrameRudiments/actions/workflows/visualisation-gallery.yml/badge.svg)](https://github.com/kieransimkin/FrameRudiments/actions/workflows/visualisation-gallery.yml)
[![FrameRudiments CI](https://github.com/kieransimkin/FrameRudiments/actions/workflows/ci.yml/badge.svg)](https://github.com/kieransimkin/FrameRudiments/actions/workflows/ci.yml)

[![Actual procedural materials rendered in FrameRudiments](docs/media/natural-materials.png)](https://kieransimkin.github.io/FrameRudiments/)

*Real FrameRudiments output: procedural natural materials. Explore the live CI-built catalogue for more renderers and playback examples.*

## Effects gallery

Each still comes from the FrameRudiments demonstration library. Open the accompanying clip to see the effect in motion.

### Scene and layer transitions

[![Circular Reveal and Ripple Wipe, actual FrameRudiments output](docs/media/gl-transitions-midpoint.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/gl-transitions-60fps.mp4)

[Play Circular Reveal and Ripple Wipe](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/gl-transitions-60fps.mp4) · [Read the guide](docs/bundled-gl-transitions.md)

[![Gravity-driven shatter, actual FrameRudiments output](docs/media/layer-shatter.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/layer-shatter.mp4)

[Play Gravity-driven shatter](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/layer-shatter.mp4) · [Read the guide](docs/project-format.md)

### Lyric and typography effects

[![Karaoke highlight through word gaps, actual FrameRudiments output](docs/media/word-highlight-gaps.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/word-highlight-gaps-bridge.mp4)

[Play Karaoke highlight through word gaps](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/word-highlight-gaps-bridge.mp4) · [Read the guide](docs/word-highlight-gaps.md)

[![4K word-following marker, actual FrameRudiments output](docs/media/4k-word-indicator.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/4k-word-indicator.mp4)

[Play 4K word-following marker](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/4k-word-indicator.mp4) · [Read the guide](docs/rich-lyric-effects.md)

### Music visualisers and procedural imagery

[![Procedural fractals, actual FrameRudiments output](docs/media/fractal-library.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/fractal-library-motion.mp4)

[Play Procedural fractals](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/fractal-library-motion.mp4) · [Read the guide](docs/fractal-library.md)

[![Full-frame music visualisers, actual FrameRudiments output](docs/media/full-frame-comparison.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/full-frame-demo.mp4)

[Play Full-frame music visualisers](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/full-frame-demo.mp4) · [Read the guide](docs/visualisers.md)

### Weather, water and fire

[![Music-driven weather and fire, actual FrameRudiments output](docs/media/material-modulation.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/material-modulation.mp4)

[Play Music-driven weather and fire](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/material-modulation.mp4) · [Read the guide](docs/weather.md)

[![Curved blue alcohol flames, actual FrameRudiments output](docs/media/alcohol-fire.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/alcohol-fire.mp4)

[Play Curved blue alcohol flames](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/alcohol-fire.mp4) · [Read the guide](docs/alcohol-fire.md)

[![Water and weather, actual FrameRudiments output](docs/media/water-weather.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/water-weather.mp4)

[Play Water and weather](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/water-weather.mp4) · [Read the guide](docs/weather.md)

### Compositing, refraction and spatial effects

[![Raindrop refraction, actual FrameRudiments output](docs/media/raindrop-ripples.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/raindrop-ripples.mp4)

[Play Raindrop refraction](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/raindrop-ripples.mp4) · [Read the guide](docs/raindrop-ripples.md)

[![GPU map displacement and polar wrap, actual FrameRudiments output](docs/media/effect-graph-m8-9-map-polar.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/effect-graph-m8-9-map-polar.mp4)

[Play GPU map displacement and polar wrap](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/effect-graph-m8-9-map-polar.mp4) · [Read the guide](docs/effect-graph-m8-9-gpu-spatial.md)

### Camera, clip motion and temporal effects

[![Subpixel camera and meteor reveal, actual FrameRudiments output](docs/media/subpixel-meteor.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/subpixel-meteor.mp4)

[Play Subpixel camera and meteor reveal](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/subpixel-meteor.mp4) · [Read the guide](docs/subpixel-motion.md)

[![Temporal controls, actual FrameRudiments output](docs/media/temporal-controls.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/temporal-controls.mp4)

[Play Temporal controls](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/temporal-controls.mp4) · [Read the guide](docs/temporal-fx-m11-3.md)

[![Video frame interpolation, actual FrameRudiments output](docs/media/beat-alignment.png)](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/video-interpolation.mp4)

[Play Video frame interpolation](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v1.2.0/docs/media/video-interpolation.mp4) · [Read the guide](docs/project-format.md)

[Browse the full visualiser atlas](https://kieransimkin.github.io/FrameRudiments/)

## Interactive tools and extended demonstrations

Every linked section is generated by the [gallery workflow](.github/workflows/visualisation-gallery.yml) from actual renderer outputs or explicitly labelled synthetic test fixtures. They are not marketing mock-ups.

| Watch / explore | What you'll find |
| --- | --- |
| **[Full visualiser atlas](https://kieransimkin.github.io/FrameRudiments/)** | Searchable built-in renderer gallery with multiple frame captures and native modulation examples. |
| **[Interactive timeline viewer](https://kieransimkin.github.io/FrameRudiments/timeline/)** | Play, scrub, zoom and inspect lyric/word/cue timing, layer blocks and keyframes in the real shared React timeline; entirely synthetic public audio, no native backend required. |
| **[OpenTimelineIO interchange](docs/timeline-interchange-m13.md)** | Download a source-pinned `.otio` companion from the live timeline, or import/export frame-exact EDLs with the optional M13 CLI. |
| **[GStreamer VFR and live-capture gallery](https://kieransimkin.github.io/FrameRudiments/m15-2/)** | Play a generated VFR clip; inspect actual decoded presentation timestamps, audio-sample reconciliation and scrub real synthetic GStreamer live frames. |
| **[OpenFX native filter showcase](https://kieransimkin.github.io/FrameRudiments/m15-3/)** | Actual OpenFX v1 C plugin output next to synthetic source frames, with independent pixel comparison and SHA-256 receipts. |
| **[OpenUSD scene and geometry AOVs](https://kieransimkin.github.io/FrameRudiments/m15-4/)** | Real animated USD scene import, camera and constant material, with rendered CPU depth/normal float32 EXRs and inspectable source hashes. |
| **[Kandi Boom ⇄ visualiser](https://kieransimkin.github.io/FrameRudiments/m11-5/)** | M11.5 side-by-side native dissolve, matte and spectral transitions; video, posters and cryptographic source receipts. |
| **[Sprite musical timing](https://kieransimkin.github.io/FrameRudiments/sprite-music/)** | Beat gestures, real StemLab spectra and peaks, and native Rudiment steering on three bundled demo tracks. |
| **[Sprite behaviour atlas](https://kieransimkin.github.io/FrameRudiments/sprite-behaviours/)** | 32 native presets and 128 downloadable hybrid recipes, from zonal schools to wave fields and formations. |
| **[Group sprite motion](https://kieransimkin.github.io/FrameRudiments/sprite-groups/)** | Four native behaviours with beat-driven predators and per-sprite Rudiment or peak modulation, built by the gallery workflow. |
| **[Sprites and neon displays](https://kieransimkin.github.io/FrameRudiments/sprites/)** | Image-backed and vector Rudiment displays, themed atlases and animated style comparisons. |
| **[Motion blur and quality](https://kieransimkin.github.io/FrameRudiments/quality/)** | Native shutter, edge antialiasing and directional motion effects. |
| **[Element / frame effects](https://kieransimkin.github.io/FrameRudiments/scopes/)** | Independent layer styling versus final composite grading. |
| **[Variable BPM and word lyrics](https://kieransimkin.github.io/FrameRudiments/timing/)** | Real compositor frames with independent word timing and variable-tempo clocks. |
| **[Particles and smoke](https://kieransimkin.github.io/FrameRudiments/particles/)** | Source-clocked emission and procedural smoke/particle scenes. |
| **[Rich lyric typography](https://kieransimkin.github.io/FrameRudiments/rich-lyrics/)** | Captions, word indicators, glow, bevel and motion. |
| **[Supersampling](https://kieransimkin.github.io/FrameRudiments/supersampling/)** | Before/after quality captures at native source resolution. |
| **[Visualiser feedback routing](https://kieransimkin.github.io/FrameRudiments/routing/)** | Clearly labelled simulations of which layers enter feedback and which stay clean. |

The M11.5 Kandi Boom comparisons use **authentic source-rendered character stills** from DanceRudiments, not a live rigged character inside FrameRudiments. Spectral values are synthetic display test data, not inferred from music. The [source and frame hashes](https://kieransimkin.github.io/FrameRudiments/m11-5/catalogue.json) make those distinctions auditable.

## The renderer in pictures

| Procedural fractals | Refractive rain and warps |
| --- | --- |
| [![Actual native fractal families](docs/media/fractal-library.png)](docs/fractal-library.md) | [![Actual raindrop render](docs/media/raindrop-ripples.png)](docs/raindrop-ripples.md) |
| [**Fractal families**](docs/fractal-library.md) · [Video](docs/media/fractal-library-motion.mp4) | [**Raindrop refraction**](docs/raindrop-ripples.md) · [Video](docs/media/raindrop-ripples.mp4) |

| GPU spatial effects | Character / text authoring UI |
| --- | --- |
| [![GPU spatial and polar effects](docs/media/effect-graph-m8-9-map-polar.png)](docs/effect-graph-m8-9-gpu-spatial.md) | [![Actual visual authoring workspace screenshot](docs/media/authoring-roundtrip-m10-5.png)](docs/authoring-workspace.md) |
| [**Spatial effects**](docs/effect-graph-m8-9-gpu-spatial.md) · [Video](docs/media/effect-graph-m8-9-map-polar.mp4) | [**Visual authoring workspace**](docs/authoring-workspace.md) |

| Feedback and sampling | Finished lyric / visualiser output |
| --- | --- |
| [![Actual feedback history and native sampling](docs/media/feedback-history-m11-2.png)](docs/feedback-history-m11-2.md) | [![Actual lyric/visualiser composition](docs/media/full-frame-comparison.png)](docs/visualisers.md) |
| [**Checkpointed feedback**](docs/feedback-history-m11-2.md) | [**Butterchurn and projectM**](docs/visualisers.md) · [Video](docs/media/full-frame-demo.mp4) |

Screenshots above are real repository render/capture assets. Some show synthetic scenes; no analysis or artistic approval is implied by their appearance.

## Get started

Use `interpolate-video` to play lower-rate footage at normal speed in a higher-rate render. See [motion-interpolated footage](docs/project-format.md#motion-interpolated-footage).

Requires **Python 3.11+**, [FFmpeg/ffprobe](https://ffmpeg.org/) for encoded output, and a font file you have permission to use. GPU visualisers and shader runtimes are opt-in.

```bash
python -m pip install framerudiments

# Create a reproducible example project (prints the project JSON path):
framerudiments demo ./my-demo --font /path/to/your-font.ttf

# Inspect pinned inputs, render or explore the native clock:
framerudiments plan ./my-demo/project.json --output ./plan.json
framerudiments render ./my-demo/project.json --output ./render-output
```

For local development, clone the repository and `python -m pip install -e '.[dev]'`.
Routine CI runs smoke and relevant integration checks; the full matrix and
public gallery are reserved for [release validation and publishing](docs/ci-workflows.md).
See [project format](docs/project-format.md), [compositing and effects](docs/effect-graph-design.md), [M11 video I/O](docs/video-io-m11-4.md) and the [implementation roadmap](docs/unified-effects-transitions-rendering-roadmap.md).

## Rendering architecture

**Pinned media and timing → DanceRudiments source-clocked motion → native FrameRudiments layers and effect graph → temporal effects / feedback → validated FFmpeg output.**

The renderer keeps source time and authored frame identity separate. It supports random-access native rendering, independently hash-checked dependencies, bounded resource use, exact rational video frame timing, and frame receipts. Optional Butterchurn/projectM effects are treated as stateful external runtimes with their own reconstruction constraints.

**[All documentation](docs/)** · **[Issue tracker](https://github.com/kieransimkin/FrameRudiments/issues)** · **[DanceFlow project](https://kieransimkin.co.uk/danceflow/)**

MIT licensed. Demo visuals are illustrative renderer evidence; third-party character and media assets retain their own rights and attribution.


For new creative blend, transition, fade, hold and keyframe timing, always
prefer musical units when BPM is known or a pinned tempo map is available.
[Explicit musical timing](docs/project-format.md#explicit-musical-timing)
supports beats, DanceMoves ticks (16/beat), DanceRudiments pips (64/beat),
seconds and frames without changing existing numeric clock-timed projects.
Use physical clock units for shutters and other non-musical operations.

For actual native zoom fields, use [FrameRudiments bounded native stage assembly](docs/eased-fast-zoom-replay.md), which delegates default exact 512-row accumulation to RasterMoves with a live guard; no legacy fallback or automatic layer acceptance.
