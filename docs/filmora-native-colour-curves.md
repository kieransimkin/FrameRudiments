# Installed six CurveColor controls

The catalogue enumerates the actual local CurveColor directory separately,
including six effect descriptor identities: hue→hue, hue→saturation,
hue→luminance, luminance→saturation, saturation→saturation and
saturation→luminance. The main, internal and YUV conversion infrastructure
is inventoried but not counted as independent artistic effects.

Each native comparison revalidates the installed descriptor hash, GUID and
six numeric axis declarations. The factory descriptor contains axis metadata,
not an authored Bezier curve; it does not establish the shape of edited user
curves. Supply exactly one of:

- `visual_controls={"native_curve": {"offset":"0","curve":{...}}}` with
  a normalized native ToneCurve spec;
- `visual_controls={"curve_record": "<exact null-terminated Filmora WFP record>"}`,
  using the existing strict WFP CurveColor parser; or
- `visual_controls={"neutral":true}` for an explicit unchanged baseline.

The WFP record schema and descriptor UI axis step sizes are deliberately kept
separate: they need not be numerically identical. All paths emit the existing
`hue_curves` optical graph, including periodic hue closure, native curve
validation and alpha-preserving HSL processing. No new curve engine, vendor
shader or guessed authored curve is involved. The six-channel simultaneous
WFP importer remains unchanged; per-channel preview uses its same conversion.
Exact editor numerical parity remains unverified.
