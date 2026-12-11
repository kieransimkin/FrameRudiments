"""Generated visual artwork and native recipes for kinetic particle effects."""

import math
from random import Random

from PIL import Image, ImageDraw

W, H = 480, 270
BOUNDS = [0, 0, W, H]


def _paint_plate(top, bottom, decorate):
    image = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(image)
    for y in range(H):
        row = tuple(round(x + (z - x) * y / (H - 1)) for x, z in zip(top, bottom))
        draw.line((0, y, W - 1, y), fill=(*row, 255))
    decorate(draw)
    return image


def _plate(root, pin, slug, top, bottom, decorate):
    image = _paint_plate(top, bottom, decorate)
    name = f"{slug}-stage.png"
    image.save(root / name)
    return dict(
        id=f"{slug}-stage", type="sprite", asset=pin(name), center=[W / 2, H / 2], width=W, bounds=BOUNDS
    )


def _layer(name, seed, schedule, root, **children):
    return dict(
        id=name,
        type="emitter",
        kind="particles",
        bounds=BOUNDS,
        style=dict(seed=seed),
        program=dict(root="root", schedule=schedule, nodes=dict(root=root, **children)),
    )


def pulse(target, low, high, *, step=0.5, accents=(1.0, 0.45), release=0.30):
    """A local live control sourced from the project's exact musical clock."""
    return dict(
        target=f"style.{target}",
        axis="pulse",
        range=[low, high],
        motion=dict(kind="beat-envelope", subdivision_beats=step, accents=list(accents), release=release),
    )


def circle(target, low, high, *, axis="x", rate=0.5):
    """Use an interpolated native DanceRudiments movement in authored recipes."""
    return dict(
        target=f"style.{target}",
        axis=axis,
        range=[low, high],
        motion=dict(kind="named", pattern="circle", rate=rate, interpolate=True),
    )


def _node(*, trail=None, region=None, impact=None, children=(), sprite=None, live=(), **style):
    node = dict(
        style={
            **dict(
                emitter_width=0,
                emitter_height=0,
                burst_count=1,
                size_growth=0,
                speed_variance=0,
                turbulence=0,
                drag=0,
                rotation_randomness=0,
                fade_in=0,
                blend="alpha",
            ),
            **style,
        },
        motion={"kind": "ballistic"},
    )
    if trail is not None:
        node["trail"] = {"seconds": trail[0], "samples": trail[1]}
    if region is not None:
        shape, radius, radius_y = region
        node["region"] = dict(shape=shape, radius=radius, radius_y=radius_y)
    if impact is not None:
        node["impact_y"] = impact
    if children:
        node["children"] = [
            dict(event=event, node=target, inherit_velocity=velocity) for event, target, velocity in children
        ]
    if sprite is not None:
        node["particle_sprite"] = sprite
    if live:
        node["live_modulations"] = list(live)
    return node


def _dots(draw, seed, n, area, colours, size=1):
    rng = Random(seed)
    for _ in range(n):
        x = rng.randrange(area[0], area[2])
        y = rng.randrange(area[1], area[3])
        draw.ellipse((x, y, x + size, y + size), fill=rng.choice(colours))


def _city(draw):
    _dots(draw, 29, 90, (4, 4, W - 4, 208), ("#253553", "#365077", "#514765", "#745b6b"))
    draw.ellipse((373, 21, 397, 45), fill="#a79ab5")
    draw.ellipse((378, 19, 402, 40), fill="#0c1427")
    rng = Random(13)
    x = 0
    while x < W:
        width = rng.randrange(12, 29)
        top = rng.randrange(225, 260)
        draw.rectangle((x, top, x + width, H), fill="#0a1321")
        for wy in range(top + 5, H - 5, 6):
            for wx in range(x + 4, x + width - 2, 6):
                if rng.random() < 0.43:
                    draw.rectangle(
                        (wx, wy, wx + 1, wy + 2), fill=rng.choice(("#ac735e", "#71566b", "#deb98e"))
                    )
        x += width + rng.randrange(1, 3)


def _firework(x, y, beat, seed, colour, tint, burst_style, *, split=False):
    launch = _node(
        emitter_x=x,
        emitter_y=y,
        speed=0.8,
        gravity=1.6,
        direction=-90,
        spread=0,
        size=3.3,
        lifetime=0.64,
        fade_out=0.1,
        colour="#fff1cd",
        secondary_colour="#ffe1a6",
        opacity=0.97,
        shape="soft",
        trail=(0.26, 9),
        children=(("apex", "burst", 0),),
    )
    # A ring uses a tight initial speed band. A willow has mixed speeds and
    # larger gravity, so the arcs visibly spill downwards instead of forming a disc.
    burst = _node(
        direction=0,
        spread=360,
        fade_out=0.58,
        colour=colour,
        secondary_colour=tint,
        opacity=0.95,
        shape="soft",
        trail=(0.21, 7),
        children=(("death", "glint", 0.10),) if split else (),
        live=(pulse("trail_opacity", 0.10, 0.53), circle("hue", -28, 38)),
        **burst_style,
    )
    nodes = {"burst": burst}
    if split:
        nodes["glint"] = _node(
            burst_count=2,
            direction=0,
            spread=360,
            speed=0.10,
            speed_variance=0.39,
            gravity=0.18,
            size=1.9,
            lifetime=0.23,
            opacity=0.73,
            fade_out=1,
            shape="star",
            spin=80,
            colour="#e7f9ff",
            secondary_colour="#fbdbff",
        )
    return _layer(f"firework-{seed}", seed, {"beats": [beat], "align_event": "apex"}, launch, **nodes)


def fireworks(root, pin):
    scene = [_plate(root, pin, "fireworks", (8, 15, 35), (37, 24, 54), _city)]
    scene += [
        _firework(
            0.25,
            0.58,
            2,
            11,
            "#f4a3ff",
            "#fcd692",
            dict(burst_count=48, speed=0.31, speed_variance=0.07, gravity=0.15, size=2.6, lifetime=0.92),
        ),
        _firework(
            0.64,
            0.56,
            4,
            12,
            "#8feaff",
            "#e7f9ff",
            dict(burst_count=62, speed=0.38, speed_variance=0.39, gravity=0.17, size=2.5, lifetime=0.96),
            split=True,
        ),
        _firework(
            0.49,
            0.60,
            6,
            13,
            "#ffb75c",
            "#fff1ae",
            dict(burst_count=57, speed=0.37, speed_variance=0.42, gravity=0.55, size=2.7, lifetime=0.89),
        ),
    ]
    return scene


def _basin(draw):
    for idx in range(5):
        y = 240 + idx * 6
        draw.arc(
            (32 - idx * 16, y - 27, 446 + idx * 16, y + 24),
            0,
            180,
            fill=("#3e6887", "#2e5472", "#183751", "#21405a", "#173249")[idx],
            width=1,
        )
    for x, y in ((125, 224), (240, 224), (355, 224)):
        draw.ellipse((x - 17, y - 4, x + 17, y + 6), fill="#345a72", outline="#a2c2d7")
        draw.ellipse((x - 8, y - 3, x + 8, y + 1), fill="#152a49")
        draw.ellipse((x - 2, y - 3, x + 2, y + 1), fill="#b8eefb")
    _dots(draw, 23, 55, (12, 8, W - 12, 195), ("#152a43", "#22425c", "#2a5571"))


def _ring(root, pin, name, colour):
    size = 96
    picture = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(picture)
    for pad, alpha, line_width in ((6, 40, 3), (8, 155, 3), (11, 84, 2)):
        draw.ellipse((pad, pad, size - 1 - pad, size - 1 - pad), outline=(*colour, alpha), width=line_width)
    draw.arc((8, 8, size - 9, size - 9), 198, 296, fill=(*colour, 229), width=3)
    picture.save(root / name)
    return pin(name)


def fountains(root, pin):
    layers = [_plate(root, pin, "fountains", (8, 24, 43), (16, 60, 79), _basin)]
    ripple = _ring(root, pin, "fountain-ripple.png", (157, 224, 255))
    for n, (x, hue, beam) in enumerate(
        ((0.26, "#9bbdff", 0.75), (0.5, "#99f2ff", 0.99), (0.74, "#c3a8ff", 0.76))
    ):
        jet = _node(
            emitter_x=x,
            emitter_y=0.82,
            direction=-90,
            spread=15,
            speed=beam,
            speed_variance=0.19,
            gravity=1.85,
            size=2.6,
            opacity=0.92,
            lifetime=1.8,
            fade_out=0.14,
            shape="soft",
            colour=hue,
            secondary_colour="#f0feff",
            impact=0.85,
            trail=(0.092, 4),
            children=(("impact", "spray", 0.03), ("impact", "ripple", 0)),
            live=(pulse("trail_opacity", 0.07, 0.55), pulse("size", 1.85, 3.5), circle("hue", -14, 25)),
        )
        spray = _node(
            burst_count=3,
            direction=-90,
            spread=130,
            speed=0.18,
            speed_variance=0.31,
            gravity=1.55,
            size=1.8,
            opacity=0.88,
            fade_out=0.56,
            lifetime=0.31,
            shape="soft",
            colour="#a7e9ff",
            secondary_colour="#d2f3ff",
        )
        ring = _node(
            sprite=ripple,
            direction=0,
            speed=0,
            shape="disc",
            size=4.8,
            stretch=0.27,
            size_growth=6,
            opacity=0.40,
            fade_out=1,
            lifetime=0.42,
        )
        layers.append(
            _layer(f"jet-{n}", 80 + n, {"rate": 17 if n == 1 else 12}, jet, spray=spray, ripple=ring)
        )
    return layers


def _sea(draw, phase):
    draw.ellipse((306, 21, 389, 104), fill="#f2b983")
    for y in range(70, 91, 3):
        half = 6 + round((y - 70) * 0.68)
        draw.line((347 - half, y, 347 + half, y), fill="#d99576")

    def swell(point):
        x, y = point
        w = max(0, 1 - abs(x - 212) / 130)
        return x + 9 * w * math.sin(phase), y + 7 * w * math.cos(phase)

    draw.polygon(
        [
            swell(p)
            for p in (
                (0, 140),
                (75, 135),
                (124, 117),
                (177, 83),
                (217, 73),
                (248, 83),
                (291, 126),
                (350, 146),
                (W, 158),
                (W, H),
                (0, H),
            )
        ],
        fill="#113a58",
    )
    for amp, y, colour, shift in (
        (13, 164, "#1b6174", 0),
        (11, 180, "#2d8390", 0.8),
        (11, 205, "#1e566e", 2),
        (9, 240, "#3d8d9a", 0.3),
    ):
        points = [(x, y + amp * math.sin(x / 49 + shift - phase)) for x in range(0, W + 1, 4)]
        draw.polygon([*points, (W, H), (0, H)], fill=colour)
    path = [
        (0, 141),
        (75, 136),
        (122, 119),
        (152, 97),
        (178, 83),
        (201, 77),
        (219, 77),
        (239, 85),
        (251, 96),
        (257, 111),
        (248, 119),
        (231, 118),
    ]
    path = [swell(p) for p in path]
    draw.line(path, fill="#88c5bb", width=3, joint="curve")
    draw.line([(x, y + 6) for x, y in path], fill="#2b7183", width=2, joint="curve")
    _dots(draw, 70, 125, (2, 146, W - 2, H - 4), ("#7bb9b6", "#3d7f8a", "#61949a"))


def breaking_waves(root, pin):
    columns, rows = 8, 4
    atlas = Image.new("RGBA", (W * columns, H * rows))
    for i in range(columns * rows):
        phase = math.tau * i / (columns * rows)
        art = _paint_plate((28, 53, 73), (67, 113, 118), lambda draw: _sea(draw, phase))
        atlas.paste(art, (i % columns * W, i // columns * H))
    name = "breaking-waves-atlas.png"
    atlas.save(root / name)
    layers = [
        dict(
            id="breaking-wave-swell",
            type="sprite",
            asset=pin(name),
            center=[W / 2, H / 2],
            width=W,
            bounds=BOUNDS,
            sprite_animation=dict(columns=columns, rows=rows, cycle_beats=4),
        )
    ]
    # Successive beat accents carry the active crest through the drawn wave.
    for n, (x, y, beats) in enumerate(
        ((0.365, 0.318, [0, 4]), (0.445, 0.285, [0.5, 4.5]), (0.515, 0.352, [1, 5]))
    ):
        crest = _node(
            emitter_x=x,
            emitter_y=y,
            burst_count=13,
            direction=-27,
            spread=64,
            speed=0.35,
            speed_variance=0.53,
            wind=0.15,
            gravity=1.03,
            size=2.9,
            opacity=0.89,
            lifetime=1.36,
            fade_out=0.23,
            trail=(0.13, 5),
            region=("line", 0.032, 0.013),
            shape="soft",
            colour="#cdfbf1",
            secondary_colour="#88e3dc",
            impact=0.63,
            children=(("impact", "spray", 0.06),),
            live=(pulse("trail_opacity", 0.09, 0.65), circle("hue", -22, 20)),
        )
        spray = _node(
            burst_count=5,
            direction=-90,
            spread=150,
            speed=0.17,
            speed_variance=0.54,
            gravity=0.7,
            wind=0.15,
            size=2.1,
            lifetime=0.45,
            opacity=0.8,
            fade_out=0.73,
            trail=(0.06, 3),
            shape="soft",
            colour="#ecfff5",
            secondary_colour="#b4f5ec",
        )
        schedule = {"beats": beats}
        if n == 1:
            schedule = {
                "signal": {
                    "motion": dict(kind="beat-envelope", phase_beats=0.5, accents=[1, 0, 0, 0], release=0.26),
                    "axis": "pulse",
                    "threshold": 0.55,
                    "release": 0,
                    "cooldown_beats": 1,
                    "sample_hz": 120,
                },
                "quantize": {"subdivision": 2, "mode": "nearest", "window_beats": 0.1},
            }
        layers.append(_layer(f"crest-{n}", 60 + n, schedule, crest, spray=spray))
    return layers


def _underwater(draw):
    for idx in range(15):
        x, end = 16 + idx * 33, 42 + idx * 32
        draw.line((x, H, end, 161 + 15 * (idx % 4)), fill=("#13304a", "#204265", "#145268")[idx % 3], width=2)
    for idx in range(8):
        x = idx * 81
        draw.arc((x - 67, -98, x + 171, 46), 22, 153, fill="#315e80", width=1)
    _dots(draw, 37, 130, (0, 53, W, H), ("#0e3e5c", "#295473", "#367487"))
    for x in range(0, W, 20):
        y = int(260 + 6 * math.sin(x * 0.021))
        draw.ellipse((x - 8, y - 5, x + 12, y + 9), fill="#0b273f")


def _bubble_sprite(root, pin):
    sheet = Image.new("RGBA", (4 * 64, 64))
    colours = [(143, 237, 255), (201, 185, 255), (136, 250, 212), (255, 191, 229)]
    for i, colours_rgb in enumerate(colours):
        bubble = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(bubble)
        draw.ellipse((4, 4, 59, 59), fill=(39, 112, 157, 84), outline=(*colours_rgb, 220), width=2)
        draw.ellipse((7, 7, 56, 56), outline=(*colours_rgb, 89), width=1)
        draw.arc((10, 10, 53, 53), 205, 263, fill=(243, 255, 255, 246), width=4)
        draw.arc((12, 12, 52, 52), 32, 87, fill=(*colours_rgb, 181), width=3)
        draw.ellipse((20, 14, 25, 18), fill=(239, 255, 255, 208))
        sheet.alpha_composite(bubble, (64 * i, 0))
    sheet.save(root / "bubble-cells.png")
    return pin("bubble-cells.png")


def bubble_pops(root, pin):
    layers = [_plate(root, pin, "bubble-pops", (16, 57, 84), (7, 17, 37), _underwater)]
    bubble = _bubble_sprite(root, pin)
    ring_sprite = _ring(root, pin, "bubble-ring.png", (170, 247, 255))
    rise = _node(
        sprite=bubble,
        burst_count=4,
        emitter_x=0.51,
        emitter_y=0.89,
        direction=-90,
        speed=0.37,
        speed_variance=0.35,
        spread=43,
        drag=0.19,
        size=12,
        size_growth=0.17,
        lifetime=1.3,
        opacity=0.95,
        fade_out=0.05,
        turbulence=0.23,
        turbulence_frequency=2,
        spin=17,
        shape="disc",
        region=("line", 0.22, 0.02),
        children=(("death", "droplets", 0.11), ("death", "ring", 0)),
        live=(pulse("sprite_frame_offset", 0, 3),),
    )
    rise["sprite_animation"] = dict(columns=4, rows=1, cycle_beats=2, offset_step=1)
    droplets = _node(
        burst_count=12,
        direction=0,
        spread=360,
        speed=0.21,
        speed_variance=0.36,
        gravity=0.4,
        size=2.0,
        opacity=0.89,
        lifetime=0.36,
        fade_out=0.79,
        trail=(0.07, 3),
        shape="soft",
        colour="#c3feff",
        secondary_colour="#ea9aff",
        live=(pulse("size", 1.1, 3.0), circle("path_x", -0.018, 0.018, rate=0.75)),
    )
    ring = _node(
        sprite=ring_sprite,
        direction=0,
        speed=0,
        size=11,
        size_growth=3.4,
        opacity=0.79,
        lifetime=0.27,
        fade_out=1,
        shape="disc",
    )
    layers.append(
        _layer(
            "bubble-school",
            28,
            {"beats": [3, 4, 5, 6, 7], "align_event": "death"},
            rise,
            droplets=droplets,
            ring=ring,
        )
    )
    return layers


RECIPES = {
    "fireworks": (
        "Fireworks",
        "Pink rings, cyan blooms and amber willow trails burst at the apex, including the bar downbeat.",
        fireworks,
    ),
    "fountains": (
        "Fountains",
        "Three ballistic water jets spawn secondary droplets and spreading rings on basin contact.",
        fountains,
    ),
    "breaking-waves": (
        "Breaking Waves",
        "A moving, stylised crest sends beat-driven spindrift into a second splash.",
        breaking_waves,
    ),
    "bubble-pops": (
        "Bubble Pops",
        "Independently phased iridescent bubbles pop into rings and droplets at their own positions.",
        bubble_pops,
    ),
}
