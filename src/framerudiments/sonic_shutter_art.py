"""A central perspective stack with cold-seek shutter travel."""

import math
import random

from PIL import Image, ImageDraw


def _clamp(value, lo=0, hi=1):
    return max(lo, min(hi, value))


def _smooth(value):
    value = _clamp(value)
    return value * value * (3 - 2 * value)


def _mix(a, b, weight):
    return tuple(left + (right - left) * weight for left, right in zip(a, b))


def _colour(colour, alpha):
    return (*tuple(round(_clamp(c, 0, 255)) for c in colour[:3]), round(_clamp(alpha) * 255))


class ShutterArt:
    """Draw only from explicitly supplied controls; a held state stays held."""

    def __init__(self, sides, layers, position, seed):
        self.sides = sides
        self.layers = layers
        self.position = tuple(position)
        generator = random.Random(seed)
        self.skew_phase = generator.uniform(0, math.tau)
        self.face_bias = tuple(generator.uniform(0.77, 1.0) for _ in range(sides))

    def _face_points(
        self, cx, cy, radius, inner_radius, rotation, vane_skew, proportion, perspective, angle_twist
    ):
        outer, rim = [], []
        for i in range(self.sides):
            theta = math.tau * i / self.sides + rotation
            shoulder = theta + vane_skew
            # Oblique projection shifts the far half slightly, so the frames
            # look like offset plates rather than nested outline polygons.
            shear = 1 - 0.082 * math.sin(theta + angle_twist) * perspective
            outer.append(
                (
                    cx + math.cos(theta) * radius * shear + radius * 0.068 * math.sin(theta),
                    cy + math.sin(theta) * radius * proportion * shear,
                )
            )
            rim.append(
                (
                    cx + math.cos(shoulder) * inner_radius * shear + radius * 0.032 * math.sin(shoulder),
                    cy + math.sin(shoulder) * inner_radius * proportion * shear,
                )
            )
        return outer, rim

    def _plate(self, artwork, size, index, depth, fade, palette, aperture, torsion, shimmer, haze):
        w, h = size
        short = min(size)
        cx, cy = self.position[0] * w, self.position[1] * h
        perspective = (1 - depth) ** 1.48
        radius = short * (0.023 + 0.73 * perspective)
        # The center of each plate tends to the same focal point as it recedes.
        curve = self.skew_phase + depth * 4.25
        cx += short * perspective * (0.042 * math.sin(curve) + 0.026 * torsion)
        cy += short * perspective * (0.043 * math.cos(curve) + 0.009 * torsion)
        torsion_angle = torsion * (0.15 + depth * 0.96)
        rotation = -math.pi / 2 + self.skew_phase * 0.105 + torsion_angle + depth * 0.63
        if self.sides % 2 == 0:
            rotation -= math.pi / self.sides
        blade = 0.16 * (1 - aperture) + 0.040 * depth
        inner_radius = radius * (0.38 + 0.47 * aperture)
        outer, rim = self._face_points(
            cx, cy, radius, inner_radius, rotation, blade, 0.82 + depth * 0.105, perspective, curve
        )
        # Composite only a bounded tile for each plate. Far planes occupy a
        # small fraction of the frame and never need a full-size temp layer.
        pad = max(3, math.ceil(radius * 0.09 + short * 0.007))
        x0 = max(0, math.floor(min(x for x, _ in outer) - pad))
        y0 = max(0, math.floor(min(y for _, y in outer) - pad))
        x1 = min(w, math.ceil(max(x for x, _ in outer) + pad))
        y1 = min(h, math.ceil(max(y for _, y in outer) + pad))
        if x0 >= x1 or y0 >= y1:
            return
        tile = Image.new("RGBA", (x1 - x0, y1 - y0))
        draw = ImageDraw.Draw(tile)
        outer = [(x - x0, y - y0) for x, y in outer]
        rim = [(x - x0, y - y0) for x, y in rim]
        cx, cy = cx - x0, cy - y0
        cyan = palette[0]
        violet = palette[min(2, len(palette) - 1)]
        reflective = palette[min(1, len(palette) - 1)]
        accent = _mix(cyan, violet, 0.28 + 0.60 * depth)
        depth_light = (0.43 + 0.57 * (1 - depth) ** 0.55) * fade
        near_shadow = _mix((8, 17, 29), accent, 0.105 + haze * depth * 0.23)
        fill_tone = _mix((9, 18, 28), accent, 0.13 + haze * depth * 0.25)
        ink = (0.76 - 0.28 * depth) * fade
        lip = radius * (0.072 - 0.039 * depth)
        thickness_shift = (lip * 0.26, lip * 0.81)
        back = [(x + thickness_shift[0], y + thickness_shift[1]) for x, y in rim]

        # Separate rear thickness from the blade face. The inner wall is only
        # visible on the lit side of the oblique plane.
        for j in range(self.sides):
            k = (j + 1) % self.sides
            if (rim[j][0] + rim[k][0]) * 0.038 - (rim[j][1] + rim[k][1]) * 0.18 < cx * 0.076 - cy * 0.36:
                wall = _mix(near_shadow, accent, 0.17 + 0.21 * shimmer)
                draw.polygon((rim[j], rim[k], back[k], back[j]), fill=_colour(wall, ink * 0.80))
        for j in range(self.sides):
            k = (j + 1) % self.sides
            # Four negative blade corners trim the slab outline, and a dark
            # diagonal lamina establishes a shutter seam on each facet.
            a, b = outer[j], outer[k]
            c, d = rim[k], rim[j]
            o0, o1 = _mix(a, b, 0.038), _mix(a, b, 0.991)
            i0, i1 = _mix(d, c, 0.019), _mix(d, c, 0.981)
            back_edge = _mix(o1, i1, 0.57)
            facing = (0.55 + 0.45 * math.cos(rotation + math.tau * (j + 0.5) / self.sides + 0.35)) ** 1.16
            facing *= self.face_bias[j]
            panel_tint = _mix(fill_tone, accent, (0.14 + haze * 0.09) * facing)
            draw.polygon((o0, o1, i1, i0), fill=_colour(panel_tint, ink))
            draw.polygon((o0, back_edge, i1, i0), fill=_colour(near_shadow, ink * 0.94))
            ghost = _mix(accent, reflective, 0.27 + 0.26 * facing)
            top_line = _mix(o0, i0, 0.13), _mix(o1, i1, 0.13)
            outer_width = max(1, round(short * (0.0016 + 0.0032 * perspective)))
            draw.line(top_line, fill=_colour(ghost, depth_light * (0.27 + 0.42 * facing)), width=outer_width)
            edge_ink = depth_light * (0.34 + 0.25 * facing + 0.29 * shimmer * facing)
            edge_width = max(1, round(short * (0.0018 + 0.0035 * perspective)))
            draw.line((i0, i1), fill=_colour(accent, edge_ink), width=edge_width)

            # Inlaid stepped ribs distinguish these plates from a line tunnel.
            # Alternate the detailing by stable absolute plate identity.
            if radius > 10 and (j + index) % 3 != 0:
                interior_a, interior_b = _mix(o0, i0, 0.32), _mix(o1, i1, 0.32)
                draw.line(
                    (_mix(interior_a, interior_b, 0.56), _mix(interior_a, interior_b, 0.89)),
                    fill=_colour(ghost, depth_light * (0.13 + 0.20 * shimmer)),
                    width=max(1, outer_width // 2),
                )
                p, q = _mix(o0, o1, 0.10), _mix(i0, i1, 0.10)
                draw.line((_mix(p, q, 0.30), _mix(p, q, 0.78)), fill=_colour(accent, depth_light * 0.27))
            if facing > 0.58 and shimmer > 0.04:
                star_tint = _mix(accent, (231, 248, 255), 0.51)
                draw.line(
                    (_mix(i0, i1, 0.21), _mix(i0, i1, 0.25 + 0.41 * facing)),
                    fill=_colour(star_tint, depth_light * facing * shimmer * 0.74),
                    width=max(1, edge_width // 2),
                )

        artwork.alpha_composite(tile, (x0, y0))

    def draw(self, canvas, palette, travel, aperture, torsion, shimmer, haze):
        if min(canvas.size) < 8:
            return
        w, h = canvas.size
        # Stable, bounded antialiasing in both orientations.
        multiplier = min(2.0, 1760 / max(canvas.size))
        size = max(8, round(w * multiplier)), max(8, round(h * multiplier))
        artwork = Image.new("RGBA", size)
        count = self.layers + 1.0
        nearest = math.ceil(travel)
        furthest = math.floor(travel + count)
        if shimmer > 0 or haze > 0:
            sw, sh = size
            x, y = sw * self.position[0], sh * self.position[1]
            radius = min(size) * (0.012 + haze * 0.027)
            draw = ImageDraw.Draw(artwork)
            for f in (1.0, 0.74, 0.48):
                r = radius * f
                draw.ellipse(
                    (x - r, y - r, x + r, y + r),
                    fill=_colour(palette[min(2, len(palette) - 1)], (0.16 * haze + 0.10 * shimmer) * (2 - f)),
                )
        for index in range(furthest, nearest - 1, -1):
            depth = (index - travel) / count
            # The entering far plate and departing near plate are invisible
            # at their respective wrap boundaries; identities never teleport.
            fade = _smooth(depth * count / 1.20) * _smooth((1 - depth) * count / 1.18)
            if fade <= 1e-5:
                continue
            self._plate(artwork, size, index, depth, fade, palette, aperture, torsion, shimmer, haze)
        if artwork.size != canvas.size:
            artwork = artwork.resize(canvas.size, Image.Resampling.LANCZOS)
        canvas.alpha_composite(artwork)
