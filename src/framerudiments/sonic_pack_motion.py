"""Procedural, directly seekable graphic motion scenes for the effects pack."""
from math import cos, exp, pi, sin, tau
from random import Random

from PIL import Image, ImageDraw

MOTION_MODES = ("orbit-engraver", "afterimage-tiles", "glass-chimes", "kinetic-zippers")


def _ink(rgb, alpha=255):
    return (*rgb, max(0, min(255, int(alpha))))


def _mix(a, b, amount):
    return tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def _pen(pixels, unit):
    return max(1, round(pixels * unit / 216))


def _strike(hits, decay):
    # Pairwise max leaves the dynamics stable if peak tracks overlap.
    return max((power * exp(-max(0.0, age) / decay) for age, power in hits), default=0.0)


def _orbit(draw, size, now, beat, bands, hits, colors, rng, style):
    """An offset multi-lobe lathe with indexed engraver needles."""
    w, h = size
    u = min(size)
    cx, cy = w / 2, h / 2
    low, mid, high = bands
    amount, speed, density, phase = style
    hit = _strike(hits, 0.28) * amount
    spin = beat * (0.04 + 0.07 * speed) + tau * phase
    rows = 7 + round(density * 11)
    steps = 200 + round(80 * density)
    outer = u * (0.33 + 0.036 * low * amount + 0.017 * hit)
    offset = rng.uniform(0, tau)
    draw.ellipse((cx - outer, cy - outer, cx + outer, cy + outer),
                 outline=_ink(colors[2], 125), width=_pen(1.4, u))
    guide = outer * 1.08
    for i in range(48):
        a = offset + tau * i / 48
        long = 1.08 if i % 4 == 0 else 1.035
        draw.line((cx + cos(a) * guide, cy + sin(a) * guide,
                   cx + cos(a) * guide * long, cy + sin(a) * guide * long),
                  fill=_ink(colors[i % 4], 105), width=_pen(1, u))
    for i in range(rows):
        f = i / max(1, rows - 1)
        base = outer * (0.36 + 0.46 * f)
        lobes = 5 + (i // 5) % 3
        points = []
        for j in range(steps + 1):
            a = j * tau / steps
            wave = cos(lobes * a + f * 3.7 + spin + offset)
            detail = sin((lobes + 4) * a - 2.0 * spin + f * 6.1)
            radial = base + outer * (0.14 + 0.07 * mid * amount + hit * 0.05) * wave
            radial += outer * (0.045 + 0.025 * high * amount) * detail
            points.append((cx + cos(a + spin * 0.19) * radial, cy + sin(a + spin * 0.19) * radial))
        color = _mix(colors[0], colors[1], f)
        draw.line(points, fill=_ink(color, 118 + 105 * f + 24 * hit), width=_pen(0.95 + f * 0.6, u))
    for j in range(3):
        a = spin * (2.5 + 0.35 * j) + tau * j / 3 + now * 0.17
        r = outer * (0.77 + j * 0.07)
        x, y = cx + r * cos(a), cy + r * sin(a)
        t = u * (0.014 + hit * 0.023)
        draw.polygon([(x + cos(a) * t, y + sin(a) * t),
                      (x + cos(a + 2.3) * t, y + sin(a + 2.3) * t),
                      (x + cos(a - 2.3) * t, y + sin(a - 2.3) * t)], fill=_ink(colors[3], 215))
    r = max(1.0, u * (0.008 + 0.014 * hit))
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_ink(colors[3], 220))


def _tiles(draw, size, now, beat, bands, hits, colors, rng, style):
    """Mosaic of independent procedural snapshots replayed at fixed beat offsets."""
    w, h = size
    u = min(size)
    low, mid, high = bands
    amount, speed, density, phase = style
    unit_count = 3 + round(1.5 * density)
    step = u / (unit_count + 0.6)
    cols = max(2, int(w / step))
    rows = max(2, int(h / step))
    outer_x = (w - cols * step) / 2
    outer_y = (h - rows * step) / 2
    cursor = rng.uniform(-pi, pi)
    flash = _strike(hits, 0.23) * amount
    for row in range(rows):
        for col in range(cols):
            index = row * cols + col
            age = (col + row) * 0.245 + ((index * 7) % 3) * 0.11
            x = outer_x + (col + 0.5) * step
            y = outer_y + (row + 0.5) * step
            pad = step * 0.43
            outline = colors[(row + 2 * col) % 4]
            draw.rounded_rectangle((x - pad, y - pad, x + pad, y + pad), radius=step * 0.055,
                                   outline=_ink(outline, 104), width=_pen(1, u))
            # Reconstruct older procedural shapes from their clock positions,
            # not from a mutable cache or by tinting the current framebuffer.
            for echo in range(3 + round(density * 2), -1, -1):
                tick = beat - age - echo * 0.39
                angle = cursor + tick * (0.55 + speed * 0.48) + phase * tau + col * 0.29
                sample = now - age * 0.38 - echo * 0.105
                q = pad * (0.44 + 0.21 * low * amount + 0.10 * sin(sample * 2.3 + row))
                ex = x + cos(angle) * pad * (0.24 + 0.10 * amount * mid)
                ey = y + sin(angle * 1.43 + 0.35) * pad * 0.28
                shape = [(ex + q * cos(angle + j * tau / 4),
                          ey + q * sin(angle + j * tau / 4)) for j in range(4)]
                ink = colors[(echo + index) % 4]
                alpha = (187 + 56 * flash + 22 * high * amount) / (1 + echo * 0.65)
                if echo == 0:
                    # Ink behind the newest slice makes the less recent,
                    # offset outlines legible on dark and light footage.
                    draw.polygon(shape, fill=_ink(ink, alpha * 0.34))
                draw.line([*shape, shape[0]], fill=_ink(ink, alpha), width=_pen(2 if echo == 0 else 1, u))
            marker = step * (0.016 + flash * 0.008)
            draw.ellipse((x - pad + 4, y + pad - 4 - marker, x - pad + 4 + marker, y + pad - 4),
                         fill=_ink(colors[3], 109 + 100 * flash))


def _chimes(draw, size, now, beat, bands, hits, colors, rng, style):
    """Suspended translucent bars; group energies bend and tint their glass."""
    w, h = size
    u = min(size)
    amount, speed, density, phase = style
    count = 6 + round(density * 6) + (3 if w > h else 0)
    spacing = w * 0.85 / count
    rail_y = h * (0.19 if w <= h else 0.14)
    fall = min(u * 0.60, h * 0.58)
    attack = _strike(hits, 0.31) * amount
    draw.line((w * 0.06, rail_y, w * 0.94, rail_y), fill=_ink(colors[2], 167), width=_pen(2, u))
    draw.line((w * 0.09, rail_y - 4, w * 0.91, rail_y - 4), fill=_ink(colors[2], 85), width=_pen(1, u))
    for i in range(count):
        a = i / max(1, count - 1)
        band = bands[min(2, int(3 * a))]
        local = rng.uniform(-0.4, 0.4)
        x = w * 0.075 + (i + 0.5) * spacing
        length = fall * (0.84 - 0.41 * a + 0.14 * local)
        anchor = rail_y + fall * (0.16 + 0.065 * cos(i * 0.9))
        oscillation = sin(now * (1.25 + speed * 4.3) + i * 0.74 + phase * tau)
        flex = (0.14 + (band * 0.76 + attack * 0.72) * amount) * spacing * oscillation
        r = spacing * (0.29 + 0.05 * band * amount)
        bottom_x = x + flex
        top_x = x + flex * 0.22
        y_end = anchor + length
        tint = _mix(colors[i % 3], colors[3], (band * 0.52 + attack * 0.22) * amount)
        draw.line((x, rail_y, top_x, anchor + r * 0.35), fill=_ink(colors[2], 160), width=_pen(1, u))
        pane = [(top_x - r, anchor), (top_x + r * 0.72, anchor),
                (bottom_x + r, y_end - r * 0.30), (bottom_x + r * 0.48, y_end),
                (bottom_x - r * 0.82, y_end), (bottom_x - r, y_end - r * 0.28)]
        draw.polygon(pane, fill=_ink(tint, 67 + 101 * band * amount + attack * 50),
                     outline=_ink(tint, 222), width=_pen(1, u))
        draw.line((top_x - r * 0.34, anchor + 2, bottom_x - r * 0.29, y_end - 4),
                  fill=_ink(colors[3], 159 + band * amount * 77), width=_pen(1.3, u))
        for tick in range(1, 4):
            t = tick / 4
            xt = top_x * (1 - t) + bottom_x * t
            yt = anchor + length * t
            draw.line((xt - r * 0.82, yt, xt - r * 0.20, yt - 1),
                      fill=_ink(colors[3], 78 + (tick % 2) * 35), width=_pen(1, u))
        ring = u * (0.022 + attack * 0.078)
        if attack > .07:
            draw.arc((bottom_x - ring, y_end - ring, bottom_x + ring, y_end + ring),
                     15, 165, fill=_ink(tint, 200 * attack), width=_pen(1, u))


def _zippers(draw, size, now, beat, bands, hits, colors, rng, style):
    """Offset teeth on two opposing spines create a moving closing seam."""
    w, h = size
    u = min(size)
    low, mid, high = bands
    amount, speed, density, phase = style
    vertical = h > w
    span = h if vertical else w
    normal = w if vertical else h
    teeth = 11 + round(density * 12) + round(max(0, span / u - 1) * 5)
    step = span * 0.89 / teeth
    push = _strike(hits, 0.37) * amount
    drift0 = rng.uniform(-0.6, 0.6)
    gauge = u * (0.19 + 0.03 * low * amount)
    centre = normal / 2

    def point(s, r):
        return (r, s) if vertical else (s, r)

    for side in (-1, 1):
        color = colors[(side + 1) // 2]
        glow = colors[2 + (side + 1) // 2]
        spine, rail = [], []
        for i in range(teeth):
            s = span * 0.055 + step * (i + (0.30 if side > 0 else 0.70))
            swing = (s / span) * tau * 2 + drift0 + now * (0.80 + speed) + phase * tau
            flex = cos(swing + side * 0.6) * u * (0.024 + 0.059 * mid * amount)
            gap = u * (0.022 + 0.115 * push) * (0.36 + 0.64 * abs(sin(swing)))
            ripple = sin((i / teeth) * tau + beat * 0.46 + side * 0.26)
            slip = (0.18 + amount * high * 0.16) * step * ripple
            edge = centre + flex + side * gauge
            inner = centre + flex + side * gap
            shoulder = edge * 0.33 + inner * 0.67
            spine.append(point(s + slip, edge))
            rail.append(point(s + slip, edge + side * 0.065 * u))
            poly = [point(s - step * 0.43 + slip, edge), point(s + step * 0.39 + slip, edge),
                    point(s + step * 0.45 + slip, shoulder),
                    point(s + step * 0.22 + slip, inner), point(s - step * 0.20 + slip, inner),
                    point(s - step * 0.36 + slip, shoulder)]
            ink = _mix(color, glow, 0.18 + 0.29 * ripple + 0.22)
            draw.polygon(poly, fill=_ink(ink, 211), outline=_ink(glow, 205), width=_pen(1, u))
            draw.line((point(s - step * 0.2 + slip, shoulder),
                       point(s + step * 0.18 + slip, inner)), fill=_ink(glow, 225), width=_pen(1.2, u))
        draw.line(spine, fill=_ink(color, 242), width=_pen(3.0, u))
        draw.line(rail, fill=_ink(glow, 99), width=_pen(1, u))
        for i, p in enumerate(rail):
            if i % 3 == 0:
                x, y = p
                r = max(1, 1.9 * u / 216)
                draw.ellipse((x - r, y - r, x + r, y + r), fill=_ink(glow, 196))


def render_motion(mode, size, time, beat, bands, hits, palette, seed, controls):
    """Draw the selected native-size layer with no mutable frame history."""
    painters = dict(zip(MOTION_MODES, (_orbit, _tiles, _chimes, _zippers)))
    if mode not in painters:
        raise ValueError(f"Unknown graphic motion effect: {mode}")
    layer = Image.new("RGBA", size)
    colors = tuple(tuple(palette[i % len(palette)][:3]) for i in range(4))
    style = tuple(float(controls.get(name, value)) for name, value in (
        ("amount", 0.8), ("speed", 0.55), ("density", 0.6), ("phase", 0.0),
    ))
    painters[mode](ImageDraw.Draw(layer), size, time, beat, bands, hits, colors, Random(seed), style)
    return layer
