"""History-free procedural material studies for the music-reactive effect pack."""

from math import cos, exp, pi, sin, tau
from random import Random

from PIL import Image, ImageDraw


MATTER_MODES = ("foil-fold", "ferrofluid-bloom", "crystal-faults", "woven-metal")
WHITE = (249, 251, 255)
INK = (5, 10, 21)


def _mix(left, right, weight):
    weight = min(1.0, max(0.0, weight))
    return tuple(round(a * (1.0 - weight) + b * weight) for a, b in zip(left, right, strict=True))


def _reflect(tint, light):
    return _mix(INK, tint, min(1, light * 1.28)) if light < .78 else _mix(tint, WHITE, (light - .78) * 3.45)


def _foil(ink, size, t, bands, hit, colors, rand, controls):
    width, height = size
    size_unit = min(size)
    low, mid, high = bands
    amount, density = controls["amount"], controls["density"]
    # Broad foil casting a row of narrow, specular fold lines. Its silhouette and
    # normals change together; the film isn't simply tinted by the spectrum.
    count = 5 + round(7 * density)
    span = min(width * .92, size_unit * 1.42)
    depth = size_unit * (.25 + .07 * low * amount)
    left = width * .5 - span / 2
    offset = rand.uniform(-pi, pi)
    ridge = []
    for i in range(count + 1):
        x = left + span * i / count
        ang = i * .91 + t * 1.9 + offset
        fold = 1 if i % 2 else -1
        fan = (i / count - .5) * .26
        lift = size_unit * (.056 * cos(ang) + fold * (.02 + low * .048 * amount))
        crest = (x + depth * fan, height * .48 + lift)
        top = (x - depth * (.22 + fan * 1.7), height * .48 - depth + lift * .38)
        bottom = (x + depth * (.32 + fan), height * .48 + depth + lift * .65)
        ridge.append((top, crest, bottom))
    def faceted_edge(a, b, c, d, index, lower):
        tint = colors[(index + lower) % len(colors)]
        drift = t * 2.5 + index * 1.6 + (pi / 2 if lower else 0)
        edge = max(0, cos(drift + mid * 2.2 * amount))
        shine = .20 + edge**3 * .66 + hit * .16 * amount
        ink.polygon((a, b, c, d), fill=(*_reflect(tint, shine), 237))
        stripes = 8
        for j in range(stripes):
            f = j / stripes
            g = (j + 1) / stripes
            peak = .34 + .23 * sin(drift)
            light = min(1.0, shine * .61 + .68 * exp(-((f - peak) * (4 + high * 13 * amount))**2))
            def point(x, y, s):
                return tuple(a + (b - a) * s for a, b in zip(x, y, strict=True))
            ink.polygon((point(a, d, f), point(b, c, f), point(b, c, g), point(a, d, g)),
                        fill=(*_reflect(tint, light), 245))
        ink.line((a, b), fill=(*_reflect(tint, .79 + .14 * hit * amount), 245), width=max(1, round(size_unit * .007)))
    for i, (a, b) in enumerate(zip(ridge, ridge[1:])):
        faceted_edge(a[0], b[0], b[1], a[1], i, 0)
        faceted_edge(a[1], b[1], b[2], a[2], i, 1)


def _ferro(ink, size, t, bands, hit, colors, rand, controls):
    width, height = size
    unit = min(size)
    low, mid, high = bands
    amount, density = controls["amount"], controls["density"]
    center = width * .5, height * .50
    poles = 8 + round(density * 11)
    samples = poles * 12
    theta = rand.uniform(-pi, pi) + t * .45 * (1 + mid * amount)
    radius = unit * (.248 + .05 * low * amount)
    spike = .13 + amount * (.46 * low + .22 * hit)
    coords = []
    for i in range(samples):
        angle = tau * i / samples
        peak = (.5 + .5 * cos(poles * (angle - theta)))**5
        breathing = .95 + .10 * cos(3 * angle + t * 1.83) + .06 * sin(5 * angle - t * .9)
        shell = radius * (breathing + spike * peak)
        coords.append((angle, shell))
    def rim(scale, squash=1.0):
        return [
            (center[0] + cos(a) * r * scale, center[1] + sin(a) * r * squash * scale) for a, r in coords
        ]
    ink.polygon(rim(1.07, .92), fill=(*_mix(INK, colors[-1], .20), 90))
    # Nested contours and individual glints suggest wet, black fluid.
    for j in range(22):
        factor = 1 - j * .032
        shine = exp(-((factor - .92) * 33)**2) * (.78 + .22 * high * amount)
        ring = _mix(INK, colors[j % 2 % len(colors)], .11 + shine * .72)
        ink.polygon(rim(factor, .88), fill=(*ring, 246))
    inner, outer = rim(.54, .88), rim(.985, .88)
    for j in range(0, samples, 3):
        a, b = j, (j + 3) % samples
        angle = coords[j][0]
        shine = max(0, cos(angle - theta * .72 - .55)) ** (3 + 8 * high * amount)
        bounce = max(0, cos(angle - theta * .72 + 1.37)) ** 4
        tint = colors[(j // 6) % len(colors)]
        ink.polygon((inner[a], outer[a], outer[b], inner[b]),
                    fill=(*_reflect(tint, min(1.0, .22 + .76 * shine + .28 * bounce)), 244))
    edge = rim(.91, .88)
    for j in range(0, samples, 2):
        a, b = j, (j + 2) % samples
        level = max(0, cos(coords[a][0] - theta * .72 - .15))**12
        if level > .08:
            ink.line((edge[a], edge[b]), fill=(*_reflect(colors[0], .57 + .43 * level), 252),
                     width=max(1, round(unit * (.008 * level + .002))))


def _crystals(ink, size, t, bands, hit, colors, rand, controls):
    width, height = size
    unit = min(size)
    low, mid, high = bands
    amount, density = controls["amount"], controls["density"]
    count = 11 + round(density * 13)
    fan = rand.uniform(-pi, pi)
    center = width * .5, height * .58
    # An oblique cluster of elongated facets. The low band changes separation,
    # mids refract along their axis, treble adds fine outer cleavage glints.
    for i in range(count):
        a = fan + i * 2.39996323
        distance = unit * (.02 + (i / count)**.62 * (.26 + .09 * low * amount))
        x = center[0] + cos(a) * distance * 1.18
        y = center[1] + sin(a) * distance * .52
        angle = a * .53 - pi / 2 + .18 * cos(t * 1.5 + i) + mid * .23 * amount
        vx, vy = cos(angle), sin(angle)
        tx, ty = -vy, vx
        breadth = unit * rand.uniform(.032, .073)
        length = unit * rand.uniform(.13, .29) * (1 + hit * .56 * amount)
        cap = (x + vx * length, y + vy * length)
        tip = (x + vx * length * 1.24 + tx * breadth * .23, y + vy * length * 1.24 + ty * breadth * .23)
        a0, b0 = (x - tx * breadth, y - ty * breadth), (x + tx * breadth, y + ty * breadth)
        ac, bc = (cap[0] - tx * breadth, cap[1] - ty * breadth), (cap[0] + tx * breadth, cap[1] + ty * breadth)
        tint = colors[i % len(colors)]
        light = .30 + .55 * max(0, cos(angle + t * 1.7 + i * .34)) + hit * .16 * amount
        ink.polygon((a0, ac, tip, bc, b0), fill=(*_reflect(tint, light * .64), 245))
        ink.polygon(((x, y), cap, tip, ac, a0), fill=(*_reflect(tint, light), 250))
        ink.polygon((ac, cap, tip), fill=(*_reflect(tint, min(1.0, light + .24)), 250))
        streak = .54 + high * .28 * amount + .18 * hit * amount
        ink.line((a0, ac, tip, bc, b0), fill=(*_reflect(tint, streak), 247),
                 width=max(1, round(unit * (.003 + .003 * high * amount))))
        # Layered fracture planes stop at the metal/crystal silhouette.
        for j in (.45, .71):
            at = (x + j * vx * length, y + j * vy * length)
            end = (at[0] + .92 * tx * breadth, at[1] + .92 * ty * breadth)
            ink.line((at, end), fill=(*_reflect(tint, light * .92), 238), width=max(1, round(unit * .003)))


def _woven(ink, size, t, bands, hit, colors, rand, controls):
    width, height = size
    unit = min(size)
    low, mid, high = bands
    amount, density = controls["amount"], controls["density"]
    count = 5 + round(density * 8)
    unit = max(1, unit)
    span = unit * (.76 + .09 * low * amount)
    step = span / (count - 1)
    x0, y0 = (width - span) / 2, (height - span) / 2
    phase = rand.uniform(-pi, pi)
    wave = step * (.12 + .25 * amount * mid)
    width_px = max(3, round(step * (.52 + .22 * amount * low)))
    def point(vertical, i, at):
        shift = wave * sin(at / span * tau + t * 2 + phase + i * .37)
        along = [-step, span + step]
        at = max(along[0], min(along[1], at))
        if vertical:
            return (x0 + i * step + shift, y0 + at)
        return (x0 + at, y0 + i * step - shift)
    def cord(vertical, index, start, stop):
        segments = max(3, round(16 * (stop - start) / span))
        path = [point(vertical, index, start + (stop - start) * i / segments)
                for i in range(segments + 1)]
        tint = colors[(index + int(vertical)) % len(colors)]
        level = .32 + .43 * (.5 + .5 * cos(index * .63 - t * 2 - float(vertical))) + hit * amount * .15
        body = _reflect(tint, level)
        ink.line(path, fill=(*INK, 248), width=width_px + max(2, round(unit * .016)), joint="curve")
        ink.line(path, fill=(*body, 250), width=width_px, joint="curve")
        rr = max(1, round(width_px * .19))
        highlight = [(x - rr * int(vertical), y - rr * int(not vertical)) for x, y in path]
        ink.line(highlight, fill=(*_reflect(tint, min(1.0, level + .22 + .19 * high * amount)), 245),
                 width=rr, joint="curve")
    for i in range(count):
        cord(True, i, -.41 * step, span + .41 * step)
    for i in range(count):
        cord(False, i, -.41 * step, span + .41 * step)
    # Repaint staggered vertical crossings to model the alternating over-under.
    for row in range(count):
        for col in range(row % 2, count, 2):
            cord(True, col, (row - .47) * step, (row + .47) * step)


_DRAW = dict(zip(MATTER_MODES, (_foil, _ferro, _crystals, _woven), strict=True))


def render_matter(mode, size, time, beat, bands, hits, palette, seed, controls):
    """Draw one independent PIL tile; peak influence does not accumulate across frames."""
    mode_draw = _DRAW[mode]
    artist = Random(seed)
    phase = controls.get("phase", 0.0)
    # Beat provides restrained movement even when no spectrum recording is present.
    t = time * (0.18 + 0.87 * controls["speed"]) + phase * tau + .10 * sin(tau * beat)
    impact = max((strength * exp(-3.2 * age) for age, strength in hits), default=0.0)
    image = Image.new("RGBA", size)
    mode_draw(ImageDraw.Draw(image), size, t, bands, impact, palette, artist, controls)
    return image
