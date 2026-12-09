"""Seekable CPU artwork for three source-timed transient visualisers."""

import math

from PIL import ImageDraw


def _ink(colour, opacity=1.0):
    return (*colour[:3], round(colour[3] * max(0.0, min(1.0, opacity))))


def _box(point, radius):
    x, y = point
    return x - radius, y - radius, x + radius, y + radius


def _point(center, angle, x_radius, y_radius):
    return center[0] + math.cos(angle) * x_radius, center[1] + math.sin(angle) * y_radius


def _mix(a, b, position):
    return tuple(x + (y - x) * position for x, y in zip(a, b))


def _stroke(scale, width):
    return max(1, round(scale * width))


def _relay(canvas, hits, palette, scale, travel, rendezvous):
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    center = w * 0.5, h * 0.5
    # Fixed lanes: a source never changes position as another source goes quiet.
    stations = (
        (0.14, 0.20),
        (0.86, 0.21),
        (0.14, 0.80),
        (0.86, 0.81),
        (0.49, 0.12),
        (0.49, 0.88),
        (0.09, 0.49),
        (0.91, 0.49),
    )
    anchors = [(x * w, y * h) for x, y in stations]
    arrivals = []
    active_axes = {axis for axis, _, _ in hits}
    for axis, origin in enumerate(anchors):
        tint = palette[axis % len(palette)]
        if axis >= 4 and axis not in active_axes:
            continue
        middle = ((origin[0] + center[0]) * 0.5, origin[1])
        draw.line((origin, middle, center), fill=_ink(tint, 0.19), width=_stroke(scale, 0.004))
        for frac in (0.18, 0.37, 0.56, 0.75):
            tick = _mix(middle, center, frac)
            draw.ellipse(_box(tick, max(1, scale * 0.003)), fill=_ink(tint, 0.34))
        radius = scale * 0.044
        draw.ellipse(_box(origin, radius), outline=_ink(tint, 0.72), width=_stroke(scale, 0.004))
        draw.ellipse(_box(origin, radius * 0.27), fill=_ink(tint, 0.55))

    gate = scale * 0.086
    for mult, opacity in ((1, 0.53), (0.71, 0.25), (0.4, 0.24)):
        draw.ellipse(_box(center, gate * mult), outline=(162, 209, 245, round(255 * opacity)))

    for axis, age, strength in hits:
        origin = anchors[axis]
        tint = palette[axis % len(palette)]
        if age < travel:
            t = age / travel
            elbow = ((center[0] + origin[0]) * 0.5, origin[1])
            # Follow the elbow shown on the static track. Segment weights keep
            # the moving head close to constant physical speed.
            segment = math.dist(origin, elbow)
            split = segment / (segment + math.dist(elbow, center))
            p = (
                _mix(origin, elbow, t / split)
                if t < split
                else _mix(elbow, center, (t - split) / (1 - split))
            )
            q = max(0, t - 0.22)
            a = (
                _mix(origin, elbow, q / split)
                if q < split
                else _mix(elbow, center, (q - split) / (1 - split))
            )
            trail = (a, elbow, p) if q < split < t else (a, p)
            draw.line(
                trail, fill=_ink(tint, 0.45 + strength * 0.39), width=_stroke(scale, 0.012 + strength * 0.012)
            )
            draw.ellipse(_box(p, scale * (0.013 + strength * 0.022)), fill=_ink(tint, 0.95))
            draw.ellipse(_box(p, scale * 0.007), fill=(248, 250, 255, 235))
        elif age - travel < 0.30 + rendezvous:
            arrivals.append((axis, age - travel, strength, tint))

    for axis, arrival, strength, tint in arrivals:
        flash = max(0, 1 - arrival / 0.25) ** 1.6
        if flash > 0:
            draw.arc(
                _box(center, gate * (1 + 2.1 * arrival)),
                start=45 * axis - 19,
                end=45 * axis + 19,
                fill=_ink(tint, (0.45 + 0.54 * strength) * flash),
                width=_stroke(scale, 0.009),
            )

    # Scan chronologically; the most recent earlier arrival on each axis
    # suffices to establish whether any differently coloured pair coincided.
    recent = {}
    bloom = 0.0
    for axis, arrival, strength, _ in sorted(arrivals, key=lambda row: -row[1]):
        for other_axis, (earlier, other_strength) in recent.items():
            if other_axis != axis and earlier - arrival <= rendezvous + 1e-12:
                bloom = max(bloom, (strength + other_strength) / 2 * max(0, 1 - arrival / 0.28))
        recent[axis] = arrival, strength
    if bloom:
        radius = gate * (0.82 + 0.85 * bloom)
        draw.ellipse(
            _box(center, radius), outline=(246, 254, 255, round(230 * bloom)), width=_stroke(scale, 0.015)
        )
        x, y = center
        draw.polygon(
            (
                (x, y - radius),
                (x + radius * 0.23, y - radius * 0.15),
                (x + radius, y),
                (x + radius * 0.23, y + radius * 0.15),
                (x, y + radius),
                (x - radius * 0.23, y + radius * 0.15),
                (x - radius, y),
                (x - radius * 0.23, y - radius * 0.15),
            ),
            fill=(245, 252, 255, round(240 * bloom)),
        )


def _shadow(canvas, hits, palette, scale, seed, lifetime):
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    horizon = h * 0.77
    draw.polygon(
        [(w * 0.065, h * 0.17), (w * 0.25, horizon), (w * 0.96, horizon), (w * 0.78, h * 0.17)],
        fill=(35, 26, 45, 155),
        outline=(127, 93, 122, 125),
    )
    for j in range(11):
        x = w * (0.16 + j * 0.077)
        draw.line((x, horizon, x - w * 0.19, h * 0.17), fill=(190, 135, 151, 34))
        draw.line((x, horizon + h * 0.056, x, horizon + h * 0.076), fill=(190, 135, 151, 98))
    draw.line((w * 0.12, horizon + h * 0.052, w * 0.94, horizon + h * 0.052), fill=(190, 135, 151, 126))

    for axis, age, strength in hits:
        fade = max(0, 1 - age / lifetime)
        if not fade:
            continue
        x = w * (0.86 - 0.66 * age / lifetime)
        y = horizon - h * (0.06 + 0.07 * (axis % 4))
        radius = scale * (0.068 + 0.155 * strength)
        tint = palette[axis % len(palette)]
        teeth = 3 + axis % 5
        tilt = (seed % 31) * 0.08 + (axis % 7) * 0.29
        # Cast long ink shapes over the surface. A thin vertical timestamp
        # marker remains separate even when the two silhouettes overlap.
        shadow = (x + radius * 0.20, y + radius * 0.34)
        for projected in (1.12, 0.95):
            points = [
                _point(
                    shadow,
                    tilt + j * math.pi / teeth,
                    radius * projected * (1 if j % 2 == 0 else 0.39),
                    radius * projected * (1.1 if j % 2 == 0 else 0.47),
                )
                for j in range(2 * teeth)
            ]
            draw.polygon(points, fill=(7, 9, 18, round(210 * fade)))

        shape = [
            _point(
                (x, y),
                tilt + j * math.pi / teeth,
                radius * (1 if j % 2 == 0 else 0.44),
                radius * (1.1 if j % 2 == 0 else 0.49),
            )
            for j in range(2 * teeth)
        ]
        draw.polygon(shape, fill=_ink(tint, fade * (0.43 + strength * 0.43)))
        draw.line([*shape, shape[0]], fill=_ink(tint, fade * 0.94), width=_stroke(scale, 0.005))
        stamp = (x, horizon + h * 0.051)
        draw.line((x, y + radius * 0.6, x, stamp[1]), fill=_ink(tint, fade * 0.68))
        draw.ellipse(_box(stamp, scale * 0.008), fill=_ink(tint, fade))


def _glass(canvas, bands, hits, palette, scale, seed, lifetime):
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    # Trapezoids have a common perspective and independent leads. Peaks ring
    # in the pane identified by axis, not whichever band is currently loudest.
    glass = []
    for i, level in enumerate(bands):
        x = w * (0.20 + i * 0.30)
        m = math.sin(i * 1.45 + seed % 29) * h * 0.028
        y = h * 0.5 + m
        dx, dy = w * 0.12, h * 0.33
        slant = dx * (0.11 + 0.38 * level)
        corners = (
            (x - dx + slant, y - dy),
            (x + dx - slant * 0.18, y - dy + dy * 0.095),
            (x + dx + slant * 0.28, y + dy),
            (x - dx - slant * 0.38, y + dy * 0.89),
        )
        draw.polygon(corners, fill=_ink(palette[i], 0.09 + 0.31 * level))
        draw.line(
            (*corners, corners[0]), fill=_ink(palette[i], 0.55 + 0.35 * level), width=_stroke(scale, 0.004)
        )
        # Diagonal optical veins move with each pane's own saved energy.
        for k in range(1, 6):
            p, q = _mix(corners[0], corners[3], k / 6), _mix(corners[1], corners[2], max(0, (k - 1.4) / 6))
            draw.line((p, q), fill=_ink(palette[i], 0.16 + 0.11 * level), width=_stroke(scale, 0.003))
        glass.append((x, y, dx, dy))

    for axis, age, strength in hits:
        pane = axis % len(glass)
        level = bands[pane]
        x, y, dx, dy = glass[pane]
        sustain = lifetime * (0.30 + 0.70 * level)
        if age >= sustain:
            continue
        fade = (1 - age / sustain) ** (1.9 - 0.56 * level)
        tint = palette[axis % len(palette)]
        center = (x + dx * 0.32 * math.sin(axis + seed * 0.04), y + dy * 0.155 * math.cos(axis * 1.7))
        for j in range(4):
            frac = min(1, age / sustain * 0.73 + j * 0.09)
            rx = dx * (0.10 + frac * (0.66 + strength * 0.21))
            ry = dy * (0.045 + frac * (0.47 + level * 0.29))
            phase = (j * 27 + axis * 9 - age * (220 + 170 * pane)) % 360
            draw.arc(
                (center[0] - rx, center[1] - ry, center[0] + rx, center[1] + ry),
                phase,
                phase + 250,
                fill=_ink(tint, fade * (0.76 + 0.23 * strength) * (1 - j * 0.13)),
                width=_stroke(scale, (0.004 + strength * 0.009) * (1 - j * 0.12)),
            )
        draw.ellipse(
            _box(center, scale * (0.008 + 0.019 * strength) * fade), fill=(253, 251, 245, round(225 * fade))
        )


def draw_transient(mode, canvas, bands, hits, now, palette, seed, lifetime, travel, rendezvous):
    """Draw exclusively from source-selected hit ages and bands, never from old frames."""
    scale = min(canvas.size)
    if scale < 8:
        return
    if mode == "stem-relay":
        _relay(canvas, hits, palette, scale, travel, rendezvous)
    elif mode == "transient-shadow-theatre":
        _shadow(canvas, hits, palette, scale, seed, lifetime)
    elif mode == "resonant-glass":
        _glass(canvas, bands, hits, palette, scale, seed, lifetime)
    else:
        raise ValueError(f"Unrecognised transient visualiser: {mode}")
