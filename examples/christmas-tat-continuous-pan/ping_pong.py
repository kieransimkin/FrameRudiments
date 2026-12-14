"""Build a smooth there-and-back camera from six authored landmarks."""

from math import isfinite, log
from numbers import Real

import numpy as np

from framerudiments.raster_pan_atlas import Rect, viewport

from render_smooth import travel_fraction


class PingPongFlight:
    """Retiming is by apparent screen speed, not output frame count."""

    def __init__(self, config):
        fps, width = config["fps"], config["width"]
        if type(fps) is not int or fps < 1 or type(width) is not int or width < 2 or width % 2:
            raise ValueError("Use a positive integer FPS and a positive, even output width.")
        keys = config["keyframes"]
        if len(keys) != 6:
            raise ValueError(
                "Supply full-cover, intro-start, intro-end, pan-start, midpoint and arrival keys."
            )

        def frame(t):
            if not isinstance(t, Real) or not isfinite(t) or t < 0 or abs(t * fps - round(t * fps)) > 1e-7:
                raise ValueError("Keyframe and final hold times must land on output frames.")
            return round(t * fps)

        marks = [frame(k["at"]) for k in keys]
        if marks[0] != 0 or marks != sorted(set(marks)) or (marks[3] + marks[5]) != 2 * marks[4]:
            raise ValueError("Use increasing times from zero with the pan midpoint halfway through the leg.")
        points = np.array([k["center"] for k in keys], dtype=float)
        zooms = [float(k["zoom"]) for k in keys]
        if (
            points.shape != (6, 2)
            or not np.isfinite(points).all()
            or zooms[:4] != [1, 1, 32, 32]
            or zooms[5] != 32
            or not 1 <= zooms[4] < 32
            or not np.array_equal(points[:2], [[0.5, 0.5], [0.5, 0.5]])
            or not np.array_equal(points[2], points[3])
            or np.array_equal(points[3], points[5])
        ):
            raise ValueError(
                "This example needs a full cover, two different 32× targets and a shallower midpoint."
            )
        repeat = config["ping_pong"]
        legs = repeat["legs"]
        if type(legs) is not int or legs < 2:
            raise ValueError("Use at least two pan legs for a return trip.")
        hold = frame(repeat.get("final_hold", 0))
        self.fps = fps
        self.start, self.middle, self.end = (marks[i] / fps for i in (3, 4, 5))
        self.intro_start, self.intro_end = (marks[i] / fps for i in (1, 2))
        self.forward_last_frame = marks[-1]
        self.first, self.mid, self.last = points[[3, 4, 5]]
        self.control = 2 * self.mid - 0.5 * (self.first + self.last)
        self.log_ratio = log(32.0 / zooms[4])
        self.mid_zoom = zooms[4]
        self.legs = legs
        self.leg_frames = marks[5] - marks[3]
        self.last_frame = marks[3] + self.leg_frames * legs + hold
        self.sharp_frames = {0, marks[2], *(marks[3] + self.leg_frames * n for n in range(legs + 1))}
        self.left_anchor, self.right_anchor = [(p - 0.5 / 32) / (1 - 1 / 32) for p in (self.first, self.last)]
        self.samples = np.linspace(0.0, 1.0, 16385)
        s = self.samples
        v = s * s * (3 - 2 * s)
        derivative = 2 * (
            (1 - v[:, None]) * (self.control - self.first) + v[:, None] * (self.last - self.control)
        )
        center_rate = np.linalg.norm(derivative, axis=1) * 6 * s * (1 - s)
        zooms = 32 * np.exp(-self.log_ratio * np.sin(np.pi * s) ** 2)
        log_rate = self.log_ratio * np.pi * np.sin(2 * np.pi * s)
        speed = np.hypot(zooms * center_rate, 0.32 * log_rate)
        distance = np.r_[0.0, np.cumsum(speed[1:] + speed[:-1])]
        self.distance = distance / distance[-1]
        # A smooth monotone warp maps the authored half-time to the true
        # midpoint distance, with no speed discontinuity on asymmetric paths.
        half = self.distance[len(distance) // 2]
        self.time_bias = (1 - half) / half
        centers = self._centre(v[:, None])
        edge = 0.5 / zooms[:, None]
        if (centers - edge).min() < -1e-10 or (centers + edge).max() > 1 + 1e-10:
            raise ValueError("The swept camera view must stay inside the cover at every zoom.")
        if not all(Rect(0, 0, 1, 1).contains(viewport(p, 32)) for p in (self.first, self.last)):
            raise ValueError("Both deep targets must fit in the cover.")

    def _centre(self, v):
        # Linear for the reference midpoint, quadratic for an offset midpoint.
        return (1 - v) ** 2 * self.first + 2 * (1 - v) * v * self.control + v**2 * self.last

    def at(self, t):
        if t < self.start:
            q = np.clip((t - self.intro_start) / (self.intro_end - self.intro_start), 0, 1)
            lead, tail = 16 / 260, 24 / 260
            if q < lead:
                u = q / lead
                progress = lead * (u**3 - 0.5 * u**4)
            elif q > 1 - tail:
                u = (1 - q) / tail
                progress = 1 - (lead + tail) / 2 - tail * (u**3 - 0.5 * u**4)
            else:
                progress = q - lead / 2
            z = 32 ** (progress / (1 - (lead + tail) / 2))
            p = self.left_anchor + (0.5 - self.left_anchor) / z
            return p, z, t
        elapsed = np.clip((t - self.start) * self.fps / self.leg_frames, 0, self.legs)
        # Snap the exact marked poses, including a final hold at the last target.
        half_leg = round(2 * elapsed)
        if abs(2 * elapsed - half_leg) < 1e-10:
            if half_leg % 2:
                return self.mid, self.mid_zoom, t
            return (self.last if half_leg % 4 else self.first), 32.0, t
        leg = int(elapsed)
        q = elapsed - leg
        if leg % 2:
            q = 1 - q
        travel = travel_fraction(q)
        distance = travel / (self.time_bias + (1 - self.time_bias) * travel)
        s = float(np.interp(distance, self.distance, self.samples))
        v = s * s * (3 - 2 * s)
        z = 32 * np.exp(-self.log_ratio * np.sin(np.pi * s) ** 2)
        return self._centre(v), float(z), t

    def project(self, config):
        return {
            **config,
            "frame_count": self.last_frame + 1,
            "left_anchor": self.left_anchor.tolist(),
            "right_anchor": self.right_anchor.tolist(),
        }
