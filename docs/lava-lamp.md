# Lava lamp and room lighting

[Watch the four-second 60 fps example](lava-lamp.mp4) or [run the source](../examples/lava_lamp.py) with an output MP4 path. Install the effect_graph extra and make FFmpeg available. The silent example pauses motion at two seconds, then doubles the speed at 2.5 seconds while size and brightness continue changing.

![Three rendered vessels with cyan, pink and violet light, a central hole and three separate islands](lava-lamp.png)

The CPU procedural field models convection with overlapping moving density fields. Wax stretches on the way up and spreads at the cold end. It merges with nearby wax and separates again. The silhouette clips a shared field to the visible area. This is a visual approximation without fluid collision or mass conservation at mask boundaries.

## Place a lamp in a scene

```python
from PIL import Image
from framerudiments.lava_lamp import lava_phases, render_lamp, light_room

glass = Image.open("glass.png").convert("L")  # white admits light
walls = Image.open("walls.png").convert("L")  # black protects the monitor
room = Image.open("room.png").convert("RGB")
origin = (120, 60)
phases = lava_phases([1.0] * 120 + [0.0] * 30 + [1.7] * 150, fps=60)
def frame(i):
    lamp = render_lamp(glass, phases[i], size=1.15, intensity=0.9,
                       liquid="#001354", wax_colour="#00bafa", highlight="#c5ffff")
    out = light_room(room, lamp, origin, receiver=walls, strength=0.6, reach=180)
    out.paste(lamp, origin, lamp)
    return out
```

Use an L mask or pass an RGBA image directly to use its alpha. The smallest rectangle containing nonzero coverage defines the vessel. Holes stay clear, feathered edges retain their coverage and islands share one clock. Treat independent vessels as separate masks. Use a clean plate behind partial coverage. For an RGBA scene use alpha_composite instead of masked paste.

| Control | Behaviour |
| --- | --- |
| Speed | Supply one multiplier from 0 to 16 per source frame. A value of 1 runs the default 36-second loop. Set period in seconds. Zero holds position. |
| Size | Scale the radii of the globules from 0.25 to 2.5. |
| Intensity | Multiply painted RGB from 0 to 3, leaving alpha untouched. |
| Seed | Choose a repeatable flow pattern with an integer from 0 to 10000. |
| Strength | Scale the light on the room from 0 to 16. Zero leaves the room unchanged. |
| Reach | Set the Gaussian radius in pixels from 0.25 to 65536. |
| Receiver | Use an L image the size of the room. Grey admits partial light. |

Light follows the alpha-weighted linear RGB energy and bright centre of the rendered lamp. A change of wax colour automatically changes the light. Composite foreground glass, lettering and other protected objects after lighting. Crop the receiver region for large plates.

## Effect graph

Use a procedural_field node with field_type set to lava_lamp, field_alpha_source set to current and field_output set to color. Use field_palette for colour stops. Leave field_scale unset to fit the incoming alpha bounds. Setting field_scale explicitly uses the usual canvas transform. The CPU path also supports grayscale, alpha and vector outputs. Use CPU or auto.

Animate field_lava_size and field_lava_intensity directly. For speed modulation, integrate sampled multipliers once with lava_phases and drive field_phase from the resulting absolute frame index. This preserves positioning through jumps, parallel chunks and pauses. In beat choreography, vary the slope of a field_phase track to change speed. Apply light_room in the scene adapter to direct the light onto a separate receiver.
