# Native flow-guided ink/edge filter

The installed Filmora 15.7.20.21613 FDOG descriptor has a single observed
iteration selector and explicit narrow/wide Gaussian sigmas, tau, tangent
sigma, phi and radio controls. Its GUID and descriptor digest are verified at
catalogue lookup, as for existing nested utility effects.

The reusable `filter_type: flow_dog` DAG node works on arbitrary RGBA images.
It derives local edge normals from visible premultiplied luminance, quantizes
them to four unoriented axes, takes alpha-weighted narrow and wide Gaussian
samples along the normal, then smooths the signed difference along the local
tangent before a soft dark-line threshold. Constant opaque areas become white;
negative responses darken continuously. Hidden RGB never participates; source
alpha stays exact. Zero radius or mix is identity. Inputs remain unchanged.

The native controls are `filter_radius` (narrow sigma in pixels),
`filter_dog_ratio` (wide/narrow sigma), `filter_dog_tau`,
`filter_dog_tangent_sigma` (pixels), `filter_dog_phi`, and `filter_mix`.
These are ordinary animatable effect graph parameters; the optical recipe
`flow_dog` exposes a starting point. All ranges are validated through the
existing bounded filter contract. CPU processing is striped; GPU capability
reports stay explicit and strict GPU execution does not silently approximate.

This is a **native local flow-DOG reference**, not Filmora shader equivalence:
the native tangent is locally straight, there is no claim of vendor curved
streamline integration, undocumented iteration behavior, or exact radio units.
The observed radio value is interpreted as percent mix for this comparison.
Unsupported iteration selectors and invalid sigmas are rejected.
