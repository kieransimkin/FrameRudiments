# Native beam paths and alpha glow

Five installed Filmora 15.7.20.21613 descriptors are now linked to
independently implemented FrameRudiments reference graphs, with exact GUID and
descriptor digest verification. Beam, Beam Sin and BeamSineWave use the
existing procedural field and path stroke nodes; Beam Eclosion and
VectorTextNeonLight use the existing alpha-based outer-glow and outline
nodes. No vendor shaders or generated assets are imported.

The generic `path_trim_stroke` optic now supports a width taper at both
ends (midpoint retains full width), alpha endpoints and a continuous
physical-arc-length sinusoid displaced across the path. The waveform is
computed before trimming, so increasing the trim does not regenerate the
visible geometry. Vertex normals meet at shared coordinates; sampling is
bounded by path segments plus sixteen subdivisions per wave cycle. Closed
waves require integer cycles. The existing default unmodulated stroke
remains unchanged. All numeric settings are ordinary effect graph controls.

The standalone `path_beam` recipe demonstrates the new parameters.
For descriptor comparisons supply an explicit normalized open path and
opaque color where absent. Beam Sin additionally requires an explicit wave
cycle count: the vendor `uSinW` units are unknown. The native wave amplitude
uses pixels (Beam Sin's radius is represented as a fraction of the smaller
canvas dimension); phase is turns and catalogue progress may supply it.
The first three effects output a transparent beam plate; callers composite
via the ordinary graph. The glow variants take explicit keyed source alpha,
not inferred segmentation. The actual observed color/radius/alpha controls
inform a native reference; vendor shader noise, pixel units, geometry,
3D extrusion, animation and exact matching are not claimed.
