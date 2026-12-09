"""Non-strobing club light passes with exact beat/peak triggers and protected pixels."""

from bisect import bisect_right
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .io import fields, number, rectangle
from .particle_timing import BeatCells, seconds_for_beat
from .sonic_club_footage import PreparedClubFootage
from .sonic_stage_track import StageTrack

PARAMETERS = dict(grade=(0.28, 0.0, 1.0), hue=(0.0, 0.0, 1.0), beam=(0.70, 0.0, 1.0))
MAX_SWEEPS = 32


class ClubLens:
    def __init__(self, project, config, stages, names, events, seed):
        fields(
            config,
            {
                "footage",
                "protected",
                "protect_mask",
                "feather",
                "trigger",
                "beat_grid",
                "sweep_seconds",
                "beam_width",
                "reactive",
                "peak_lanes",
            },
            "Club Lens",
        )
        self.reactive = config.get("reactive", True)
        if type(self.reactive) is not bool:
            raise ValueError("Club Lens reactive must be a boolean")
        self.trigger = config.get("trigger", "peaks")
        if self.trigger not in ("peaks", "beats", "both"):
            raise ValueError("Club Lens trigger must be peaks, beats or both")
        if "beat_grid" in config and self.trigger == "peaks":
            raise ValueError("Club Lens beat_grid needs beats or both")
        if self.reactive and self.trigger in ("peaks", "both") and not names:
            raise ValueError("Club Lens peak trigger needs configured peak lanes")
        lanes = config.get("peak_lanes", list(names))
        if (
            not isinstance(lanes, list)
            or any(not isinstance(name, str) or name not in names for name in lanes)
            or len(set(lanes)) != len(lanes)
        ):
            raise ValueError("Club Lens peak_lanes must select distinct configured peaks")
        if "peak_lanes" in config and self.trigger == "beats":
            raise ValueError("Club Lens peak_lanes needs peaks or both")
        self.names = tuple(names)
        self.selected = frozenset(names.index(name) for name in lanes)
        self.duration = number(
            config.get("sweep_seconds", 0.62), "Club Lens sweep duration", minimum=0.24, maximum=1.8
        )
        beam_width = number(
            config.get("beam_width", 0.10), "Club Lens beam width", minimum=0.035, maximum=0.22
        )
        self.feather = number(
            config.get("feather", 0.024), "Club Lens protection feather", minimum=0, maximum=0.12
        )
        regions = config.get("protected", [])
        if not isinstance(regions, list) or len(regions) > 16:
            raise ValueError("Club Lens supports up to 16 protected rectangles")
        self.protected = tuple(rectangle(row, "Club Lens protected rectangle", 1, 1) for row in regions)
        ref = None
        self.static_mask = None
        if "protect_mask" in config:
            ref = project.ref(config["protect_mask"])
            if ref["bytes"] > 16 * 1024 * 1024:
                raise ValueError("Club Lens protection mask exceeds 16 MiB")
            with Image.open(ref["path"]) as mask:
                if (
                    mask.format != "PNG"
                    or mask.width * mask.height > 4_194_304
                    or getattr(mask, "n_frames", 1) != 1
                ):
                    raise ValueError("Club Lens protection mask needs a static PNG within 4 Mi pixels")
                self.static_mask = mask.convert("L")
        self._allowed = None
        self.start = project.start_sample / project.sample_rate
        stop = project.end_sample / project.sample_rate
        self.footage = PreparedClubFootage(project, config["footage"]) if "footage" in config else None
        self.stage = StageTrack(project, stages, PARAMETERS)
        scheduled = (
            [(time, lane, strength, "peak") for time, lane, strength in events if lane in self.selected]
            if self.trigger != "beats"
            else []
        )
        if self.trigger != "peaks":
            grid = BeatCells(config.get("beat_grid", {}))
            for beat, accent in grid.grid(project.clock.beat_at(self.start), project.clock.beat_at(stop)):
                seconds = seconds_for_beat(project.clock, beat, self.start, stop)
                scheduled.append(
                    (seconds, len(names) + round((beat - grid.phase) / grid.step) % 4, accent, "beat")
                )
        self.hits = tuple(sorted(scheduled))
        self.times = tuple(r[0] for r in self.hits)
        from .sonic_club_art import ClubArt

        self.art = ClubArt(seed, beam_width)
        self.evidence = dict(
            trigger=self.trigger,
            scheduled=len(self.hits),
            reactive=self.reactive,
            peak_lanes=lanes,
            protected=self.protected,
            protect_mask=ref,
            feather=self.feather,
            stage_track=self.stage.evidence,
            footage=self.footage.evidence if self.footage else None,
            policy="source-timed finite sweeps; no full-frame audio flash; exact protection cores",
            sweep_seconds=self.duration,
            max_visible_sweeps=MAX_SWEEPS,
        )

    def _coverage(self, size):
        if self._allowed is not None and self._allowed.size == size:
            return self._allowed
        width, height = size
        core = Image.new("L", size)
        painter = ImageDraw.Draw(core)
        boxes = [
            (
                math.floor(x0 * width),
                math.floor(y0 * height),
                math.ceil(x1 * width) - 1,
                math.ceil(y1 * height) - 1,
            )
            for x0, y0, x1, y1 in self.protected
        ]
        feather_px = round(min(size) * self.feather)
        # Draw concentric outward rounded steps from dim to bright. This
        # starts fully protected at the authored edge instead of a 50% jump.
        if feather_px and boxes:
            steps = min(64, feather_px)
            for step in range(steps - 1, 0, -1):
                f = step / steps
                radius = round(f * feather_px)
                value = round(255 * (1 - f * f * (3 - 2 * f)))
                for x0, y0, x1, y1 in boxes:
                    painter.rounded_rectangle(
                        (x0 - radius, y0 - radius, x1 + radius, y1 + radius), radius=radius, fill=value
                    )
        for box in boxes:
            painter.rectangle(box, fill=255)
        if self.static_mask is not None:
            expanded = self.static_mask.resize(size, Image.Resampling.BILINEAR)
            white = self.static_mask.point(lambda x: 255 if x == 255 else 0).resize(
                size, Image.Resampling.NEAREST
            )
            if feather_px:
                # Bounded dilation/blur for authored matte contours. The exact
                # original white core is reinserted after the soft fringe.
                ratio = min(1, 512 / max(size))
                smaller = expanded.resize(
                    (max(1, round(width * ratio)), max(1, round(height * ratio))), Image.Resampling.BILINEAR
                )
                radius = max(1, round(feather_px * ratio * 0.65))
                fringe = smaller.filter(ImageFilter.MaxFilter(2 * radius + 1)).filter(
                    ImageFilter.GaussianBlur(max(0.2, feather_px * ratio * 0.37))
                )
                expanded = ImageChops.lighter(expanded, fringe.resize(size, Image.Resampling.BILINEAR))
            core = ImageChops.lighter(core, ImageChops.lighter(expanded, white))
        self._allowed = ImageChops.invert(core)
        return self._allowed

    def draw(self, canvas, ctx, bands, palette):
        now = ctx.source_seconds
        stage = self.stage.at(now)
        footage_index = self.footage.draw(canvas, max(0.0, now - self.start)) if self.footage else None
        first = bisect_right(self.times, now - self.duration)
        last = bisect_right(self.times, now + 1e-9)
        current = self.hits[max(first, last - MAX_SWEEPS) : last] if self.reactive else ()
        sweeps = tuple(
            (index, max(0, (now - when) / self.duration), strength) for when, index, strength, _ in current
        )
        overlay = Image.new("RGBA", canvas.size)
        self.art.draw(overlay, palette, stage["state"], sweeps, bands if self.reactive else (0.0, 0.0, 0.0))
        if self.protected or self.static_mask is not None:
            overlay.putalpha(ImageChops.multiply(overlay.getchannel("A"), self._coverage(canvas.size)))
        canvas.alpha_composite(overlay)
        return dict(
            stage=stage,
            protected=self.protected,
            footage_frame=footage_index,
            active_sweeps=[
                dict(
                    source_seconds=when,
                    trigger=kind,
                    progress=progress,
                    strength=strength,
                    lane=self.names[index] if kind == "peak" else "Beat",
                )
                for (when, index, strength, kind), (_, progress, _) in zip(current, sweeps)
            ],
            trigger=self.trigger,
            reactive=self.reactive,
            omitted_sweeps=max(0, last - first - MAX_SWEEPS) if self.reactive else 0,
        )
