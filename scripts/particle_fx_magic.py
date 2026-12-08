"""Original declarative recipes for the magic side of the particle FX gallery."""

from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


Pin = Callable[[str], dict]


def _layer(label, seed, schedule, nodes, *, kind="particles"):
    return {
        "id": label,
        "type": "emitter",
        "kind": kind,
        "bounds": [0, 0, 480, 270],
        "style": {"seed": seed, "trail": 0},
        "program": {"root": "root", "schedule": schedule, "nodes": nodes},
    }


def _rune_sheet(path):
    # Four consecutive cells; completely original geometric marks.
    size = 24
    atlas = Image.new("RGBA", (size * 4, size))
    cells = [
        ((6, 12), (12, 5), (18, 12), (12, 19), (6, 12)),
        ((5, 16), (12, 6), (19, 16), (5, 16), (12, 22), (19, 16)),
        ((12, 3), (12, 20), (5, 13), (19, 13)),
        ((5, 6), (19, 18), (5, 18), (19, 6)),
    ]
    for i, (mark, colour) in enumerate(zip(cells, ["#a1f9ff", "#80b6ff", "#bc95ff", "#ffe4ab"])):
        draw = ImageDraw.Draw(atlas)
        xy = [(x + i * size, y) for x, y in mark]
        draw.line(xy, fill=colour, width=2, joint="curve")
    atlas.save(path)


def spells(root: Path, pin: Pin):
    _rune_sheet(root / "spell-runes.png")
    charge = _layer("rune-charge", 15, {"beats": [0, .5, 1, 1.5]}, {
        "root": {
            "style": {
                "burst_count": 5, "lifetime": 1.28, "fade_in": .13, "fade_out": .24,
                "emitter_x": .3, "emitter_y": .54, "speed": 0, "size": 8,
                "spin": -58, "shape": "square", "softness": 0, "blend": "add",
            },
            "region": {"shape": "ring", "radius": .16, "radius_y": .27},
            "motion": {"kind": "orbit", "centre": [.3, .54], "turns": .8, "contraction": 1.8},
            "particle_sprite": pin("spell-runes.png"),
            "sprite_animation": {"columns": 4, "rows": 1, "cycle_beats": 1, "offset_step": 1},
            "trail": {"seconds": .18, "samples": 4},
        },
    })
    cast = _layer("spell-release", 39, {"beats": [2.5, 5.5]}, {
        "root": {
            "style": {
                "burst_count": 1, "lifetime": .75, "size": 5, "fade_in": 0, "fade_out": 0,
                "emitter_x": .3, "emitter_y": .54, "speed": .75, "direction": -38,
                "spread": 0, "speed_variance": 0, "gravity": 0, "drag": 0,
                "turbulence": 0, "colour": "#d0fbff", "secondary_colour": "#efb2ff",
                "shape": "star", "rotation_randomness": 0, "spin": 160, "blend": "add",
            },
            "motion": {"kind": "target", "points": [[.72, .54]], "arrival": 1},
            "trail": {"seconds": .2, "samples": 8},
            "children": [{"event": "death", "node": "bloom"}],
        },
        "bloom": {
            "style": {
                "burst_count": 22, "lifetime": 1.02, "size": 2.9, "size_growth": -.35,
                "fade_in": 0, "fade_out": .63, "shape": "star", "spread": 360,
                "speed": .82, "speed_variance": .36, "gravity": .28, "drag": 2.6,
                "turbulence": .13, "colour": "#9af7ff", "secondary_colour": "#da8aff",
                "blend": "add",
            },
            "trail": {"seconds": .16, "samples": 5},
        },
    })
    return [charge, cast]


def _lyric_points():
    """Fill original, two-line lyric silhouettes without substituting a text layer."""
    font = ImageFont.load_default(size=38)
    canvas = Image.new("L", (198, 89))
    draw = ImageDraw.Draw(canvas)
    for line, text in enumerate(("WE GLOW", "IN TIME")):
        draw.text((99, 20 + line * 43), text, fill=255, font=font, anchor="mm", stroke_width=1)
    candidates = [(x, y) for y in range(1, 89, 3) for x in range(1, 198, 3) if canvas.getpixel((x, y)) > 150]
    # Keep both lines represented across the point budget, including all word edges.
    count = min(180, len(candidates))
    return [[.075 + .85 * candidates[len(candidates) * n // count][0] / 198,
             .24 + .55 * candidates[len(candidates) * n // count][1] / 89] for n in range(count)]


def lyric_glitter(root: Path, pin: Pin):
    points = _lyric_points()
    return [_layer("glitter-lyrics", 888, {"beats": [1]}, {
        "root": {
            "style": {
                "burst_count": len(points), "lifetime": 3.35, "size": 1.9, "fade_in": .04,
                "fade_out": .14, "emitter_x": .5, "emitter_y": .51,
                "speed": .32, "speed_variance": .65, "spread": 360, "drag": 1.8,
                "turbulence": .18, "colour": "#ffe6a2", "secondary_colour": "#ffcbe4",
                "shape": "star", "spin": 115, "blend": "add",
                "pulse_amount": .38, "pulse_frequency": 3.5,
            },
            "region": {"shape": "box", "radius": .43, "radius_y": .3},
            "motion": {"kind": "target", "points": points, "arrival": .41},
        },
    })]


def portals(root: Path, pin: Pin):
    outer = _layer("portal-ring", 45, {"beats": [0, 2, 4, 6]}, {
        "root": {
            "style": {
                "burst_count": 26, "size": 2.2, "lifetime": 1.7, "fade_in": .09, "fade_out": .3,
                "emitter_x": .5, "emitter_y": .51, "speed": 0, "shape": "disc",
                "colour": "#b77aff", "secondary_colour": "#ff68b0", "blend": "add",
            },
            "region": {"shape": "ring", "radius": .23, "radius_y": .28},
            "motion": {"kind": "orbit", "centre": [.5, .51], "turns": .69, "contraction": .05},
            "trail": {"seconds": .23, "samples": 7},
        },
    })
    inner = _layer("portal-inflow", 475, {"rate": 24}, {
        "root": {
            "style": {
                "burst_count": 1, "size": 2.9, "lifetime": 1.38, "fade_in": .13, "fade_out": .33,
                "emitter_x": .5, "emitter_y": .51, "speed": 0, "shape": "star",
                "colour": "#70f8ef", "secondary_colour": "#d4fbff", "blend": "add",
            },
            "region": {"shape": "ring", "radius": .18, "radius_y": .25},
            "motion": {"kind": "vortex", "centre": [.5, .51], "turns": -1.15, "contraction": 1.6},
            "trail": {"seconds": .12, "samples": 4},
        },
    })
    return [outer, inner]


def vortex_smoke(root: Path, pin: Pin):
    # Several soft puffs trace an expanding side-on spiral, with hot embers
    # flowing through the same screen-space field. Not a fluid simulation.
    haze = _layer("spiralling-haze", 276, {"rate": 27}, {
        "root": {
            "style": {
                "burst_count": 1, "size": 17, "size_growth": .65, "lifetime": 2.25,
                "fade_in": .13, "fade_out": .5, "emitter_x": .5, "emitter_y": .67,
                "speed": .23, "direction": -90, "spread": 44, "speed_variance": .43,
                "drag": .2, "turbulence": .19, "wind": .06, "gravity": 0,
                "colour": "#567fad", "secondary_colour": "#ab81c0", "shape": "soft",
                "softness": .8, "opacity": .37, "stretch": 1.15,
            },
            "region": {"shape": "ring", "radius": .064, "radius_y": .043},
            "motion": {"kind": "vortex", "centre": [.5, .67], "turns": -.78, "contraction": -.46},
            "trail": {"seconds": .19, "samples": 3},
        },
    }, kind="smoke")
    drift = _layer("smoke-embers", 16, {"rate": 19}, {
        "root": {
            "style": {
                "burst_count": 1, "size": 1.9, "lifetime": 1.86, "fade_in": .04, "fade_out": .5,
                "emitter_x": .5, "emitter_y": .67, "speed": .24, "direction": -90, "spread": 55,
                "speed_variance": .6, "drag": .05, "turbulence": .23, "wind": .06, "gravity": 0,
                "colour": "#ffd58d", "secondary_colour": "#e5a7ff", "shape": "star", "blend": "add",
            },
            "region": {"shape": "ring", "radius": .048, "radius_y": .032},
            "motion": {"kind": "vortex", "centre": [.5, .67], "turns": -.78, "contraction": -.5},
            "trail": {"seconds": .15, "samples": 5},
        },
    })
    return [haze, drift]


RECIPES = {
    "spells": ("Runes to release", "Sprite-sheet runes spiral into a cast that releases a second emitter.", spells),
    "lyric-glitter": ("Glitter lyric reveal", "Drifting stars settle onto sampled glyphs to write ‘WE GLOW IN TIME’.",
                      lyric_glitter),
    "portals": ("Phase gate", "Counter-rotating rings and inward-flowing sparks sketch a portal.", portals),
    "vortex-smoke": ("Vortex smoke", "Soft expanding plumes and hot embers twist upward through a stylised vortex.",
                     vortex_smoke),
}
