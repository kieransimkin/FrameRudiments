# ISF image and footage filters

Trusted ISF generators can still draw from audio, and a reviewed ISF filter can
now sample a pinned `inputImage` texture. [Compare twenty-four footage treatments](https://kieransimkin.github.io/FrameRudiments/isf-filters/):
untreated footage (a [legacy-header example](isf-metadata.md)), a stereo
FFT-driven colour split, halftone, a ten-pass
feedback prism with ten flat pass branches and two [scheduled pulse resets](isf-audio.md#schedule-momentary-events), an independently timed mask with persistent afterglow, ink from an imported still texture, and Split-Dye Print
with three closed-set print stocks (copper cyan, violet gold and silver ink),
Kaleido Aperture, a morph between round, diamond and clover masks, and
Chromatic Bloom Plate, a soft copper/cyan glow made in three half-resolution passes,
Silhouette Bloom, a configurable pink-and-cyan halo around bright shapes,
Harbour Chromatone, a six-tone grade that drifts from amber to violet, Three-Ink Register, whose moving colour plates drift out of register over time, Tidal Lens, a shifting water-glass distortion with an explicit bend, Neon Newsprint, an animated ordered screen in cyan and rose, Prism Foundry, five independent foil ribbons over the same footage, Sunburst Print, a copper grade rendered into a floating-point final plate, Tape Bloom’s rolling band and offset colours, Afterdark Rays’ magenta and gold light trails, and Silver Median’s split-screen median-of-medians treatment. The original two-pass afterimage is still available. The halftone example reads its ink coefficients from a three-entry constant palette in a reverse loop whose index is proved in range. It also uses the checked legacy two-argument
`distance` helper to draw round halftone dots. Texture Ink uses a read-only global offset driven by `TIME`, applies a 2 × 2 matrix inside a scoped block, calls a helper declared by a prototype and defined after `main`, and uses a constant declared between a helper and `main`. The twenty-four panels use the same prepared original animation and
an unchanged excerpt of *Star Lights Glow (Mystery Liquid Kick)*.
Reviewed upstream blur, glow, light-leak and geometry filters that use a companion file can bind
it through the [fixed vertex profiles](isf-audio.md#desktop-directives-and-fixed-vertex-profiles).

## Supply a value for a broken default

A pinned legacy filter can render without editing its GLSL file when a manual
float has a finite default outside its explicit, valid `MIN`–`MAX` range.
Set that input under `isf_audio.controls`; FrameRudiments never clamps or uses
the unusable default. For example, use `"controls": {"radius": 0.45, "amount": 2.0}`
for the upstream Twirl, or `"controls": {"y_smear": 0.35}` for Ripples.
Tidal Lens in the gallery deliberately demonstrates this path with
`"controls": {"bend": 0.44}`. The catalogue lists each unusable value and its
bounds under `invalid_defaults` and names the required input in
`requires_controls`. The renderer records the discarded defaults alongside
the actual bound controls.

The normal pin, trust, body and range checks still apply. This does not
repair malformed headers, invalid ranges, invalid identities or the
host-driven transition `progress` input.

## Configure a still or a clip

Use the same `sonic-visualiser` layer and `isf-audio` mode as a generator.
A shader declaring `{"NAME":"inputImage","TYPE":"image"}` must also have
one explicit, pinned input:

```json
{
  "id": "print",
  "type": "sonic-visualiser",
  "mode": "isf-audio",
  "bounds": [80, 80, 1000, 760],
  "isf_audio": {
    "shader": {"path": "print-halftone.fs", "sha256": "<shader SHA-256>"},
    "trusted_shader": true,
    "controls": {"cells": 40},
    "input_image": {
      "file": {"path": "cover.png", "sha256": "<artwork SHA-256>"}
    }
  }
}
```

A still must be a single-frame RGB or RGBA PNG. To use a clip, first decode
it to a contiguous fixed-rate RGB PNG sequence, then pin the sequence with
`python -m framerudiments.sonic_club_footage frames --fps 24`. See
[prepared Club Lens footage](club-lens.md) for the frame manifest.
Replace the `file` binding above with:

```json
{
  "footage": {
    "manifest": {"path": "frames/frames.json", "sha256": "<manifest SHA-256>"},
    "offset_seconds": 0,
    "edge": "error"
  }
}
```

Both sources retain their native texture dimensions and orientation. In the
[ISF sampling convention](https://docs.isf.video/ref_functions.html),
`IMG_NORM_PIXEL` and `IMG_THIS_NORM_PIXEL` work across differing dimensions.
`IMG_PIXEL` and `IMG_THIS_PIXEL` use pixel coordinates; they do not implicitly
rescale between source and layer. The afterimage example uses read-only `gl_FragCoord` at each pass’s actual resolution.
The filter controls whether input alpha
is preserved in its output. The ordinary compositor places the returned RGBA
layer over the project background.

Footage follows elapsed time within the source excerpt, independent of the
export frame rate. `edge` supports `error` (coverage required), `hold`
(default), and `loop`. Persistent passes sample the correct prepared frame
at each historical step, including a cold seek. Excerpt repeats restart
both footage time and feedback. The input texture is limited to 2048 pixels
per side and 2,097,152 pixels total; it is included in the texture-memory estimate.

## Bind additional declared images

Declare extra `TYPE: "image"` names in the shader, then supply each by name
under `isf_audio.images`. For example, a filter with `inputImage` and
`maskImage` can use a separate mask clip:

```json
"images": {
  "maskImage": {
    "footage": {
      "manifest": {"path": "stencils/frames.json", "sha256": "<manifest SHA-256>"},
      "offset_seconds": 0.2,
      "edge": "loop"
    }
  }
}
```

The primary `inputImage` still uses `input_image`; a transition still binds
`startImage` and `endImage` via its own settings. A generator can also have
named image controls and no primary plate, for example a lookup texture.
Every additional declared image must be supplied even if the GL compiler
optimises away its sampler. Unknown keys and duplicate primary bindings are
rejected. Each image has its own clock, dimensions and pin. At most four image
inputs are admitted, and their memory is included in the render estimate. The catalogue reports
`named_image_inputs` separately from scalar controls.

### Legacy image rectangles

Reviewed older shaders such as Radial Replicate and Trail Mask can read
`_<imageName>_imgRect` for a declared, pinned image or import. The read-only
`vec4` contains `(0, 0, source width, source height)` in pixels, independent
of the current pass resolution. It adds no texture slot or project control.
This alias is not exposed for audio textures or pass buffers. Prefer
[`IMG_SIZE(name)`](https://docs.isf.video/primer_chapter_4.html) in new
shaders that only need the dimensions. Mask Afterglow demonstrates the
legacy form in the filter gallery. Its `historyScale` control chooses the
resolution of the persistent mask buffer at project load time, defaulting
to half the output width and height. The feedback pass reads from a
[same-named snapshot](isf-audio.md#named-passes-and-persistent-feedback)
without changing the pass order or its saved state.

## Pin standard ISF imports

For a shader with
[`IMPORTED`](https://docs.isf.video/ref_json.html#imported-images)
metadata, pin each declared sampler under `isf_audio.imports`:

```json
"imports": {
  "inkTexture": {"path": "reviewed-ink.png", "sha256": "<PNG SHA-256>"}
}
```

Only the path in the project pin is opened. The shader's `PATH` is an inert
relative hint, not an instruction, and can differ from the approved filename.
Inspecting or cataloguing a shader does not open the hinted image. Imports
are still RGB/RGBA PNGs, with up to four separate imports allowed. Each also
counts toward the shared texture-memory and sampler-slot limits. The shader
and every imported image remain independently pinned; an import never grants
shader trust.

Install `framerudiments[gpu]` for a shader with no audio texture, or
`framerudiments[gpu,scope]` for waveform or FFT inputs. No live camera,
compositor-image auto-injection or automatic import resolution are admitted.
Use [timed ISF transitions](isf-transitions.md) for an explicit pair of pinned images or clips. The local compatibility scanner reports whether a shader
needs a pinned input image:

```sh
python -m framerudiments.isf_catalogue examples/isf-filters
```

Every shader still needs review, explicit trust and an exact file hash.
The validator and catalogue are not a driver sandbox.

UTC Beacon adds three rows of original packed digits over the footage: date,
UTC time, and elapsed source time. The gallery starts at
`2028-02-28T23:59:57Z` and crosses onto leap day. The clock is tied to the
configured `date_start_utc`, not the machine clock or the order you seek.

Histogram Lantern grades footage from its own pinned, frame-aligned luminance
histograms. The first named pass uses a 256-bin scan on exactly two pixels;
its separate work budget cannot be applied to a dynamically sized pass. The
full-resolution pass only reads the resulting limits and grades each pixel.
The same checked pattern admits upstream Auto Colors Histogram with a pinned
`sourceHistogram` image or sequence. It does not generate the histogram input.

Duotone Ember scans two independently placed histogram windows. The authored
controls determine which bins are actually visited; the adapter proves the
scan uses no more than 128 bins and leaves their order and absolute coordinates
unchanged. This profile admits upstream Duotone From Histogram with a pinned
`sourceHistogram`. The full-size render uses the two measured tones, not a
per-pixel histogram scan.

Amber Repeater stacks drifting copies of the original plate on a padded tile
lattice. The checked Replicate adapter combines identical scalar operations on
the two UV components and folds an immediately clamped affine opacity into its
initializer. Sample order, layer count, edge tests and alpha accumulation stay
unchanged. The ordinary full-resolution work limits still apply.

Ink Register shows four angled halftone plates on warm paper. The checked
CMYK Lookaround adapter computes cyan, magenta and yellow together as one
vector expression, then selects the authored ink channel. The centre and four neighbouring texels are
still sampled exactly once per channel and in the original order. No work
limit or sample count is raised.
