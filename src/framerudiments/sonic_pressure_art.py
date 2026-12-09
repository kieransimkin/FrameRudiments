"""A fixed emblem illuminated by source-timed, silhouette-following pressure."""

from functools import cached_property
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _pixel_ink(tint, amount):
    return (*tint[:3], round(tint[3] * min(1, max(0, amount))))


class PressureArt:
    """Local transparent layers; no simulation or mutable playback state."""

    def __init__(self, asset, scale, position, seed):
        self.asset = asset.convert("RGBA")
        self.scale = scale
        self.position = tuple(position)
        self.seed = seed
        self._cached = None

    @cached_property
    def _stars(self):
        rng = random.Random(self.seed)
        return tuple(
            (
                rng.uniform(0, math.tau),
                rng.random() ** 0.57,
                rng.uniform(0.29, 1),
                rng.uniform(0, math.tau),
                rng.uniform(0.8, 2.4),
                rng.randrange(3),
            )
            for _ in range(76)
        )

    def _layout(self, size):
        import numpy as np

        if self._cached is not None and self._cached[0] == size:
            return self._cached[1]
        w, h = size
        shortest = min(size)
        aw, ah = self.asset.size
        cx, cy = self.position[0] * w, self.position[1] * h
        longest = max(1, round(shortest * self.scale))
        dw, dh = max(1, round(aw * longest / max(aw, ah))), max(1, round(ah * longest / max(aw, ah)))
        ox, oy = round(cx - dw / 2), round(cy - dh / 2)
        emblem = self.asset.resize((dw, dh), Image.Resampling.LANCZOS)

        # Render the mask once at a bounded resolution with a generous halo
        # gutter. The actual emblem remains a separate full viewport raster.
        margin = max(4, round(min(shortest * 0.24, longest * 0.56)))
        width, height = dw + 2 * margin, dh + 2 * margin
        fit = min(1, 304 / max(width, height))
        tw, th = max(1, round(width * fit)), max(1, round(height * fit))
        shape = Image.new("L", (width, height))
        shape.paste(emblem.getchannel("A"), (margin, margin))
        shape = shape.resize((tw, th), Image.Resampling.LANCZOS)
        mask = np.asarray(shape, dtype=np.float32) / 255
        binary = shape.point(lambda n: 255 if n >= 26 else 0)
        step_px = max(1, round(margin * fit / 28.0))
        step = step_px / max(1, margin * fit)
        dist = np.full((th, tw), 1.6, dtype=np.float32)
        occupied = np.asarray(binary) != 0
        dist[occupied] = 0
        expanded = binary
        # A bounded dilation ladder yields approximate signed outward distance.
        # The halo follows holes/edges in the actual asset, not a generic ring.
        for i in range(1, min(35, math.ceil(1.02 / step)) + 1):
            expanded = expanded.filter(ImageFilter.MaxFilter(2 * step_px + 1))
            region = np.asarray(expanded) != 0
            dist[region & ~occupied] = i * step
            occupied |= region
        inside = np.asarray(shape.filter(ImageFilter.MinFilter(2 * step_px + 1)), dtype=np.float32) / 255
        edge = np.maximum(0, mask - inside)
        uu, vv = np.meshgrid(
            np.linspace(-1, 1, tw, dtype=np.float32), np.linspace(-1, 1, th, dtype=np.float32)
        )
        theta = np.arctan2(vv, uu)
        layout = (emblem, ox, oy, margin, width, height, mask, dist, edge, theta)
        self._cached = size, layout
        return layout

    def _draw_stars(self, canvas, now, palette, high, beat, waves, scene, layout):
        w, h = canvas.size
        emblem, ox, oy, _, _, _, _, _, _, _ = layout
        ex, ey = emblem.size
        cx, cy = ox + ex / 2, oy + ey / 2
        short = min(w, h)
        clip = short * 0.035
        peak = max((strength * math.exp(-6 * age) for age, strength in waves if 0 <= age), default=0)
        extent = short * min(0.22, 0.055 + 0.070 * scene["spread"])
        field = min(1, 0.61 * scene["field"])
        if field <= 0:
            return
        glow = Image.new("RGBA", canvas.size)
        redrawn = ImageDraw.Draw(glow)
        for theta, offset, strength, phase, speed, tint in self._stars:
            # Sparse halo, seeded with fixed angles and no random state per frame.
            q = extent * offset * (0.92 + 0.12 * peak)
            x = cx + math.cos(theta) * (ex * 0.50 + q)
            y = cy + math.sin(theta) * (ey * 0.50 + q)
            if not (clip <= x < w - clip and clip <= y < h - clip):
                continue
            twinkle = 0.55 + 0.45 * math.sin(phase + now * speed) ** 2
            opacity = field * strength * twinkle * (0.32 + 0.32 * high + 0.18 * peak + 0.18 * beat)
            r = max(0.7, short * (0.0012 + strength * 0.0017 * (1 + high * 1.6)))
            colour = palette[tint % len(palette)]
            redrawn.ellipse((x - r, y - r, x + r, y + r), fill=_pixel_ink(colour, opacity * 0.83))
            if strength * twinkle * (0.40 + high * 0.6) > 0.67:
                span = r * 2.9
                redrawn.line((x - span, y, x + span, y), fill=_pixel_ink(colour, opacity))
                redrawn.line((x, y - span, x, y + span), fill=_pixel_ink(colour, opacity * 0.63))

        canvas.alpha_composite(glow)

    def draw(self, canvas, now, palette, bands, beat, waves, scene):
        if min(canvas.size) < 8:
            return
        import numpy as np

        layout = self._layout(canvas.size)
        low, mid, high = bands
        self._draw_stars(canvas, now, palette, high, beat, waves, scene, layout)
        emblem, ox, oy, margin, width, height, mask, dist, edge, theta = layout
        # Light is not a full-frame exposure change. All low/beat/rim response
        # is confined to a narrow cuff just outside the unchanged artwork.
        brim = np.exp(-dist / (0.045 + 0.085 * low)) * (1 - mask)
        shimmer = (0.52 + 0.48 * np.sin(theta * 3.0 + now * (0.75 + 0.67 * mid))) ** 2
        cuff = brim * scene["rim"] * (0.25 + 0.54 * low + 0.08 * beat) * (0.78 + 0.22 * shimmer)
        ripples = np.zeros_like(mask)
        for age, strength in waves:
            if not 0 <= age < 0.88 or strength <= 0:
                continue
            velocity = 0.41 + 0.56 * min(1.25, scene["spread"])
            radius = 0.032 + age * velocity
            bend = 0.019 * np.sin(theta * 5 + age * 9) + 0.009 * np.cos(theta * 11 - age * 6)
            delta = dist - radius - bend
            width_here = 0.043 + 0.015 * low + 0.019 * age
            wave = np.exp(-((delta / width_here) ** 2))
            echo = 0.43 * np.exp(-(((delta + 0.091) / (width_here * 0.71)) ** 2))
            gain = strength * (1 - age / 0.88) ** 1.25 * math.exp(-2.8 * age)
            ripples += (wave + echo) * gain
        ripples *= (1 - mask) * min(1.4, 0.83 * scene["pressure"])
        # A moving specular rake stays inside the admitted silhouette coverage.
        sparkle = (0.5 + 0.5 * np.cos(theta * 9.0 - now * (3.0 + high) + self.seed * 0.074)) ** 14
        glints = edge * scene["rim"] * (low * 0.23 + high * (0.16 + 0.58 * sparkle))
        colour = np.array(palette[0][:3], dtype=np.float32)
        accent = np.array(palette[min(2, len(palette) - 1)][:3], dtype=np.float32)
        rgb = np.clip(colour + cuff[:, :, None] * 53 + ripples[:, :, None] * (accent * 0.50 + 24), 0, 255)
        opacity = np.clip((cuff + ripples) * palette[0][3], 0, 210)
        pixels = np.dstack((rgb, opacity)).astype(np.uint8)
        halo = Image.fromarray(pixels).resize((width, height), Image.Resampling.BILINEAR)
        canvas.alpha_composite(halo, (ox - margin, oy - margin))
        canvas.alpha_composite(emblem, (ox, oy))
        polish = Image.new("RGBA", (mask.shape[1], mask.shape[0]), (*palette[0][:3], 0))
        polish.putalpha(Image.fromarray(np.clip(glints * palette[0][3], 0, 187).astype(np.uint8)))
        polish = polish.resize((width, height), Image.Resampling.BILINEAR)
        polish = polish.crop((margin, margin, margin + emblem.width, margin + emblem.height))
        # Resampling the small material map cannot add pixels outside the asset.
        polish.putalpha(ImageChops.multiply(polish.getchannel("A"), emblem.getchannel("A")))
        canvas.alpha_composite(polish, (ox, oy))
