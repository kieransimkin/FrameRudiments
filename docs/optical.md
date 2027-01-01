# Optical motion

## Editable graph library

[Watch the silent 60 fps study](media/optical-library.mp4). Read each group left to right, top to bottom.
The first two seconds show the aurora border, capsule meter, braided wave and golden rain with shafts.
The next two show a heart stroke, a pop gesture on a cutout, amber plasma and a spiral flare.
The last two show a heart tunnel, violet shock, powder burst and spinning zoom. All plates are synthetic.

![The four transitions halfway through the final group](media/optical-library.png)

Install the effect_graph extra. Version 1.9 ships [421 graph recipes](../src/framerudiments/optical_recipes.json).
Each call returns an independent dictionary. Change the individual nodes, add keyframes or bind them to motion.

```python
from framerudiments.optical_presets import recipe_names, recipe
from framerudiments.effect_graph import EffectGraph

print(recipe_names())
graph = recipe("heart_tunnel", start_beat=8, duration_beats=2)
print(EffectGraph(graph).source_ids)
```

Connect the source IDs to your graph inputs. Use plate for the outgoing image and next for the incoming one.
Matte examples also require a mask. Supply an isolated RGBA plate for outlines and title gestures.
The renderer does not infer subjects, track poses or reproduce proprietary artwork. A copy node passes its input through.
The 50 colour recipes are original SDR interpretations. Use a calibrated cube strip when exact grades matter.
Meter and wave shapes are procedural. Bind optic_amount to a measured recording for level response.

With start_beat, each of the 71 transition recipes runs once on the project's source beat clock.
Set clock.beat_timeline to a file reference with path and SHA-256 for the StemLab v1 map of the exact audio.
Keep estimated timelines marked estimated. A saved detector report with numeric beats can instead use
clock.beat_grid. Use only one clock. The example starts at beat 8 and holds the next plate from beat 10.
Without timing, joins have a preview progress value. Replace it with progress from a beat envelope or
recorded analysis to pulse between plates. A pulse can reverse the join.

Use title_graph("pop") from the same module for a one-second entrance and exit.
For manual edits, specify one curve per interval in optic_easing. Each key retains its exact value.
The available names are linear, hold, smooth, ease_in and ease_out. Omitting a track keeps it linear.

```json
{"type":"optical","id":"window","inputs":["plate"],"optic":"mask_heart","optic_amount":1,
 "optic_keys":{"optic_size":[[0,0.1],[0.4,0.8],[1.2,0.8],[1.6,0.1]]},
 "optic_easing":{"optic_size":["ease_out","hold","ease_in"]}}
```

The mask cuts the input alpha. Use optic_softness for feathering, optic_angle in degrees,
optic_x and optic_y for the centre offset, and optic_scale_x and optic_scale_y to stretch the shape.
For channel_balance the signed warmth, contrast and saturation controls adjust red, green and blue gain respectively.

## Optical controls

[Play the silent 60 fps demonstration](media/optical.mp4). Each second shows one operation on synthetic plates in reading order.

![Prism separation, left parallax, drawing blur and star iris](media/optical.png)

Install the effect_graph extra. Add a CPU node to an effect graph. Omitting optic selects an identity transform.

```json
{"id":"lens","type":"optical","inputs":["background"],"optic":"directional",
 "optic_keys":{"optic_angle":[[0,275.19],[2,818.12]],"optic_amount":[[0,0],[1,1],[2,0]]}}
```

Keys are strictly increasing [output seconds, value] pairs with linear interpolation and held endpoints. Angles retain complete turns. Every mode accepts optic_mix (effect blend) and opacity (output alpha). Use effect_graph_controls to replace a key or combine a motion with it. For example, multiply the keyed amount by a saved analysis peak using this control row. Save the [synthetic peak recording](media/music-recording.json) beside the project as music-recording.json. At 120 BPM the peak begins half a second in. For your own recording, replace both the relative path and SHA-256 digest.

```json
{"node":"lens","property":"optic_amount","axis":"level","combine":"multiply","range":[0,1],"motion":{"kind":"analysis","file":{"path":"music-recording.json","sha256":"96016d3b413d15eee1c86d35aeb7b571044b29ab07b5e2f79161c5d500991966"},"axes":["peak"],"interpolate":false}}
```

Motion can also use a named rudiment such as sway on axis x. Keep combined values inside the ranges returned by graph.control_descriptors("lens"). Phase offsets the output clock in seconds. Offsets are fractions of frame dimensions. Scale is a multiplier. Colour and simulated light overlays preserve the input alpha. Apply subject effects to an isolated layer. These are original procedural interpretations. Pack artwork, automatic segmentation, and vendor-specific interpolation are outside the renderer.

## Extended optics in 1.8

[Play the twelve-second silent study at 60 fps](media/extended-optics.mp4). Reading left to right across each row, each second alternates between an optical node with a keyed amount and a two-input transition.

![Anamorphic flare, pinwheel, band focus, colour distance, VCR, RGB spin, rings, neon mosaic, kaleidoscope, wormhole, sun rays and doorway](media/extended-optics.png)

For a focus pull, animate optic_size on tilt_circle. Move its centre using optic_x and optic_y relative to the middle of the image. Use tilt_band with optic_angle for a tilted focal plane. In colour_distance, similar regions arrive first. Uniform plates still crossfade continuously.

The bars are a stylised pattern. Bind the amount to an analysis peak for amplitude response or use a native spectrum visualiser for actual frequency bins. For low-frequency flicker, set optic_frequency explicitly. Animating phase scrubs the pattern relative to the output clock.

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
|anamorphic|amount x y angle spread softness size|
|arc_slide|amount phase angle|
|audio_bars|amount phase frequency|
|blue_tint|amount|
|bokeh|amount size phase|
|box_blur|amount size|
|breathe|amount phase frequency|
|cartoon|amount size|
|checker|amount size|
|colour_focus|amount angle spread|
|crosshatch|amount size angle|
|duotone|amount angle|
|edge_blur|amount size softness|
|emboss|amount|
|expose|amount|
|film_bars|amount size|
|film_roll|amount phase|
|fisheye|amount size x y|
|flash_zoom|amount phase frequency|
|fly_out|amount phase angle|
|fog|amount phase size|
|gradient|amount angle spread|
|grain|amount phase|
|grain_blur|amount size phase|
|halftone|amount size angle|
|kaleido|amount size angle|
|light_trail|amount phase angle spread|
|lightning|amount phase x y|
|liquid_split|amount phase spread|
|magnify|amount size x y|
|metal|amount angle|
|mirror_tile|amount size|
|mirror_x|amount|
|mosaic|amount size|
|oil|amount size|
|pencil|amount size|
|pendulum|amount angle frequency phase|
|perspective_tile|amount size x y|
|petals|amount phase size|
|poster|amount size|
|progress_bar|amount size|
|rgb_shadow|amount x y|
|rgb_stroke|amount spread|
|rgb_sweep|amount phase angle spread|
|scanlines|amount phase frequency|
|sepia|amount|
|shock_ring|amount phase size softness|
|snow|amount phase size|
|sparkles|amount phase size|
|split_focus|amount size angle|
|strobe|amount phase frequency|
|sun_rays|amount x y spread phase|
|swing_zoom|amount phase frequency angle|
|tilt_band|amount size x y softness angle|
|tilt_circle|amount size x y softness|
|twist_blur|amount size angle phase|
|vcr|amount phase spread|
|vertical_stretch|amount phase frequency|
|vignette|amount size softness|
|vortex_rings|amount frequency phase size angle softness|
|zoom_focus|amount size softness x y|
|afterglow|amount spread phase|
|ascii|amount size|
|burst_lines|amount phase size|
|colour_bands|amount angle frequency phase|
|colour_echo|amount spread phase|
|crystal|amount size angle|
|depth_focus|amount size softness|
|depth_haze|amount size|
|disperse|amount spread phase|
|ember_outline|amount size phase|
|film_scratches|amount phase size|
|frost|amount size phase|
|gradient_wash|amount phase angle|
|halos|amount size phase|
|heart_iris|amount size|
|ink|amount size|
|ink_outline|amount size phase|
|jigsaw|amount size|
|lens_facets|amount size angle|
|lightning_edge|amount phase size|
|neon_outline|amount size softness phase|
|neon_shadow|amount size phase x y|
|palette_cycle|amount phase frequency|
|paper_outline|amount size phase|
|prism_flares|amount size angle phase|
|rain|amount phase size|
|rainbow_outline|amount size phase|
|rolling_shutter|amount phase frequency|
|rose_shower|amount phase size|
|shadow_echo|amount spread phase|
|silhouette|amount|
|split_light|amount angle|
|spotlight|amount size softness x y|
|stacked_outline|amount size|
|stained_glass|amount size|
|thermal|amount phase|
|tunnel|amount phase size angle|
|waveform_ring|amount frequency phase size|
|wind_smear|amount size angle|
|woven|amount size angle|
|auto_levels|amount size|
|blinds|amount size angle|
|bubbles|amount phase size|
|clarity|amount size|
|cube_strip|amount size|
|denoise|amount size softness|
|diamonds|amount size angle|
|disc|amount size angle|
|equalize|amount|
|grade|amount contrast saturation exposure warmth gamma|
|mono|amount|
|planet|amount x y size phase|
|ribbon|amount phase size angle|
|scales|amount size angle|
|smooth_skin|amount size softness|
|engraving|amount size frequency angle|
|frame_border|amount size angle|
|light_balance|amount shadows highlights|
|plane|amount pitch yaw angle size x y|
|point_light|amount size x y softness warmth|
|selective_colour|amount size x y softness|

## Perspective and lighting

The plane mode rotates a flat image in perspective around its centre. Pitch, yaw and angle are X, Y and Z in degrees. Size controls focal distance and amount scales the pose. Use a separate point_light node for each pool of light. Grade shadows and highlights independently from -1 to 1 with light_balance.

## Colour correction and lookup tables

The grade operator defaults to neutral. Exposure accepts -3 to 3 stops. Gamma uses a power of two from -2 to 2. Contrast, warmth and saturation accept -1 to 1. Use optic_amount for overall strength. Smooth skin uses a soft chroma selection and local contrast, without face detection.

For cube_strip connect the picture first, then an opaque colour table image on a second source at the same canvas size. Use N horizontal tiles, each N by N. Red increases left to right in each tile, green increases downwards, blue increases from tile to tile. Set optic_size to (N - 2) / 30 for N from 2 to 32. The canvas must be at least N squared pixels wide and N pixels high. The renderer reads cell centres and interpolates the colour cube. Use your own licensed table.

## Isolated subjects and depth

Use a transparent subject plate for the outline, shadow and echo effects. Composite the result over a separate background. The echoes duplicate the current plate at different offsets. For earlier frames use temporal_fx.motion_echoes. Supply a second input to depth_focus or depth_haze for a greyscale depth map registered to the colour plate. White is near, black is far. A single input uses brightness as a proxy. Neither operator runs an inference model.

![Cutout effects on a transparent star](media/cutout-study.png)

The upper row shows neon, stacked and ember outlines. The lower row shows coloured copies, dispersion and a neon shadow. The background was added after the effect.

## Two-input transition styles

Use a transition node with progress from 0 to 1 and choose transition_style from blur_dissolve, colour_burn, colour_cool, dip_black, dispersion, energy_burst, exposure_zoom, glass_pan, parallax_left, petal, rise_dissolve, shockwave, signal_crack, soft_dissolve, star_iris, warp_mix. Additional styles include colour_distance, colour_violet, doorway, double_zoom, drop_in, evaporate, fast_blur_zoom, flashback, glitch_dissolve, glitter, holi, light_pass, neon_mosaic, phantom_in, phantom_out, phantom_up, pinwheel, pixel_steps, push_pull, random_dissolve, reverse_black, rgb_bloom, rgb_spin, roll_clockwise, round_pull, shake_zoom, shape_split, shutter, skew_split, slide_push, spiral_wipe, wormhole. The existing timing and progress motion controls apply.

## Speed

In temporal_fx.time_remap set output_end and supply rate_keys such as [[0,2],[60,0]] for a 60-frame window. The frame offsets must span the entire window starting at zero. Signed rates range from -32 to 32. The sampler integrates linear rates from source_start on each seek. Omit rate when using keys. Audio stays on the programme clock.

## Compositing

Use composite mode linear_dodge for clipped addition in overlapping coverage. vivid_light burns below mid-grey and dodges above it. Both respect layer alpha.

### Mirrored repeat

Use an optical graph node with `"optic": "mirror_repeat_2x2"` to repeat an input twice horizontally and mirror the upper row vertically against the upright lower row. `optic_mix` (0–1) blends the repeated layout with the original; transparent pixels are resampled in premultiplied colour. It also works in ordered native clip optics.

### Original-alpha contours

An `alpha_contour` clip-optics stage creates independent outline and halo branches from the originally placed/keyed or segmented source, then composites them underneath the current ordered clip effects. Provide `width`, `spread`, `blur`, `strength`, a 2–8 colour `palette`, and `core_color` (null uses a gradient). Optional `clock: "beat"` and `period_beats` give palette cycling and `pulse_depth` aligned to the programme beat clock; prefer beat periods when the BPM is known. An authored source-, clip- or timeline-clock period in seconds remains available for editor imports. This is a reusable key/matte-driven contour, not RGB edge detection.
