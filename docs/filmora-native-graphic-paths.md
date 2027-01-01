# Parametric graphic path alpha plates

Eight installed graphic-service descriptors now produce native editable
effect DAGs: arrow, circle, line, polygon, rectangle, star, triangle and slider.
The graph uses the existing procedural field as a neutral white plate, then
the existing tiled optical matte pipeline with seven parametric shape modes.
The result is an alpha plate, not an assumed Filmora fill colour or compositing
rule. Connect it to our existing path fill, stroke, shadow and matte nodes.

The new shape modes support normalized bounding-box coordinates and dimensions,
polygon side count, star inner-radius ratio, triangle apex offset, arrow shaft
and head ratio, rectangle corner radius, and slider progress. The line uses a
narrow rectangle. Polygon and star are fit to the requested box; coverage is
evaluated in pixel coordinates with signed-distance edge antialiasing. Bounds,
counts and numeric controls are validated before rendering. Zero-size and zero
slider progress produce a transparent plate. Shape controls can be animated
through the same optical tracks and ordinary effect-graph control bindings.

The comparison is independent of canvas resolution and input imagery; the
source supplies canvas dimensions. Nonzero vendor polygon/star corner rounding
and unknown slider corner-type enumeration are explicitly rejected rather than
silently approximated. Vendor path smoothing, coordinate interpretation and
exact numerical output remain unverified until reference renders are available.
The corner-pin descriptor is separate from shape generation.
