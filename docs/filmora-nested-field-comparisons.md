# Native nested utility and procedural-field comparisons

Seven installed Filmora descriptor identities are added to the catalogue:
BGColor, FXAA, progressBar, FractalNoise, UFT_FractalNoise, UFT_NoiseSimplex
and Beam Shape Noise. Each is pinned by descriptor path, identity and digest.

The native comparisons use ordinary effect-DAG composition, constant fields,
procedural noise, keyed-alpha outlines and optical rectangle masks. The
progress bar uses the observed normalized position, size, fill/background
colours and opacities, and interior section-marker positions with a supplied
preview progress value. The reference uses rectangular ends rather than the
unverified vendor rounding shader. BGColor preserves the foreground over
a solid background. Beam Shape Noise uses the existing alpha outline with a
luminance noise matte, so it requires a keyed/transparent subject.

The new optical edge_antialias route calls the existing alpha-safe
edge-aware antialias routine, without a second filter implementation.
It is a native reference for the installed FXAA descriptor; it is not a
claim to implement the proprietary FXAA kernel. All noise comparisons use
existing deterministic FBM/value-noise fields, with observed numeric settings
and explicitly unverified vendor type enumerations and units. In particular
the UFT_NoiseSimplex descriptor is a value-noise reference, not a claim of
native simplex interpolation.

These are partial native comparisons, not verified vendor render or WFP
binding parity. Native parameters can use ordinary effect graph control
bindings, including DanceRudiments motions and peaks.
