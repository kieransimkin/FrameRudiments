"""Stateless source-beat meteor flight with path-matched fading after-images."""
from __future__ import annotations

from hashlib import sha256
import math

from PIL import Image

from .effects import alpha_scaled
from .io import fields, integer, number, rectangle
from .transforms import place_rgba
from .sprite_animation import SpriteSheet


def _pair(value, label, *, minimum=-4, maximum=4):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} needs two coordinates")
    return tuple(number(v, label, minimum=minimum, maximum=maximum) for v in value)


class ShootingStarLayer:
    """A supplied right-facing sprite follows one seeded line per source cycle.

    Origins use viewport fractions; both travel components use viewport width,
    matching a CSS vw trajectory. Sampling has no simulation/history owner.
    """

    def __init__(self, project, cfg, context=None):
        fields(cfg, {"id", "type", "asset", "width", "bounds", "crop_alpha", "anchor",
                     "opacity", "seed", "cycle_beats", "origin_beat", "origin",
                     "origin_jitter", "travel", "head_start", "head_end", "echoes",
                     "echo_opacity", "echo_fade", "echo_power", "start_seconds",
                     "end_seconds", "cue_labels", "sprite_animation"}, "shooting-star")
        if cfg.get("type") != "shooting-star":
            raise ValueError("Expected shooting-star layer")
        self.id, self.cfg, self.project = cfg["id"], cfg, project
        self.motion = None  # Native source-beat trajectory; no DanceRudiments recording.
        self.bounds = rectangle(cfg.get("bounds", [0, 0, project.width, project.height]),
                                "shooting-star bounds", project.width, project.height)
        self.seed = integer(cfg.get("seed", 0), "shooting-star seed")
        self.cycle = number(cfg.get("cycle_beats", 8), "cycle_beats", minimum=.01, maximum=4096)
        self.origin_beat = number(cfg.get("origin_beat", 0), "origin_beat")
        self.origin = _pair(cfg.get("origin", [.5, -.15]), "origin")
        self.jitter = _pair(cfg.get("origin_jitter", [.4, .45]), "origin_jitter", minimum=0)
        self.travel = _pair(cfg.get("travel", [-.48, .32]), "travel")
        if math.hypot(*self.travel) == 0:
            raise ValueError("shooting-star travel must move")
        self.head_start = number(cfg.get("head_start", .08), "head_start", minimum=0, maximum=1)
        self.head_end = number(cfg.get("head_end", .42), "head_end", minimum=0, maximum=1)
        if self.head_end <= self.head_start:
            raise ValueError("head_end must follow head_start")
        self.echoes = integer(cfg.get("echoes", 8), "echoes", maximum=32)
        self.echo_opacity = number(cfg.get("echo_opacity", .18), "echo_opacity", minimum=0, maximum=1)
        self.echo_fade = number(cfg.get("echo_fade", .5), "echo_fade", minimum=.001, maximum=2)
        self.echo_power = number(cfg.get("echo_power", 1.6), "echo_power", minimum=.01, maximum=16)
        self.opacity = number(cfg.get("opacity", 1), "opacity", minimum=0, maximum=1)
        self.start = number(cfg.get("start_seconds", 0), "start_seconds", minimum=0)
        self.end = number(cfg["end_seconds"], "end_seconds", minimum=self.start) if "end_seconds" in cfg else math.inf
        self.asset = project.ref(cfg["asset"])
        self.sheet = None
        with Image.open(self.asset["path"]) as source:
            if "sprite_animation" in cfg:
                if cfg.get("crop_alpha"):
                    raise ValueError("Use shared cell registration instead of crop_alpha with sprite_animation")
                self.sheet = SpriteSheet(source, cfg["sprite_animation"])
                sprite = self.sheet.cell(0)
            else:
                sprite = source.convert("RGBA")
        if cfg.get("crop_alpha", False):
            box = sprite.getchannel("A").getbbox()
            if box is None:
                raise ValueError("Empty shooting-star sprite")
            sprite = sprite.crop(box)
        width = number(cfg["width"], "shooting-star width", minimum=1, maximum=8192)
        height = sprite.height * width / sprite.width
        # Bound the rotated allocation too (a long diagonal can be much larger).
        angle = -math.degrees(math.atan2(self.travel[1], self.travel[0]))
        radians = math.radians(-angle)
        c, s = math.cos(radians), math.sin(radians)
        rw = math.ceil(abs(width*c) + abs(height*s)) + 2
        rh = math.ceil(abs(width*s) + abs(height*c)) + 2
        if rw * rh > 16_777_216:
            raise ValueError("shooting-star rotated raster exceeds pixel budget")
        anchor = _pair(cfg.get("anchor", [.5, .5]), "anchor", minimum=0, maximum=1)
        self.sprite = sprite
        self.scale, self.rotation = width/sprite.width, angle
        self.anchor = (anchor[0]*sprite.width, anchor[1]*sprite.height)
        self.frame_report = None

    def _random(self, cycle, axis):
        key = f"{self.seed}:{cycle}:{axis}".encode("ascii")
        return int.from_bytes(sha256(key).digest()[:8], "big") / 2**64

    def position(self, cycle, progress):
        """The identical path function serves the head and every after-image."""
        w, h = self.project.width, self.project.height
        return ((self.origin[0]+self.jitter[0]*self._random(cycle, 0))*w + self.travel[0]*w*progress,
                (self.origin[1]+self.jitter[1]*self._random(cycle, 1))*h + self.travel[1]*w*progress)

    def events(self, ctx):
        if not self.start <= ctx.source_seconds < self.end:
            return []
        if "cue_labels" in self.cfg and (not ctx.cue or ctx.cue["text"] not in self.cfg["cue_labels"]):
            return []
        beat = getattr(ctx, "source_beat", None)
        if beat is None:
            beat = self.project.clock.beat_at(ctx.source_seconds)
        phase = (beat-self.origin_beat)/self.cycle
        cycle = math.floor(phase)
        rows = []
        # Older echoes can outlive a cycle; work remains bounded by echo_fade.
        for owner in range(cycle-math.ceil(self.echo_fade), cycle+1):
            p = phase-owner
            for index in range(self.echoes):
                sample = (index+1)/(self.echoes+1)
                passed = self.head_start+sample*(self.head_end-self.head_start)
                age = p-passed
                if 0 <= age < self.echo_fade:
                    opacity = self.opacity*self.echo_opacity*(1-age/self.echo_fade)**self.echo_power
                    rows.append(dict(kind="echo", cycle=owner, sample=sample, age=age,
                                     position=self.position(owner, sample), opacity=opacity))
        p = phase-cycle
        if self.head_start <= p < self.head_end:
            progress = (p-self.head_start)/(self.head_end-self.head_start)
            rows.append(dict(kind="head", cycle=cycle, sample=progress, age=0,
                             position=self.position(cycle, progress),
                             opacity=self.opacity*math.sin(math.pi*progress)))
        return rows

    def draw(self, image, ctx):
        events = self.events(ctx)
        union = None
        loop = self.sheet.loop if self.sheet else None
        beat = loop.beat(ctx, self.project.clock) if loop else None
        for row in events:
            if row["opacity"] <= 0:
                continue
            sprite = self.sprite
            if loop:
                # Echoes retain the cell shown when the moving head passed.
                slot = round(row["sample"]*(self.echoes+1)) if row["kind"] == "echo" else 0
                cell = loop.index(beat-row["age"]*self.cycle, slot=slot, seed=self.seed)
                sprite = self.sheet.cell(cell)
                row["animation_cell"] = cell
            actual = place_rgba(image, alpha_scaled(sprite, row['opacity']), row['position'],
                                scale=self.scale, rotation=self.rotation, anchor=self.anchor, clip=self.bounds)
            if actual is None:
                continue
            union = actual if union is None else (min(union[0], actual[0]), min(union[1], actual[1]),
                                                 max(union[2], actual[2]), max(union[3], actual[3]))
        self.frame_report = dict(type="shooting-star", clock="source_beat", seed=self.seed,
                                 events=events, bounds=union, sprite_size=self.sprite.size,
                                 history="stateless; seek/chunk/repeat deterministic", transform_sampling='subpixel')
        return union

    def close(self):
        if self.sheet:
            self.sheet.close()
        else:
            self.sprite.close()

    @property
    def evidence(self):
        return dict(type="shooting-star", asset=self.asset, seed=self.seed,
                    sprite_animation=self.cfg.get("sprite_animation"),
                    cycle_beats=self.cycle, origin_beat=self.origin_beat,
                    origin=self.origin, origin_jitter=self.jitter, travel=self.travel,
                    head_start=self.head_start, head_end=self.head_end, echoes=self.echoes,
                    echo_opacity=self.echo_opacity, echo_fade=self.echo_fade,
                    echo_power=self.echo_power, opacity=self.opacity, bounds=self.bounds,
                    sprite_size=self.sprite.size, anchor=self.anchor,
                    clock="source_beat", sampling="stateless seeded per source cycle",
                    transform_sampling='subpixel', scale=self.scale, rotation=self.rotation)
