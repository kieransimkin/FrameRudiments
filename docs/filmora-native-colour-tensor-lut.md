# Native signal colour, orientation and explicit LUT references

Five installed nested descriptor comparisons are now verified by GUID and
digest. HDRToSDR and SDRToHDR require explicit transfer (PQ or HLG), HDR
primaries (Rec.709 or Rec.2020) and SDR reference white in nits. Conversion
uses calibrated PQ and HLG functions, native D65 primary conversion and the
existing scene-linear/sRGB display conversion. HLG gamma and peak are
explicit; observed MaxCLL is the default reference peak. Transfer code
values, not invented scene radiance, are converted. Quantized 8-bit
RGBA graph surfaces are **signal previews only**, never an HDR mastering or
HDR metadata claim. Actual SDR-to-HDR maps SDR white to the selected
reference, not recovered highlight detail. Mix is exact bypass or full
conversion; blending incompatible encoded spaces is rejected. The existing
float AOV/OCIO path remains the option for high-precision mastering.

Tensor Flow Map has a native structure-tensor reference: gradients of
visible luminance, Gaussian-smoothed covariance (using the existing filter
kernel without RGBA8 quantisation), axis-invariant doubled angle encoded
in RG and coherence in B. It is an orientation data map, not temporal
optical flow. Visible alpha is exact; hidden colours do not influence
analysis. The renderer works on overlapped stripes with bounded sigma.
The `structure_tensor` optical recipe is the generic starting point.

LutProcess explicitly requires a local SHA-pinned table and declared
encoding and delegates to the existing native LUT node; Filter is a
reference percentage mix. generate_lut requires exact authored native
Bezier knots/handles with the observed knot count, rather than inventing
the missing points. It uses the existing 1D tone-curve LUT generator and
consumer. Vendor color enum conventions, exact EFG representation, tone
map formula, table interpolation, and HDR mastering parity are unverified.

## Installed HDR table presets

The six BaseFilter HDR table folders (HLG, HLG D65, HLG DCI, PQ,
PQ D65 and PQ DCI) now resolve the exact local filter.xml GUID, name and
selected cube filename. The raw table SHA-256 is pinned at catalogue time
and rechecked at preview time. An adjacent, unselected table cannot be
substituted. The existing native 3D LUT graph node now has an explicit extended-display
encoding for these unit-domain, nonnegative tables (up to 2.0). Installed
vertices peak at 1.309; the original normalized-table encoding continues
to reject extended values. Over-range vertices participate in native
trilinear interpolation before RGB8 display saturation, not before. Alpha
is preserved. No installed
vendor table or executable is copied into the repository. This produces
an 8-bit code-value comparison only, not a claim about Filmora's colour
management, HDR mastering metadata, or exact interpolation.
