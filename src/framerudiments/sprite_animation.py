"""Shared asset-grid and beat sampling for native sprite rendering."""
from collections import OrderedDict
from hashlib import blake2s
import math
import re

from .io import fields, integer, number


class BeatSpriteLoop:
    """A stateless row-major cell sequence with stable, authored instance offsets."""

    FIELDS = {"cycle_beats", "clock", "phase_beats", "frame_offset", "offset_step",
              "offset_jitter", "offsets", "frames"}

    def __init__(self, config, cell_count):
        fields(config, self.FIELDS, "sprite animation")
        self.cycle = number(config.get("cycle_beats", 1), "sprite cycle_beats", minimum=1/1024, maximum=4096)
        self.clock = config.get("clock", "continuous")
        if self.clock not in ("continuous", "source"):
            raise ValueError("Sprite animation clock must be continuous or source")
        self.phase = number(config.get("phase_beats", 0), "sprite phase_beats", minimum=-1e6, maximum=1e6)
        self.offset = self._offset(config.get("frame_offset", 0))
        self.step = self._offset(config.get("offset_step", 0))
        self.jitter = integer(config.get("offset_jitter", 0), "sprite offset_jitter", maximum=65536)
        offsets = config.get("offsets", {})
        if (not isinstance(offsets, dict) or len(offsets) > 8192 or any(
                not isinstance(key, str) or not re.fullmatch(r"(0|[1-9][0-9]{0,9})(:(0|[1-9][0-9]{0,9}))?", key)
                for key in offsets)):
            raise ValueError("Sprite offsets must map decimal slot or birth:slot keys to frame offsets")
        self.offsets = {key: self._offset(value) for key, value in offsets.items()}
        frames = config.get("frames")
        if "frames" not in config:
            self.frames = tuple(range(cell_count))
        elif not isinstance(frames, list) or not 1 <= len(frames) <= 1024:
            raise ValueError("Sprite animation frames must be a list of 1–1024 cell indices")
        else:
            self.frames = tuple(integer(index, "sprite animation cell", maximum=cell_count-1) for index in frames)

    @staticmethod
    def _offset(value):
        return integer(value, "sprite animation frame offset", minimum=-65536, maximum=65536)

    def index(self, beat, *, slot=0, birth=None, seed=0, offset=0):
        stagger = self.step * slot
        if self.jitter:
            digest = blake2s(f"{seed}:{birth}:{slot}".encode("ascii"), digest_size=4).digest()
            stagger += int.from_bytes(digest, "big") % (2*self.jitter+1) - self.jitter
        specific = self.offsets.get(str(slot), stagger)
        if birth is not None and self.offsets:
            specific = self.offsets.get(f"{birth}:{slot}", specific)
        position = ((beat+self.phase)/self.cycle)*len(self.frames)
        # Stabilize exact cell boundaries against clock floating-point noise.
        nearest = round(position)
        if abs(position-nearest) <= 4*math.ulp(position):
            position = nearest
        return self.frames[(math.floor(position)+self.offset+specific+offset) % len(self.frames)]

    def beat(self, ctx, clock=None):
        if self.clock == "source":
            source = getattr(ctx, "source_beat", None)
            if source is not None:
                return source
            if clock is not None:
                return clock.beat_at(ctx.source_seconds)
            raise ValueError("Source-locked sprite animation requires a source beat")
        return ctx.beat


class SpriteSheet:
    """Equal-size grid cells. Preserve shared registration, including transparent pixels."""

    def __init__(self, image, config, *, min_cell=1, max_cell=8192):
        fields(config, BeatSpriteLoop.FIELDS | {"columns", "rows"}, "sprite sheet")
        self.columns = integer(config.get("columns", 1), "sprite columns", minimum=1, maximum=32)
        self.rows = integer(config.get("rows", 1), "sprite rows", minimum=1, maximum=32)
        if (image.width*image.height > 67_108_864 or image.width % self.columns or image.height % self.rows):
            raise ValueError("Sprite sheet must be evenly divisible and at most 64 megapixels")
        self.size = (image.width//self.columns, image.height//self.rows)
        if not all(min_cell <= side <= max_cell for side in self.size):
            raise ValueError(f"Sprite sheet cell dimensions must be in [{min_cell}, {max_cell}]")
        self.loop = BeatSpriteLoop({k: v for k, v in config.items() if k not in {"columns", "rows"}},
                                   self.rows*self.columns)
        self.image = image.convert("RGBA")
        self._cells = OrderedDict()
        if not self.image.getchannel("A").getbbox():
            raise ValueError("Sprite sheet has no visible pixels")

    def cell(self, index):
        if index not in self._cells:
            w, h = self.size
            x, y = index % self.columns*w, index // self.columns*h
            self._cells[index] = self.image.crop((x, y, x+w, y+h))
            if len(self._cells) > 32:
                self._cells.popitem(last=False)
        self._cells.move_to_end(index)
        return self._cells[index]

    def close(self):
        for image in self._cells.values():
            image.close()
        self._cells.clear()
        self.image.close()
