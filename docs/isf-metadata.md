# Inspect Interactive Shader Format metadata

Interactive Shader Format (ISF) places a JSON description at the start of a
GLSL fragment. FrameRudiments reads that description to identify the
declared image inputs and present typed controls. Use the inspection when
evaluating a new fragment or documenting a pinned source for a later adapter.
[ISF JSON reference](https://docs.isf.video/ref_json.html).

```sh
framerudiments inspect-isf examples/isf-tint.fs
framerudiments inspect-isf examples/isf-tint.fs --expect-sha256 e3dcd8fc66de09b427720e6d1816b38c5f8933bffdbc8e9f57c1ba2e7f524ad3
```

The bundled [tint fixture](../examples/isf-tint.fs) is in the source
distribution and checkout. The optional hash pins the entire file, including
the fragment body and its original line endings. Inspect a new copy without
the pin to record its digest, then use that digest when matching the reviewed
bytes. The command prints JSON to stdout and writes no files.

![Actual inspect-isf command and typed tint controls on a synthetic ISF file](media/isf-inspection.png)

The image shows selected lines from the real CLI receipt. The tint amount is
a float with a zero-to-one range and a default of 0.25. The full report also
identifies the RGBA control and toggle. This feature produces a static receipt.

## Accepted metadata

| Part | FrameRudiments subset |
| --- | --- |
| Source | UTF-8, optional BOM and leading whitespace. Up to 256 KiB. One leading JSON block comment followed by a nonempty fragment body. |
| Version and labels | `ISFVSN` may be `"2"`, `"2.0"` or numeric 2. An omitted version is accepted as legacy 1.0 only with explicit `INPUTS` and no `PASSES` or `IMPORTED` block. Optional use of `DESCRIPTION`, `CREDIT`, `VSN`, `CATEGORIES` and bounded `KEYWORDS` (up to 64 strings, each at most 128 characters). |
| Pass | Implicit single pass or an ordered plan of up to twelve passes. Named targets can retain history and use float textures; the last unnamed screen pass can also request `FLOAT`; dimensions use [bounded static integer, scale or control expressions](isf-audio.md#static-pass-dimensions) and labels remain metadata. Legacy `NAME` labels a pass, and `MAIN` may name only `main`. Inspection never allocates textures. Imported texture hints are reported without opening the assets. |
| Image conventions | No standard primary name means generator. `inputImage` means filter. The `startImage` and `endImage` pair with a float `progress` from 0 to 1 means transition. Omitted transition bounds have the 0-to-1 meaning. Additional named images are recorded alongside the primary bindings. A legacy `DEFAULT: null` on an image is ignored; it does not supply a texture. |
| Controls | At most 64 in declared order. `float`, `long` (signed 32-bit integer), `bool` (JSON boolean or numeric 0/1), `point2D` (two finite numbers) and `color` (four RGBA components from 0 to 1). Optional labels are display text. Only the canonical false/true bounds are accepted on legacy booleans. |
| Values and ranges | Explicit `MIN` and `MAX` for numbers, points and colours. Optional `DEFAULT` and `IDENTITY` for controls. The receipt keeps missing fields absent. Checks compare vector bounds component by component. `long` can pair `VALUES` and `LABELS` in order. |
| Audio metadata | `audio` and `audioFFT` record an optional integer `MAX` sample/bin count. Inspection still does not create textures or execute the fragment. |
| Momentary events | `event` names and optional labels are recorded without a default or range. To trigger them, use the [source-frame schedule](isf-audio.md#schedule-momentary-events) in the project. |
| Exclusions | Extra fields, duplicate keys and input names, non-finite numbers and reserved host names. An old header may repeat the root DESCRIPTION only if exactly one entry is an empty string and the other is populated. |

The versioned `framerudiments.isf-metadata.v1` receipt contains the full-file
digest and byte count, classification, pass count the typed input list, and imported texture hints.
The receipt preserves version provenance in `isf_version_declared`.
Only checked rendering maps the legacy `vv_FragNormCoord` name onto the
host's normalised fragment coordinate. The body stays opaque to inspection. `scope: metadata_only` leaves GLSL
syntax, includes, resource use, rights and render eligibility unverified.
The command opens no OpenGL context and accepts no new project node. The
subsequent shader execution milestones have their own acceptance gates.
The separate [M9.2 GL Transitions adapter](gl-transitions.md) does not
execute ISF shader bodies.
[Roadmap](unified-effects-transitions-rendering-roadmap.md#m9--external-shader-adapters).

For trusted execution, see [ISF audio and feedback](isf-audio.md) [ISF image filters](isf-filters.md), and [timed ISF transitions](isf-transitions.md). Inspection alone never runs GLSL.

## Potential problems

- **A finite float default is outside its declared range.** `inspect-isf`
  still rejects that header. The catalogue flags it as requiring an explicit
  control when the rest of the shader passes. A reviewed, pinned project can
  use the [explicit binding](isf-filters.md#supply-a-value-for-a-broken-default)
  without editing the original.

- **A declared feature is outside the subset.** Read the field named in
  the diagnostic. Preserve the original shader and use a supported local
  sample when comparing the inspection output.
- **The source hash changed.** Compare exact bytes, including line endings
  and the fragment body, with the reviewed source. Retain both digests.
- **Inspection passes and the shader still fails in a host.** A typed
  receipt describes the metadata. Use that host's compiler and resource
  checks to establish its execution result.
