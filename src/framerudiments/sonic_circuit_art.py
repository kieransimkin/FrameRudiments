"""A native PCB-style atlas with arc-length-pinned signal packets."""

from bisect import bisect_right
from functools import lru_cache
import math
import random

from PIL import Image, ImageDraw, ImageFont


def _clamp(value, lo=0.0, hi=1.0):
    return min(hi, max(lo, value))


def _ink(colour, amount):
    return (*colour[:3], round(_clamp(amount) * 255))


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _box(x, y, rx, ry=None):
    ry = rx if ry is None else ry
    return x - rx, y - ry, x + rx, y + ry


def _pipe(a, b):
    """PCB chamfer: two axial leads joined by a 45-degree diagonal."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if abs(dx) > abs(dy):
        lead = (abs(dx) - abs(dy)) * 0.5
        sign = 1 if dx > 0 else -1
        pts = (a, (ax + lead * sign, ay), (bx - lead * sign, by), b)
    else:
        lead = (abs(dy) - abs(dx)) * 0.5
        sign = 1 if dy > 0 else -1
        pts = (a, (ax, ay + lead * sign), (bx, by - lead * sign), b)
    return tuple(p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 1e-8)


class _Route:
    def __init__(self, points):
        self.points = points
        cumulative = [0.0]
        for a, b in zip(points, points[1:]):
            cumulative.append(cumulative[-1] + math.dist(a, b))
        self.cumulative = cumulative

    def _at(self, distance):
        i = max(0, bisect_right(self.cumulative, distance) - 1)
        if i >= len(self.points) - 1:
            return self.points[-1], i
        start, stop = self.cumulative[i : i + 2]
        return _mix_point(self.points[i], self.points[i + 1], (distance - start) / (stop - start)), i

    def head_and_tail(self, progress, tail):
        distance = self.cumulative[-1] * _clamp(progress)
        head, high = self._at(distance)
        start, low = self._at(max(0.0, distance - tail))
        return head, (start, *self.points[low + 1 : high + 1], head)


def _mix_point(a, b, t):
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


@lru_cache(maxsize=24)
def _font(path, size):
    return ImageFont.truetype(path, size=size) if path else ImageFont.load_default(size=size)


class CircuitArt:
    """Draw the fixed atlas and explicitly supplied route/packet state."""

    def __init__(self, nodes, routes, font_path, seed):
        self.nodes = tuple(nodes)
        self.routes = tuple(routes)
        self.font_path = font_path
        self.seed = seed
        self._cached = None

    def _geometry(self, size):
        if self._cached is not None and self._cached[0] == size:
            return self._cached[1]
        w, h = size
        short = min(size)
        m = max(3, short * 0.038)
        half = short * 0.016
        coords = {node["id"]: (w * node["at"][0], h * node["at"][1]) for node in self.nodes}
        board = Image.new("RGBA", size)
        draw = ImageDraw.Draw(board)
        border = (m, m, w - m, h - m)
        draw.rounded_rectangle(
            border,
            radius=max(3, round(short * 0.036)),
            fill=(7, 26, 34, 217),
            outline=(131, 202, 198, 106),
            width=max(1, round(short * 0.0037)),
        )
        spacing = max(5, round(short * 0.025))
        dot = max(0.45, short * 0.0013)
        for j, y in enumerate(range(round(m * 1.9), h - round(m * 1.5), spacing)):
            for i, x in enumerate(range(round(m * 1.9), w - round(m * 1.5), spacing)):
                if i % 4 == j % 4 == 0:
                    draw.ellipse(_box(x, y, dot * 1.75), fill=(159, 201, 192, 42))
                else:
                    draw.ellipse(_box(x, y, dot), fill=(128, 191, 187, 22))
        # Subtle disconnected test-pad etching evokes a board without being
        # confused with data routes. Keep pads away from the real ports.
        rng = random.Random(self.seed)
        for _ in range(33):
            x, y = w * rng.uniform(0.1, 0.9), h * rng.uniform(0.1, 0.9)
            if any(math.dist((x, y), pt) < half * 4 for pt in coords.values()):
                continue
            r = short * rng.uniform(0.003, 0.007)
            length = r * rng.uniform(2.7, 5.0)
            sign = -1 if rng.random() < 0.5 else 1
            draw.line((x - sign * length, y + length, x, y, x + sign * length, y), fill=(115, 178, 167, 27))
            draw.ellipse(_box(x + sign * length, y, r), outline=(136, 200, 185, 38))
        bolt = max(2, short * 0.012)
        for x, y in ((2 * m, 2 * m), (w - 2 * m, 2 * m), (2 * m, h - 2 * m), (w - 2 * m, h - 2 * m)):
            draw.ellipse(_box(x, y, bolt), outline=(176, 215, 198, 121), width=max(1, round(short * 0.003)))
            draw.line((x - bolt * 0.5, y, x + bolt * 0.5, y), fill=(176, 215, 198, 91))

        paths = []
        links = {}
        for i, route in enumerate(self.routes):
            via = route["via"]
            points = [coords[via[0]]]
            for head, tail in zip(via, via[1:]):
                key = min(head, tail), max(head, tail)
                if key not in links:
                    links[key] = (_pipe(coords[key[0]], coords[key[1]]), [])
                edge, owners = links[key]
                if i not in owners:
                    owners.append(i)
                step = edge if key[0] == head else edge[::-1]
                points.extend(step[1:])
            paths.append(_Route(tuple(points)))

        route_marks = []
        for edge, _ in links.values():
            for a, b in zip(edge, edge[1:]):
                steps = max(1, math.ceil(math.dist(a, b) / (short * 0.019)))
                route_marks.extend(_mix_point(a, b, j / steps) for j in range(steps + 1))
        labels = Image.new("RGBA", size)
        pens = ImageDraw.Draw(labels)
        occupied = []
        font = _font(self.font_path, max(9, round(short * 0.037)))
        for node in self.nodes:
            x, y = coords[node["id"]]
            label = node["label"]
            # Fit pinned text without changing it. Prefer a low-impact
            # callout above the port; allow alternatives in dense graphs.
            limit = max(24, min(w * 0.37, short * 0.5))
            face = font
            width = pens.textlength(label, font=face)
            if width > limit:
                face = _font(self.font_path, max(7, round(face.size * limit / width)))
                width = pens.textlength(label, font=face)
            box = pens.textbbox((0, 0), label, font=face)
            text_h = box[3] - box[1]
            pad = max(2, short * 0.009)
            proposals = [
                (x + half * 1.7, y - text_h - half * 1.7),
                (x - width - half * 1.7, y - text_h - half * 1.7),
                (x + half * 1.7, y + half * 1.7),
                (x - width - half * 1.7, y + half * 1.7),
                (x - width / 2, y - text_h - half * 2.5),
            ]
            fallback = None
            best = math.inf
            for px, py in proposals:
                px = _clamp(px, m + pad, max(m + pad, w - m - width - pad))
                py = _clamp(py, m + pad, max(m + pad, h - m - text_h - pad))
                area = (px - pad, py - pad, px + pad + width, py + pad + text_h)
                blocked = sum(area[0] < ax < area[2] and area[1] < ay < area[3] for ax, ay in route_marks)
                blocked += 48 * sum(
                    area[0] < other[2] and area[2] > other[0] and area[1] < other[3] and area[3] > other[1]
                    for other in occupied
                )
                if blocked < best:
                    fallback = area, px, py
                    best = blocked
                if blocked == 0:
                    break
            area, px, py = fallback
            occupied.append(area)
            pens.rounded_rectangle(
                area, radius=max(1, pad), fill=(8, 24, 32, 243), outline=(146, 202, 199, 157)
            )
            pens.text((px, py - box[1]), label, font=face, fill=(214, 243, 234, 249))
        gotten = board, labels, coords, links, tuple(paths)
        self._cached = size, gotten
        return gotten

    def draw(self, canvas, palette, gains, packets, bands, style):
        if min(canvas.size) < 8:
            return
        w, h = canvas.size
        # Native drawing up to a practical supersampled working bound; text
        # renders from its pinned face at the same raster as the board.
        quality = min(1.55, 1550 / max(w, h))
        size = max(8, round(quality * w)), max(8, round(quality * h))
        short = min(size)
        board, labels, coords, links, paths = self._geometry(size)
        scene = board.copy()
        wires = Image.new("RGBA", size)
        draw = ImageDraw.Draw(wires)
        bass, mid, treble = bands
        traces, glow = style["traces"], style["glow"]
        base_width = max(1, round(short * 0.0046))
        for edge, owners in links.values():
            route = max(owners, key=lambda i: (gains[i], -i))
            colour = palette[self.routes[route]["lane"] % len(palette)]
            power = _clamp(gains[route])
            draw.line(edge, fill=(1, 13, 21, 230), width=base_width * 4, joint="curve")
            body_tint = _mix((85, 139, 151), colour, 0.3 + power * 0.7)
            draw.line(
                edge,
                fill=_ink(body_tint, (0.28 + power * 0.50) * traces),
                width=base_width * (2 if power > 0.42 else 1),
                joint="curve",
            )
            if power > 0.24:
                draw.line(
                    edge,
                    fill=_ink(_mix(colour, (243, 249, 237), 0.36 + treble * 0.16), (power - 0.20) * traces),
                    width=base_width,
                    joint="curve",
                )
        divisor = glow
        for i, progress, strength, arrived in packets:
            if divisor <= 0 or strength <= 0:
                continue
            colour = palette[self.routes[i]["lane"] % len(palette)]
            shine = _mix(colour, (232, 254, 245), 0.60 + treble * 0.21)
            r = short * (0.0065 + strength * 0.010) * (0.91 + bass * 0.15)
            tail_size = (0.020 + mid * 0.026) * short
            head, tail = paths[i].head_and_tail(progress, tail_size)
            x, y = head
            if arrived is None:
                # Current gate gain is deliberately absent here: a signal
                # already in transit remains bright on a now-muted route.
                draw.line(
                    tail,
                    fill=_ink(colour, divisor * (0.34 + strength * 0.53)),
                    width=max(1, round(r * 0.91)),
                    joint="curve",
                )
                draw.ellipse(_box(x, y, r * 1.45), fill=_ink(colour, divisor * 0.35 * strength))
                draw.ellipse(_box(x, y, r), fill=_ink(colour, divisor * (0.45 + strength * 0.48)))
                draw.ellipse(_box(x - r * 0.18, y - r * 0.11, r * 0.50), fill=_ink(shine, divisor * 0.94))
            else:
                life = max(0, 1 - arrived / 0.65)
                if life == 0:
                    continue
                radius = r * (1.8 + arrived * 3.9)
                draw.ellipse(
                    _box(x, y, radius),
                    outline=_ink(colour, divisor * life**1.55 * strength),
                    width=max(1, round(base_width * (0.8 + strength))),
                )
                draw.ellipse(_box(x, y, radius * 0.26), fill=_ink(shine, divisor * life**1.9 * strength))
        scene.alpha_composite(wires)
        ports = Image.new("RGBA", size)
        draw = ImageDraw.Draw(ports)
        for x, y in coords.values():
            r = max(2, short * 0.017)
            draw.rounded_rectangle(
                _box(x, y, r * 1.35), radius=max(1, r * 0.28), outline=(118, 201, 194, 202), width=base_width
            )
            draw.ellipse(_box(x, y, r * 0.83), outline=(177, 223, 207, 234), width=max(1, base_width // 2))
            for sign in (-1, 1):
                for offset in (-0.62, 0.62):
                    yy = y + offset * r
                    draw.line(
                        (x + sign * r * 1.35, yy, x + sign * r * 1.83, yy),
                        fill=(177, 223, 215, 127),
                        width=base_width,
                    )
        scene.alpha_composite(ports)
        scene.alpha_composite(labels)
        if scene.size != canvas.size:
            scene = scene.resize(canvas.size, Image.Resampling.LANCZOS)
        canvas.alpha_composite(scene)
