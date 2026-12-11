"""Original declarative recipes for the magic side of the particle FX gallery."""

from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from particle_fx_kinetic import circle, pulse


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
    charge = _layer(
        "rune-charge",
        15,
        {"beats": [0, 0.5, 1, 1.5]},
        {
            "root": {
                "style": {
                    "burst_count": 5,
                    "lifetime": 1.28,
                    "fade_in": 0.13,
                    "fade_out": 0.24,
                    "emitter_x": 0.3,
                    "emitter_y": 0.54,
                    "speed": 0,
                    "size": 8,
                    "spin": -58,
                    "shape": "square",
                    "softness": 0,
                    "blend": "add",
                },
                "region": {"shape": "ring", "radius": 0.16, "radius_y": 0.27},
                "motion": {"kind": "orbit", "centre": [0.3, 0.54], "turns": 0.8, "contraction": 1.8},
                "particle_sprite": pin("spell-runes.png"),
                "sprite_animation": {"columns": 4, "rows": 1, "cycle_beats": 1, "offset_step": 1},
                "trail": {"seconds": 0.18, "samples": 4},
                "live_modulations": [
                    pulse("sprite_frame_offset", 0, 3),
                    circle("path_x", -0.032, 0.032, rate=0.75),
                ],
            },
        },
    )
    cast = _layer(
        "spell-release",
        39,
        {
            "cue_labels": ["SPELL"],
            "quantize": {"subdivision": 2, "mode": "nearest", "window_beats": 0.15},
        },
        {
            "root": {
                "style": {
                    "burst_count": 1,
                    "lifetime": 0.75,
                    "size": 5,
                    "fade_in": 0,
                    "fade_out": 0,
                    "emitter_x": 0.3,
                    "emitter_y": 0.54,
                    "speed": 0.75,
                    "direction": -38,
                    "spread": 0,
                    "speed_variance": 0,
                    "gravity": 0,
                    "drag": 0,
                    "turbulence": 0,
                    "colour": "#d0fbff",
                    "secondary_colour": "#efb2ff",
                    "shape": "star",
                    "rotation_randomness": 0,
                    "spin": 160,
                    "blend": "add",
                },
                "motion": {"kind": "target", "points": [[0.72, 0.54]], "arrival": 1},
                "trail": {"seconds": 0.2, "samples": 8},
                "children": [{"event": "death", "node": "bloom"}],
            },
            "bloom": {
                "style": {
                    "burst_count": 22,
                    "lifetime": 1.02,
                    "size": 2.9,
                    "size_growth": -0.35,
                    "fade_in": 0,
                    "fade_out": 0.63,
                    "shape": "star",
                    "spread": 360,
                    "speed": 0.82,
                    "speed_variance": 0.36,
                    "gravity": 0.28,
                    "drag": 2.6,
                    "turbulence": 0.13,
                    "colour": "#9af7ff",
                    "secondary_colour": "#da8aff",
                    "blend": "add",
                },
                "trail": {"seconds": 0.16, "samples": 5},
                "live_modulations": [
                    pulse("size", 1.65, 3.8),
                    circle("path_y", -0.038, 0.038, axis="y", rate=0.75),
                ],
            },
        },
    )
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
    return [
        [
            0.075 + 0.85 * candidates[len(candidates) * n // count][0] / 198,
            0.24 + 0.55 * candidates[len(candidates) * n // count][1] / 89,
        ]
        for n in range(count)
    ]


def lyric_glitter(root: Path, pin: Pin):
    points = _lyric_points()
    return [
        _layer(
            "glitter-lyrics",
            888,
            {"beats": [1]},
            {
                "root": {
                    "style": {
                        "burst_count": len(points),
                        "lifetime": 3.35,
                        "size": 1.9,
                        "fade_in": 0.04,
                        "fade_out": 0.14,
                        "emitter_x": 0.5,
                        "emitter_y": 0.51,
                        "speed": 0.32,
                        "speed_variance": 0.65,
                        "spread": 360,
                        "drag": 1.8,
                        "turbulence": 0.18,
                        "colour": "#ffe6a2",
                        "secondary_colour": "#ffcbe4",
                        "shape": "star",
                        "spin": 115,
                        "blend": "add",
                        "pulse_amount": 0.38,
                        "pulse_frequency": 3.5,
                    },
                    "region": {"shape": "box", "radius": 0.43, "radius_y": 0.3},
                    "motion": {"kind": "target", "points": points, "arrival": 0.41},
                    "live_modulations": [
                        pulse("size", 1.0, 2.7, accents=(1.0, 0.6)),
                        circle("hue", -24.0, 32.0, rate=0.75),
                    ],
                },
            },
        )
    ]


def portals(root: Path, pin: Pin):
    outer = _layer(
        "portal-ring",
        45,
        {
            "grid": {
                "every_beats": 2,
                "phase_beats": 0,
                "subdivision": 4,
                "swing": 0.18,
                "accents": [1.0, 0.22, 0.0, 0.37],
            },
        },
        {
            "root": {
                "style": {
                    "burst_count": 26,
                    "size": 2.2,
                    "lifetime": 1.7,
                    "fade_in": 0.09,
                    "fade_out": 0.3,
                    "emitter_x": 0.5,
                    "emitter_y": 0.51,
                    "speed": 0,
                    "shape": "disc",
                    "colour": "#b77aff",
                    "secondary_colour": "#ff68b0",
                    "blend": "add",
                },
                "region": {"shape": "ring", "radius": 0.23, "radius_y": 0.28},
                "motion": {"kind": "orbit", "centre": [0.5, 0.51], "turns": 0.69, "contraction": 0.05},
                "trail": {"seconds": 0.23, "samples": 7},
                "live_modulations": [
                    pulse("trail_opacity", 0.15, 0.75),
                    circle("path_x", -0.06, 0.06, rate=0.375),
                ],
            },
        },
    )
    inner = _layer(
        "portal-inflow",
        475,
        {"rate": 24},
        {
            "root": {
                "style": {
                    "burst_count": 1,
                    "size": 2.9,
                    "lifetime": 1.38,
                    "fade_in": 0.13,
                    "fade_out": 0.33,
                    "emitter_x": 0.5,
                    "emitter_y": 0.51,
                    "speed": 0,
                    "shape": "star",
                    "colour": "#70f8ef",
                    "secondary_colour": "#d4fbff",
                    "blend": "add",
                },
                "region": {"shape": "ring", "radius": 0.18, "radius_y": 0.25},
                "motion": {"kind": "vortex", "centre": [0.5, 0.51], "turns": -1.15, "contraction": 1.6},
                "trail": {"seconds": 0.12, "samples": 4},
            },
        },
    )
    return [outer, inner]


def vortex_smoke(root: Path, pin: Pin):
    # Several soft puffs trace an expanding side-on spiral, with hot embers
    # flowing through the same screen-space field. Not a fluid simulation.
    haze = _layer(
        "spiralling-haze",
        276,
        {"rate": 27},
        {
            "root": {
                "style": {
                    "burst_count": 1,
                    "size": 17,
                    "size_growth": 0.65,
                    "lifetime": 2.25,
                    "fade_in": 0.13,
                    "fade_out": 0.5,
                    "emitter_x": 0.5,
                    "emitter_y": 0.67,
                    "speed": 0.23,
                    "direction": -90,
                    "spread": 44,
                    "speed_variance": 0.43,
                    "drag": 0.2,
                    "turbulence": 0.19,
                    "wind": 0.06,
                    "gravity": 0,
                    "colour": "#567fad",
                    "secondary_colour": "#ab81c0",
                    "shape": "soft",
                    "softness": 0.8,
                    "opacity": 0.37,
                    "stretch": 1.15,
                },
                "region": {"shape": "ring", "radius": 0.064, "radius_y": 0.043},
                "motion": {"kind": "vortex", "centre": [0.5, 0.67], "turns": -0.78, "contraction": -0.46},
                "trail": {"seconds": 0.19, "samples": 3},
                "live_modulations": [
                    pulse("opacity", 0.21, 0.44, step=1, release=0.59),
                    circle("path_x", -0.038, 0.038, rate=0.375),
                ],
            },
        },
        kind="smoke",
    )
    drift = _layer(
        "smoke-embers",
        16,
        {"rate": 19},
        {
            "root": {
                "style": {
                    "burst_count": 1,
                    "size": 1.9,
                    "lifetime": 1.86,
                    "fade_in": 0.04,
                    "fade_out": 0.5,
                    "emitter_x": 0.5,
                    "emitter_y": 0.67,
                    "speed": 0.24,
                    "direction": -90,
                    "spread": 55,
                    "speed_variance": 0.6,
                    "drag": 0.05,
                    "turbulence": 0.23,
                    "wind": 0.06,
                    "gravity": 0,
                    "colour": "#ffd58d",
                    "secondary_colour": "#e5a7ff",
                    "shape": "star",
                    "blend": "add",
                },
                "region": {"shape": "ring", "radius": 0.048, "radius_y": 0.032},
                "motion": {"kind": "vortex", "centre": [0.5, 0.67], "turns": -0.78, "contraction": -0.5},
                "trail": {"seconds": 0.15, "samples": 5},
            },
        },
    )
    return [haze, drift]


RECIPES = {
    "spells": (
        "Runes to release",
        "Beat-charged runes spiral inward before off-grid cues snap to the beat subdivisions.",
        spells,
    ),
    "lyric-glitter": (
        "Glitter lyric reveal",
        "Drifting stars settle onto sampled glyphs to write ‘WE GLOW IN TIME’.",
        lyric_glitter,
    ),
    "portals": ("Phase gate", "Accented, swung subdivisions feed a pair of counter-rotating rings.", portals),
    "vortex-smoke": (
        "Vortex smoke",
        "Soft expanding plumes and hot embers twist upward through a stylised vortex.",
        vortex_smoke,
    ),
}
