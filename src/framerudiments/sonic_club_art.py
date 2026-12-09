"""Bounded transparent tint and tapered lens wipes for Club Lens."""

from functools import lru_cache
import math

from PIL import Image


@lru_cache(maxsize=12)
def _coordinates(width, height):
    import numpy as np

    return (
        np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :],
        np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None],
    )


def _mix(left, right, ratio):
    return tuple(a + (b - a) * ratio for a, b in zip(left, right))


class ClubArt:
    """Draw a local effect overlay from a stage scene and admitted sweeps."""

    def __init__(self, seed, beam_width):
        self.phase = (seed % 4001) * 0.03675
        self.beam_width = min(0.24, max(0.012, beam_width))

    def draw(self, canvas, palette, scene, sweeps, bands):
        if min(canvas.size) < 8:
            return
        import numpy as np

        grade, hue, beam = (scene[key] for key in ("grade", "hue", "beam"))
        if grade <= 0 and (beam <= 0 or not sweeps):
            return
        cw, ch = canvas.size
        shrink = min(1, 256 / max(canvas.size))
        w, h = max(8, round(cw * shrink)), max(8, round(ch * shrink))
        x, y = _coordinates(w, h)
        short = min(cw, ch)

        # Stage tint is modest and only stage-authored. No band or peak is
        # allowed to modulate brightness in this whole-view grade.
        grade_tint = np.array(_mix(palette[0][:3], palette[1][:3], hue), dtype=np.float32)
        softness = np.maximum(0, 1 - ((x * 0.66) ** 2 + (y * 0.73) ** 2))
        wash = min(1, grade) * 0.18 * (0.46 + 0.54 * softness)
        pigment = wash[:, :, None] * grade_tint
        light = np.zeros((h, w), dtype=np.float32)
        added = np.zeros((h, w, 3), dtype=np.float32)
        if beam > 0:
            low, mid, high = bands
            xx, yy = x * (cw / short), y * (ch / short)
            for lane, progress, strength in sweeps:
                if not 0 < progress < 1 or strength <= 0:
                    continue
                sign = -1 if lane % 2 else 1
                heading = (0.31 + 0.13 * math.sin(self.phase + lane * 1.73)) * sign
                u, v = math.cos(heading), math.sin(heading)
                extent = abs(u) * cw / short + abs(v) * ch / short
                drift = 2 * progress - 1
                cross = xx * u + yy * v - sign * drift * (extent + self.beam_width * 0.75)
                along = -xx * v + yy * u
                far = np.clip((along * sign + 1.35) / 2.65, 0, 1)
                room = np.maximum(0, 1 - (along / (1.55 + mid * 0.65)) ** 2)
                width = self.beam_width * (0.64 + 0.76 * far + low * 0.23)
                skew = 0.028 * np.sin(along * 2.3 + self.phase + lane) * (0.2 + 0.8 * far)
                taper = (0.18 + 0.82 * far) * room**1.5
                relative = (cross + skew) / width
                shell = np.exp(-((relative * 1.65) ** 2))
                filament = np.exp(-(((relative + 0.12) * 5) ** 2))
                flare = np.exp(-(((relative - 0.60) * 4.1) ** 2))
                frost = 0.78 + 0.22 * np.sin(along * (18 + high * 31) + self.phase + lane * 2.17) ** 2
                envelope = math.sin(math.pi * progress) ** 2
                signal = (
                    min(1, beam)
                    * strength
                    * envelope
                    * taper
                    * frost
                    * (0.195 * shell + 0.124 * filament + 0.043 * flare * high)
                )
                secondary = (
                    palette[(lane + 2) % len(palette)][:3] if len(palette) > 2 else palette[1 - lane % 2][:3]
                )
                color = np.array(_mix(grade_tint, secondary, 0.60), dtype=np.float32)
                thin_tint = np.array((202, 232, 252), dtype=np.float32)
                sweep_color = color + (thin_tint - color) * filament[:, :, None] * (0.33 + 0.32 * high)
                added += signal[:, :, None] * sweep_color
                light += signal

        # Source-over the atmosphere, keeping a strict cap even on overlapping
        # stripes. Normalize their tint before composing to prevent clipping.
        light_alpha = np.minimum(0.38, light)
        light_rgb = added / np.maximum(1e-6, light[:, :, None])
        alpha = wash * (1 - light_alpha) + light_alpha
        total = pigment * (1 - light_alpha[:, :, None]) + light_rgb * light_alpha[:, :, None]
        rgba = np.empty((h, w, 4), dtype=np.uint8)
        rgba[:, :, :3] = np.round(np.clip(total / np.maximum(1e-6, alpha[:, :, None]), 0, 255))
        rgba[:, :, 3] = np.round(np.minimum(0.49, alpha) * 255)
        overlay = Image.fromarray(rgba).resize(canvas.size, Image.Resampling.BILINEAR)
        canvas.alpha_composite(overlay)
