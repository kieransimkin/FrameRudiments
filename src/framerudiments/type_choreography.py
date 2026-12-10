"""Beat-clocked outline and echo choreography around an unchanged title plate."""

from copy import deepcopy
from dataclasses import dataclass
import math
import re

from PIL import Image, ImageChops, ImageDraw, ImageFont, features

from .effects import within
from .io import fields, integer, number, rectangle
from .music_motion import AnalysisMotion, BeatEnvelope
from .note_view_support import colour, text
from .particle_timing import EPSILON, seconds_for_beat
from .sonic_stage_track import StageTrack
from .transforms import place_rgba


SCENE_PARAMETERS = {
    "response": (1.0, 0.0, 1.0),
    "hats": (1.0, 0.0, 1.0),
    "bass": (1.0, 0.0, 1.0),
}
_STYLE_FIELDS = {"box", "font_size", "min_font_size", "line_spacing", "stroke", "colour", "font"}
_DRIVER_FIELDS = {
    "file", "axes", "frequency_hz", "gain", "source_sha256", "source_offset_seconds",
}
_HAT_FIELDS = {"threshold", "rise_seconds", "hold_seconds", "release_seconds"}
_DEFAULT_PALETTE = ["#62f5eb", "#ad6bf7", "#ffbd65"]


@dataclass(frozen=True, slots=True)
class OutlineUnit:
    size: tuple
    centre: tuple
    mask: Image.Image
    title: str


class Settle:
    """Hold decoration off on an authored downbeat, then ease it back in."""

    def __init__(self, config):
        fields(config, {"beats_per_bar", "phase_beats", "hold_beats", "recover_beats"}, "type settle")
        self.interval = number(config.get("beats_per_bar", 4), "type downbeat interval", minimum=1, maximum=64)
        self.phase = number(config.get("phase_beats", 0), "type downbeat phase")
        self.hold = number(config.get("hold_beats", 0.06), "type downbeat hold", minimum=0, maximum=self.interval)
        self.recover = number(
            config.get("recover_beats", 0.28), "type downbeat recovery", minimum=0, maximum=self.interval
        )
        if not 0 < self.hold + self.recover <= self.interval:
            raise ValueError("Type settle hold plus recovery must be positive and fit the downbeat interval")

    def at(self, beat):
        elapsed = (beat - self.phase) % self.interval
        if elapsed < EPSILON or self.interval - elapsed < EPSILON or elapsed <= self.hold:
            return 0.0
        if self.recover == 0:
            return 1.0
        f = min(1.0, (elapsed - self.hold) / self.recover)
        return f * f * (3.0 - 2.0 * f)


def _read_signal(project, config, mode):
    fields(config, _DRIVER_FIELDS | (_HAT_FIELDS if mode == "pulse" else set()), "type audio driver")
    if "file" not in config or ("axes" in config) == ("frequency_hz" in config):
        raise ValueError("Type audio driver needs a pinned file and either axes or a frequency range")
    project.ref(config["file"])
    motion = AnalysisMotion(
        {
            "source_sha256": project.audio_ref["sha256"],
            **config,
            "kind": "analysis",
            "response": mode,
            "reducer": "max" if mode == "pulse" else "rms",
        },
        project.base,
    )
    rows = motion.evidence["provenance"]
    if any(
        row.get("output_scale") != "bipolar"
        or (mode == "level" and row.get("mode") != "fourier")
        or (mode == "pulse" and row.get("mode") not in ("peak", "average", "moving-average", "fourier"))
        for row in rows
    ):
        raise ValueError("Type needs bipolar StemLab peaks/bands and bipolar Fourier bass axes")
    origin = motion.native.beat_zero_seconds + motion.offset
    if (origin + motion.first / motion.rate > project.start_sample / project.sample_rate + EPSILON
            or origin + motion.end / motion.rate < project.end_sample / project.sample_rate - EPSILON):
        raise ValueError("Type driver must cover the source excerpt on its recorded clock")
    return motion


def _unit_outlines(font, row):
    """Keep ligatures, marks and bidi on one shaped row rather than split clusters."""
    if not row.isascii():
        return ((row, 0.0),), "shaped-row"
    if features.check_feature("raqm"):
        no_join = ["-liga", "-clig", "-dlig", "-hlig", "-calt"]
        shaped = font.getmask(row)
        separate = font.getmask(row, features=no_join)
        if shaped.size != separate.size or bytes(shaped) != bytes(separate):
            return ((row, 0.0),), "shaped-row"
    # Prefix lengths including the current letter preserve pair kerning; the
    # independently painted glyphs below are decoration, never the lead title.
    return tuple((char, font.getlength(row[:i + 1]) - font.getlength(char))
                 for i, char in enumerate(row) if char != " "), "glyphs"


def _outline(font, part, position, width, factor):
    # Pad one high-resolution pixel so filtering cannot crop the outer contour.
    left, top, right, bottom = font.getbbox(part, stroke_width=width)
    if right <= left or bottom <= top:
        return None
    padded = (right - left + 2, bottom - top + 2)
    base = Image.new("L", padded)
    wide = Image.new("L", padded)
    place = (1 - left, 1 - top)
    ImageDraw.Draw(base).text(place, part, font=font, fill=255)
    ImageDraw.Draw(wide).text(place, part, font=font, fill=255, stroke_width=width, stroke_fill=255)
    outline = ImageChops.subtract(wide, base)
    dimensions = tuple(max(1, math.ceil(v / factor)) for v in padded)
    native = outline.resize(dimensions, Image.Resampling.LANCZOS) if factor > 1 else outline
    if not native.getbbox():
        return None
    centre = (position[0] + (left - 1 + padded[0] / 2) / factor,
              position[1] + (top - 1 + padded[1] / 2) / factor)
    return OutlineUnit(dimensions, centre, native, part)


class TypeChoreographyLayer:
    motion = None

    def __init__(self, project, config, text_block):
        fields(config, {"id", "type", "bounds", "text", "style", "hats", "bass", "choreography", "stage_track"},
               "type choreography layer")
        self.cfg = deepcopy(config)
        self.id = config.get("id")
        if not isinstance(self.id, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", self.id):
            raise ValueError("Type choreography needs a valid layer id")
        box = rectangle(config.get("bounds"), "Type bounds", project.width, project.height)
        if any(int(x) != x for x in box):
            raise ValueError("Type bounds need integer pixels")
        self.bounds = tuple(map(int, box))
        self.size = (self.bounds[2] - self.bounds[0], self.bounds[3] - self.bounds[1])
        self.text = text(config.get("text"), "Title", 160)
        style = config.get("style")
        fields(style, _STYLE_FIELDS, "type title style")
        title = rectangle(style.get("box", list(box)), "Title box", project.width, project.height)
        if not within(title, box):
            raise ValueError("Title box must be inside the type layer bounds")
        colour(style.get("colour", "#f5eddf"), "Title colour")
        local_box = [v - self.bounds[i % 2] for i, v in enumerate(title)]
        block = text_block(project, {**style, "box": local_box}, label="choreographed title")
        self.lead = Image.new("RGBA", self.size)
        block.draw(self.lead, self.text)
        # A partially covered antialiasing pixel of the lead is still protected.
        self.protected = self.lead.getchannel("A").point([255] + [0] * 255)
        self.lead_bbox = self.lead.getbbox()
        self.clock = project.clock
        self.start = project.start_sample / project.sample_rate
        self.start_beat = self.clock.beat_at(self.start)
        self.hats = (_read_signal(project, config["hats"], "pulse") if "hats" in config
                     else BeatEnvelope({"repeat_clock": "source", "subdivision_beats": 0.5,
                                        "accents": [0.8, 1], "release": 0.15}, project.clock))
        self.bass = _read_signal(project, config["bass"], "level") if "bass" in config else None

        options = config.get("choreography", {})
        fields(options, {"stagger_beats", "outline_px", "drift_px", "flick_px", "palette", "settle"},
               "type choreography")
        self.stagger = number(options.get("stagger_beats", 0.125), "type glyph stagger", minimum=0, maximum=4)
        side = max(self.size)
        self.drift = number(options.get("drift_px", min(side, 18)), "type bass drift", minimum=0, maximum=side)
        self.flick = number(options.get("flick_px", min(side, 14)), "type hat flick", minimum=0, maximum=side)
        outline = integer(options.get("outline_px", 2), "type outline", minimum=1, maximum=32)
        palette = options.get("palette", _DEFAULT_PALETTE)
        if not isinstance(palette, list) or len(palette) != 3:
            raise ValueError("Type palette needs three colours: bass left, bass right, hat accent")
        self.palette = tuple(colour(value, "Type palette") for value in palette)
        self.settle = Settle(options.get("settle", {}))
        self.track = StageTrack(project, config.get("stage_track", {}), SCENE_PARAMETERS)
        factor = project.output_quality.vector_scale
        base_font, rows, _, _ = block.layout(self.text)
        font = ImageFont.truetype(block.font_ref["path"], base_font.size * factor)
        w = block.stroke * factor
        boxes = [font.getbbox(row, stroke_width=w) for row in rows]
        height = sum(b - t for _, t, _, b in boxes) + block.spacing * factor * (len(rows) - 1)
        left, top, right, bottom = (v * factor for v in block.box)
        y = top + (bottom - top - height) / 2
        units, shaping = [], []
        for row, (row_l, row_t, row_r, row_b) in zip(rows, boxes):
            x = left + (right - left - (row_r - row_l)) / 2 - row_l
            positions, mode = _unit_outlines(font, row)
            shaping.append(mode)
            for part, offset in positions:
                unit = _outline(font, part, ((x + offset) / factor, (y - row_t) / factor), outline * factor, factor)
                if unit is not None:
                    units.append(unit)
            y += row_b - row_t + block.spacing * factor
        self.units = tuple(units)
        self.evidence = dict(
            bounds=self.bounds, font=block.font_ref, shaping=shaping, ornament_units=len(self.units),
            hats=self.hats.evidence, bass=self.bass.evidence if self.bass is not None else None,
            stage_track=self.track.evidence, timing="source-beat stagger, original source seconds for recordings",
            vector_scale=factor, lead_protected=True,
        )
        self.frame_report = None

    @staticmethod
    def _strength(motion, when):
        if motion is None or (isinstance(motion, AnalysisMotion) and all(motion.silent)):
            return 0.0
        value, level, _ = motion.values(when, None)
        if isinstance(motion, AnalysisMotion) and motion.response == "level":
            # Keep zero energy at zero even with AnalysisMotion's bipolar gain.
            return min(1.0, max(0.0, (level + 1.0) / 2 * motion.gain))
        return min(1.0, max(0.0, (value + 1.0) / 2))

    def _hat(self, when, beat, i):
        delayed = beat - i * self.stagger
        if delayed < self.start_beat - EPSILON:
            return 0.0
        sample = seconds_for_beat(self.clock, delayed, self.start, when) if i and self.stagger else when
        return self._strength(self.hats, sample)

    @staticmethod
    def _stamp(canvas, unit, colour, weight, offset, scale=1.0, twist=0.0):
        opacity = min(255, max(0, round(colour[3] * weight)))
        if not opacity:
            return
        tile = Image.new("RGBA", unit.size, (*colour[:3], 0))
        tile.putalpha(unit.mask.point([round(x * opacity / 255) for x in range(256)]))
        place_rgba(canvas, tile, (unit.centre[0] + offset[0], unit.centre[1] + offset[1]),
                   scale=scale, rotation=twist, anchor=(unit.size[0] / 2, unit.size[1] / 2))

    def draw(self, image, context):
        now = context.source_seconds
        beat = context.source_beat if context.source_beat is not None else self.clock.beat_at(now)
        stage = self.track.at(now)
        state = stage["state"]
        settle = self.settle.at(beat)
        response = settle * state["response"]
        bass = self._strength(self.bass, now) * state["bass"] if response else 0.0
        strengths = [self._hat(now, beat, i) * state["hats"] if response and state["hats"] else 0.0
                     for i in range(len(self.units))]
        if self.units and (bass or any(strengths)):
            output = Image.new("RGBA", self.size)
            for i, (unit, hat) in enumerate(zip(self.units, strengths)):
                # Direction differs across the title. Both copies use the same
                # untouched silhouette with progressively bent outer echoes.
                arc = (2 * i / max(1, len(self.units) - 1) - 1)
                x = self.drift * bass * (0.72 + 0.28 * abs(arc))
                y = self.drift * bass * arc * 0.40
                expansion = 1 + 0.21 * bass
                if bass:
                    self._stamp(output, unit, self.palette[0], response * bass * 0.82,
                                (-x, -y * 0.7), expansion, -11 * bass * arc)
                    self._stamp(output, unit, self.palette[1], response * bass * 0.78,
                                (x, y), expansion, 11 * bass * arc)
                if hat:
                    self._stamp(output, unit, self.palette[2], response * hat,
                                (self.flick * hat * arc * 0.28, -self.flick * hat),
                                1 + hat * 0.10, 7 * hat * arc)
            output.putalpha(ImageChops.multiply(output.getchannel("A"), self.protected))
            output.alpha_composite(self.lead)
        else:
            output = self.lead
        image.alpha_composite(output, self.bounds[:2])
        visible = self.lead_bbox if output is self.lead else output.getbbox()
        self.frame_report = dict(
            source_seconds=now, source_beat=beat, stage=stage, settle=settle,
            bass=round(bass, 6), hats=[round(value, 6) for value in strengths],
        )
        if visible is None:
            return None
        return tuple(v + self.bounds[i % 2] for i, v in enumerate(visible))

    def close(self):
        self.units = ()
        self.frame_report = None
