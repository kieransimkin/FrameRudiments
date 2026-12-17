# Optical motion

[Play the silent 60 fps demonstration](media/optical.mp4). Each second shows one operation on synthetic plates in reading order.

![Prism separation, left parallax, drawing blur and star iris](media/optical.png)

Install the effect_graph extra. Add a CPU node to an effect graph. Omitting optic selects an identity transform.

```json
{"id":"lens","type":"optical","inputs":["background"],"optic":"directional",
 "optic_keys":{"optic_angle":[[0,275.19],[2,818.12]],"optic_amount":[[0,0],[1,1],[2,0]]}}
```

Keys are strictly increasing [output seconds, value] pairs with linear interpolation and held endpoints. Angles retain complete turns. Every mode accepts optic_mix (effect blend) and opacity (output alpha). Use effect_graph_controls to replace a key or combine a motion with it. For example, multiply the keyed amount by a saved analysis peak using this control row with your own recording path.

```json
{"node":"lens","property":"optic_amount","axis":"level","combine":"multiply","range":[0,1],"motion":{"kind":"analysis","file":"peaks.json","axes":["peak"],"interpolate":false}}
```

Motion can also use a named rudiment such as sway on axis x. Keep combined values inside the ranges returned by graph.control_descriptors("lens"). Phase offsets the output clock in seconds. Offsets are fractions of frame dimensions. Scale is a multiplier. Colour and simulated light overlays preserve the input alpha. Apply subject effects to an isolated layer. These are original procedural interpretations. Pack artwork, automatic segmentation, and vendor-specific interpolation are outside the renderer.

## Optical modes and controls

Prefix each control below with optic_. Unless specified, values use 0 to 1. Angle is in degrees from -3600 to 3600, x and y range from -1 to 1, scale from 0.01 to 10, sensitivity from 0 to 4, frequency from 0 to 250 and phase from -10000 to 10000.

|Mode|Controls|
|---|---|
|chromatic_zoom|amount spread|
|clone_fan|amount size|
|dark_spell|amount phase|
|directional|amount angle|
|drawing_blur|amount angle|
|drop_in|amount|
|dust|amount phase|
|edge_flash|amount phase|
|explosion|amount phase|
|fire|amount phase|
|fire_trail|amount phase|
|flare|amount x y|
|ghost|amount x y|
|gold|amount|
|halation|amount|
|heartbeat|amount phase frequency|
|hearts|amount phase|
|highlight|amount|
|hue|amount|
|invert|amount|
|light_beam|amount sensitivity phase|
|light_leak|amount phase|
|mini_zoom|amount|
|mirror_y||
|neon_saber|amount phase|
|outline|amount|
|perspective_clone|size|
|plexus|amount phase|
|prism|amount spread softness size|
|psychedelic|amount phase|
|pulse_blur|amount sensitivity|
|rainbow|amount phase|
|retro|x y|
|rgb_split|spread|
|scan|amount phase|
|shake|x y frequency phase|
|shuttle|amount phase|
|signal|amount phase|
|sound_wave|amount phase frequency|
|spin_blur|amount|
|streak|amount angle|
|sway|amount phase|
|terror|amount phase|
|tile|size|
|transform|scale_x scale_y angle x y|
|vortex|amount phase|
|waves|amount phase|
|zoom_blur|amount|

## Two-input transition styles

Use a transition node with progress from 0 to 1 and choose transition_style from blur_dissolve, colour_burn, colour_cool, dip_black, dispersion, energy_burst, exposure_zoom, glass_pan, parallax_left, petal, rise_dissolve, shockwave, signal_crack, soft_dissolve, star_iris, warp_mix. The existing timing and progress motion controls apply.

## Speed

In temporal_fx.time_remap set output_end and supply rate_keys such as [[0,2],[60,0]] for a 60-frame window. The frame offsets must span the entire window starting at zero. Signed rates range from -32 to 32. The sampler integrates linear rates from source_start on each seek. Omit rate when using keys. Audio stays on the programme clock.

## Compositing

Use composite mode linear_dodge for clipped addition in overlapping coverage. vivid_light burns below mid-grey and dodges above it. Both respect layer alpha.
