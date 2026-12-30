"""Deterministic word-following sprite with continuous and timed particle treatments.

Native DanceRudiments contributes only an explicitly selected, scalar bounce axis.
Word and cue events stay on their exact source-bound encoded-frame ledger; no
mutable emitter state, synthetic audio beat or forward-time sampling is used.
"""

from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
from fnmatch import fnmatchcase
import math
import random

from PIL import Image, ImageDraw, ImageFilter

from .musical_timing import resolve_event_frames, validate_event_span
from .sprite_animation import SpriteSheet
from .io import fields, integer, number
from .motion import Motion
from .modulation import RudimentModulations
from .particle_engine import _shape_mask, _read_cues
from .rich_subtitles import rgba, word_centres
from .timeline import half_up
from fractions import Fraction


ALLOWED_MODULATIONS = {
    "indicator_size",
    "indicator_glow",
    "indicator_opacity",
    "offset_x",
    "offset_y",
    "rotation",
    "bounce_amplitude",
    "particle_rate",
    "particle_size",
    "particle_glow",
    "particle_opacity",
    "particle_burst",
}
MAX_ACTIVE = 384


def _sig(seed, frame, ordinal):
    return random.Random((int(seed) * 1103515245 + frame * 1664525 + ordinal * 1013904223) & 0xFFFFFFFF)


def _profile(row, label, time_factor=1):
    fields(
        row,
        {
            "burst_count",
            "rate_multiplier",
            "size_multiplier",
            "colour",
            "glow",
            "duration_frames",
            "opacity",
            "indicator_scale",
            "indicator_colour",
        },
        label,
    )
    result = dict(
        burst_count=integer(row.get("burst_count", 0), f"{label} burst", maximum=128),
        rate_multiplier=number(row.get("rate_multiplier", 1), f"{label} rate", minimum=0, maximum=12),
        size_multiplier=number(row.get("size_multiplier", 1), f"{label} size", minimum=0.1, maximum=6),
        glow=number(row.get("glow", 0), f"{label} glow", minimum=0, maximum=24),
        opacity=number(row.get("opacity", 1), f"{label} opacity", minimum=0, maximum=1),
        indicator_scale=number(
            row.get("indicator_scale", 1), f"{label} indicator scale", minimum=0.2, maximum=4
        ),
        duration_frames=validate_event_span(
            row.get("duration_frames", 12), minimum=1, maximum=240 * time_factor
        ),
    )
    result["colour"] = rgba(row["colour"], f"{label} particle colour") if "colour" in row else None
    result["indicator_colour"] = (
        rgba(row["indicator_colour"], f"{label} indicator colour") if "indicator_colour" in row else None
    )
    result["specified"] = set(row)
    result["duration_spec"] = row.get("duration_frames", 12)
    return result


def _colour(colour):
    return rgba(colour, "sprite colour")


def _unit(value):
    return min(1.0, max(0.0, value))


class WordIndicator:
    """Independent overlay drawn after line captions and before final-frame FX."""

    def __init__(self, project, config, context_at, text_block):
        fields(
            config,
            {
                "sprite",
                "sprite_animation",
                "glyph",
                "size",
                "colour",
                "glow",
                "opacity",
                "position",
                "offset_x",
                "offset_y",
                "travel_frames",
                "travel_mode",
                "travel_arc",
                "gap_policy",
                "bounce",
                "rotation",
                "particles",
                "modulations",
            },
            "word indicator",
        )
        if not project.lyrics or not project.words or text_block is None:
            raise ValueError(
                "Word indicator requires both lyrics and word_lyrics and a full-line captions block"
            )
        if text_block.mode != "current" or text_block.word_mode == "current":
            raise ValueError("Word indicator requires full-line current captions, not isolated word captions")
        self.project, self.context_at, self.block = project, context_at, text_block
        self.font_ref = text_block.font_ref
        self.glyph = config.get("glyph", "spark")
        if self.glyph not in {"spark", "orb", "star", "diamond", "ring"}:
            raise ValueError("Unknown indicator glyph")
        self.sprite_ref = project.ref(config["sprite"]) if "sprite" in config else None
        self.sprite = self.sheet = None
        if self.sprite_ref:
            with Image.open(self.sprite_ref["path"]) as source:
                if "sprite_animation" in config:
                    self.sheet = SpriteSheet(source, config["sprite_animation"], min_cell=2, max_cell=1024)
                else:
                    if not all(2 <= side <= 1024 for side in source.size):
                        raise ValueError("Indicator sprite dimensions must be between 2 and 1024")
                    self.sprite = source.convert("RGBA")
                    if self.sprite.getchannel("A").getbbox() is None:
                        raise ValueError("Word indicator sprite must have visible pixels")
        elif "sprite_animation" in config:
            raise ValueError("Indicator sprite_animation requires sprite")
        self.position = config.get("position", "above")
        if self.position not in {"above", "below", "on"}:
            raise ValueError("Indicator position must be above, below or on")
        time_factor = getattr(project, "_time_sampling_factor", 1)
        self.travel_spec = config.get("travel_frames", 8)
        self.travel = validate_event_span(self.travel_spec, maximum=120 * time_factor)
        self._time_factor = time_factor
        self.travel_mode = config.get("travel_mode", "after_hit")
        if self.travel_mode not in {"after_hit", "between_words"}:
            raise ValueError("Indicator travel_mode must be after_hit or between_words")
        self.gap_policy = config.get(
            "gap_policy", "bridge" if self.travel_mode == "between_words" else "hide"
        )
        if not isinstance(self.gap_policy, str) or self.gap_policy not in {"bridge", "hide"}:
            raise ValueError("Indicator gap_policy must be bridge or hide")
        self.travel_arc = number(
            config.get("travel_arc", 0), "indicator travel arc", minimum=0, maximum=250
        )
        self._next_words = {}
        timed_words = [
            row for row in project.words if row.get("text") and row.get("word_index") is not None
        ]
        self._position_words = timed_words
        self._position_frames = [row["frame"] for row in timed_words]
        for current, following in zip(timed_words, timed_words[1:]):
            if (
                current.get("cycle") == following.get("cycle")
                and current.get("line_frame") == following.get("line_frame")
                and current.get("line_order") == following.get("line_order")
                and following["frame"] > current["frame"]
            ):
                key = (current["frame"], current.get("source_order"), current.get("cycle"))
                self._next_words[key] = following
        self.style = dict(
            indicator_size=number(config.get("size", 18), "indicator size", minimum=2, maximum=256),
            indicator_glow=number(config.get("glow", 4), "indicator glow", minimum=0, maximum=24),
            indicator_opacity=number(config.get("opacity", 1), "indicator opacity", minimum=0, maximum=1),
            offset_x=number(config.get("offset_x", 0), "indicator offset x", minimum=-300, maximum=300),
            offset_y=number(config.get("offset_y", 12), "indicator offset y", minimum=-300, maximum=300),
            rotation=number(config.get("rotation", 0), "indicator rotation", minimum=-360, maximum=360),
            bounce_amplitude=0.0,
            particle_rate=0.0,
            particle_size=0.0,
            particle_glow=0.0,
            particle_opacity=0.0,
            particle_burst=0.0,
        )
        self.colour = _colour(config.get("colour", "#fff6ba"))
        self.bounce = None
        self.bounce_axis = 0
        if "bounce" in config:
            bounce = config["bounce"]
            fields(bounce, {"motion", "axis", "amplitude"}, "indicator bounce")
            self.bounce = Motion(bounce["motion"], project.base, project.clock)
            dims = self.bounce.value_dimensions
            axis = bounce.get("axis", 0)
            if isinstance(axis, str):
                if axis not in dims:
                    raise ValueError("Indicator bounce axis not found in native movement")
                axis = dims.index(axis)
            self.bounce_axis = integer(axis, "indicator bounce axis", maximum=len(dims) - 1)
            self.style["bounce_amplitude"] = number(
                bounce.get("amplitude", 20), "bounce amplitude", minimum=0, maximum=250
            )
            project.inputs.extend(self.bounce.files)
        self.modulations = RudimentModulations(project, config.get("modulations", []), context_at)
        for driver in self.modulations.drivers:
            if driver.target not in {f"style.{key}" for key in ALLOWED_MODULATIONS}:
                raise ValueError(f"Unsupported word indicator modulation: {driver.target}")
        project.inputs.extend(self.modulations.files)
        self._events = {"word": {}, "cue": {}}
        for row in project.words:
            if row["text"] and row.get("word_index") is not None:
                self._events["word"].setdefault(row["frame"], []).append(row["text"])
        particle = config.get("particles", {})
        fields(
            particle,
            {
                "mode",
                "kind",
                "rate",
                "burst_count",
                "size",
                "lifetime_frames",
                "speed",
                "spread",
                "gravity",
                "wind",
                "colour",
                "opacity",
                "glow",
                "seed",
                "on_word",
                "on_cue",
                "cue_labels",
                "cue_file",
                "trail",
                "sprite",
                "sprite_animation",
            },
            "word indicator particles",
        )
        self.particle_sheet = self.particle_sprite = self.particle_ref = None
        if "sprite" in particle:
            self.particle_ref = project.ref(particle["sprite"])
            with Image.open(self.particle_ref["path"]) as source:
                if "sprite_animation" in particle:
                    self.particle_sheet = SpriteSheet(source, particle["sprite_animation"], min_cell=2, max_cell=1024)
                else:
                    if not all(2 <= side <= 1024 for side in source.size):
                        raise ValueError("Indicator particle sprite dimensions must be between 2 and 1024")
                    self.particle_sprite = source.convert("RGBA")
        elif "sprite_animation" in particle:
            raise ValueError("Indicator particle sprite_animation requires sprite")
        self.particle_mode = particle.get("mode", "off")
        if self.particle_mode not in {"off", "continuous", "word", "cue", "hybrid"}:
            raise ValueError("Particles mode must be off/continuous/word/cue/hybrid")
        self.particle_kind = particle.get("kind", "sparks")
        if self.particle_kind not in {"sparks", "smoke", "embers", "confetti", "fireflies", "glitter"}:
            raise ValueError("Unsupported indicator particle kind")
        self.rate = number(particle.get("rate", 12), "indicator particle rate", minimum=0, maximum=120)
        self.burst = integer(particle.get("burst_count", 14), "indicator particle burst", maximum=128)
        self.particle_size = number(particle.get("size", 5), "indicator particle size", minimum=1, maximum=30)
        self.particle_lifetime_spec = particle.get("lifetime_frames", 35)
        self.particle_lifetime = validate_event_span(
            self.particle_lifetime_spec, minimum=1, maximum=240 * time_factor
        )
        self.particle_speed = number(
            particle.get("speed", 1.7), "indicator particle speed", minimum=0, maximum=12
        )
        self.particle_spread = number(
            particle.get("spread", 360), "indicator particle spread", minimum=0, maximum=360
        )
        self.particle_gravity = number(
            particle.get("gravity", 0), "indicator particle gravity", minimum=-2, maximum=2
        )
        self.particle_wind = number(particle.get("wind", 0), "indicator particle wind", minimum=-2, maximum=2)
        self.particle_colour = _colour(particle.get("colour", "#f9c67d"))
        self.particle_opacity = number(
            particle.get("opacity", 0.9), "indicator particle opacity", minimum=0, maximum=1
        )
        self.particle_glow = number(particle.get("glow", 1), "indicator particle glow", minimum=0, maximum=24)
        self.particle_trail = number(particle.get("trail", 0), "particle trail", minimum=0, maximum=30)
        self.seed = integer(particle.get("seed", 23), "indicator particle seed", maximum=2147483647)
        self.on_word = _profile(particle.get("on_word", {}), "word trigger", time_factor)
        self.on_cue = _profile(particle.get("on_cue", {}), "cue trigger", time_factor)
        labels = particle.get("cue_labels", [])
        if not isinstance(labels, list) or len(labels) > 64 or any(not isinstance(x, str) for x in labels):
            raise ValueError("Cue label patterns must be a list of up to 64 strings")
        self.cue_patterns = tuple(x.upper() for x in labels)
        self.cue_ref = project.ref(particle["cue_file"]) if "cue_file" in particle else None
        if self.cue_ref:
            from_file = _read_cues(self.cue_ref["path"], source_sha=project.audio_ref["sha256"])
            first = Fraction(project.start_sample, project.sample_rate)
            span = Fraction(project.end_sample - project.start_sample, project.sample_rate)
            cue_rows = []
            for cycle in range(project.repeats):
                for event in from_file:
                    if first <= event.second < first + span:
                        idx = half_up((event.second - first + cycle * span) * project.fps)
                        if idx < project.frame_count:
                            cue_rows.append(dict(frame=idx, text=event.raw))
        else:
            cue_rows = project.cues
        for event in cue_rows:
            label = event.get("text", "")
            if label and (
                not self.cue_patterns
                or any(fnmatchcase(label.upper(), pattern) for pattern in self.cue_patterns)
            ):
                self._events["cue"].setdefault(event["frame"], []).append(label)
        self.style.update(
            particle_rate=self.rate,
            particle_size=self.particle_size,
            particle_glow=self.particle_glow,
            particle_opacity=self.particle_opacity,
            particle_burst=self.burst,
        )
        self._event_frames = {key: sorted(value) for key, value in self._events.items()}
        self.frame_report = None
        self.evidence = dict(
            sprite=self.sprite_ref,
            sprite_animation=config.get("sprite_animation"),
            particle_sprite=self.particle_ref,
            particle_sprite_animation=particle.get("sprite_animation"),
            font=self.font_ref,
            glyph=self.glyph,
            mode=self.particle_mode,
            source_clock="encoded words/cues + optional native bounce axis",
            travel={
                "mode": self.travel_mode,
                "frames": self.travel,
                **({"authored_span": self.travel_spec, "frames_is_history_bound": True}
                   if isinstance(self.travel_spec, dict) else {}),
                "arc_pixels": self.travel_arc,
                "gap_policy": self.gap_policy,
                "landing_authority": "next encoded word frame" if self.travel_mode == "between_words" else None,
            },
            bounce=self.bounce.evidence if self.bounce else None,
            modulations=self.modulations.evidence,
            cue_file=self.cue_ref,
            cue_events=sum(map(len, self._events["cue"].values())),
            word_events=sum(map(len, self._events["word"].values())),
            seed=self.seed,
        )

    def _style_at(self, frame):
        ctx = self.context_at(frame)
        numeric, _, report = self.modulations.apply(ctx, self.style, {})
        bounds = {
            "indicator_size": (2, 256),
            "indicator_glow": (0, 24),
            "indicator_opacity": (0, 1),
            "offset_x": (-300, 300),
            "offset_y": (-300, 300),
            "rotation": (-360, 360),
            "bounce_amplitude": (0, 250),
            "particle_rate": (0, 120),
            "particle_size": (0, 30),
            "particle_glow": (0, 24),
            "particle_opacity": (0, 1),
            "particle_burst": (0, 128),
        }
        for key, (lo, hi) in bounds.items():
            numeric[key] = number(numeric[key], f"modulated {key}", minimum=lo, maximum=hi)
        return numeric, report

    def _position_word(self, ctx):
        """Decorative position only; never extend the acoustic/highlight state."""
        if ctx.word is not None or self.gap_policy == "hide":
            return ctx.word
        line = ctx.lyric
        if not line or not line.get("text"):
            return None
        index = bisect_right(self._position_frames, ctx.frame) - 1
        if index < 0:
            return None
        word = self._position_words[index]
        key = (word["frame"], word.get("source_order"), word.get("cycle"))
        following = self._next_words.get(key)
        if (
            following is not None
            and word.get("line_frame") == line.get("frame")
            and word.get("cycle") == line.get("cycle")
            and word["frame"] <= ctx.frame < following["frame"]
        ):
            return word
        return None

    @lru_cache(maxsize=4096)
    def _centre(self, frame):
        ctx = self.context_at(frame)
        word, line = self._position_word(ctx), ctx.lyric
        if not word or not line or not line.get("text") or word.get("word_index") is None:
            return None
        positions = word_centres(self.block, line["text"])
        i = word["word_index"]
        if not 0 <= i < len(positions):
            return None
        x, y = positions[i]
        arc = 0.0
        if self.travel_mode == "between_words" and self.travel:
            key = (word["frame"], word.get("source_order"), word.get("cycle"))
            following = self._next_words.get(key)
            if following is not None:
                target_index = following["word_index"]
                travel = resolve_event_frames(self.project, self.travel_spec, following["frame"],
                                              maximum=120 * self._time_factor, backwards=True)
                start = max(word["frame"], following["frame"] - travel)
                if frame >= start and 0 <= target_index < len(positions):
                    u = _unit((frame - start) / max(1, following["frame"] - start))
                    smooth = u * u * (3 - 2 * u)
                    target = positions[target_index]
                    x = x + (target[0] - x) * smooth
                    y = y + (target[1] - y) * smooth
                    arc = math.sin(math.pi * u) * self.travel_arc
        elif self.travel and i:
            travel = resolve_event_frames(self.project, self.travel_spec, word["frame"],
                                          maximum=120 * self._time_factor)
            u = _unit((frame - word["frame"]) / max(1, travel))
            smooth = u * u * (3 - 2 * u)
            before = positions[i - 1]
            x = before[0] + (x - before[0]) * smooth
            y = before[1] + (y - before[1]) * smooth
        style, _ = self._style_at(frame)
        h = style["indicator_size"]
        if self.position == "below":
            y += self.block.maximum * 1.1 + h / 2
        elif self.position == "above":
            y -= h / 2 + style["offset_y"]
        else:
            y += self.block.maximum * 0.5
        y -= arc
        if self.bounce:
            values = self.bounce.sample(ctx.source_seconds, continuous_beat=ctx.beat)
            y -= values[self.bounce_axis] * style["bounce_amplitude"]
        return x + style["offset_x"], y, style

    def _recent(self, frame, kind):
        profile = self.on_word if kind == "word" else self.on_cue
        frames = self._event_frames[kind]
        index = bisect_right(frames, frame) - 1
        if index < 0:
            return None
        duration = resolve_event_frames(self.project, profile.get("duration_spec", profile["duration_frames"]), frames[index],
                                        minimum=1, maximum=240 * self._time_factor)
        if frame - frames[index] >= duration:
            return None
        return frames[index]

    def _profile_at(self, frame):
        state = dict(
            indicator_colour=None,
            indicator_scale=1.0,
            size_multiplier=1.0,
            rate_multiplier=1.0,
            colour=None,
            glow=0.0,
            opacity=1.0,
        )
        for kind, profile in (("word", self.on_word), ("cue", self.on_cue)):
            if self._recent(frame, kind) is not None:
                for key in profile["specified"]:
                    if key in state and profile.get(key) is not None:
                        state[key] = profile[key]
        return state

    def _symbol(self, size, colour, rotation, sprite=None):
        desired_size = max(2, min(256, size))
        size = math.ceil(desired_size)
        sprite = self.sprite if sprite is None else sprite
        if sprite is not None:
            tile = sprite.resize((size, size), Image.Resampling.LANCZOS)
            tint = Image.new("RGBA", tile.size, colour)
            mixed = Image.blend(tile, tint, 0.35)
            mixed.putalpha(tile.getchannel("A"))
            tile = mixed
        else:
            tile = Image.new("RGBA", (size, size))
            draw = ImageDraw.Draw(tile)
            pad = max(1, size // 8)
            if self.glyph == "ring":
                draw.ellipse((pad, pad, size - pad, size - pad), outline=colour, width=max(1, size // 6))
            elif self.glyph == "diamond":
                draw.polygon(
                    ((size / 2, pad), (size - pad, size / 2), (size / 2, size - pad), (pad, size / 2)),
                    fill=colour,
                )
            elif self.glyph == "star":
                xy = []
                for n in range(10):
                    theta = -math.pi / 2 + n * math.pi / 5
                    radius = size * (0.44 if n % 2 == 0 else 0.19)
                    xy.append((size / 2 + math.cos(theta) * radius, size / 2 + math.sin(theta) * radius))
                draw.polygon(xy, fill=colour)
            elif self.glyph == "orb":
                draw.ellipse((pad, pad, size - pad, size - pad), fill=colour)
            else:
                draw.line((size / 2, pad, size / 2, size - pad), fill=colour, width=max(2, size // 5))
                draw.line((pad, size / 2, size - pad, size / 2), fill=colour, width=max(2, size // 5))
                draw.ellipse((size * 0.36, size * 0.36, size * 0.64, size * 0.64), fill="#ffffff")
        from .transforms import transform_rgba
        angle = math.radians(rotation)
        extent = math.ceil(desired_size*(abs(math.cos(angle))+abs(math.sin(angle))))
        return transform_rgba(tile, scale=desired_size/size, rotation=rotation, size=(extent, extent))

    def _particles(self, canvas, frame, context=None):
        if self.particle_mode == "off":
            return 0, 0
        loop = self.particle_sheet.loop if self.particle_sheet else None
        beat = loop.beat(context if context is not None else self.context_at(frame), self.project.clock) if loop else None
        born, count = 0, 0
        first = max(0, frame - self.particle_lifetime + 1)
        for n in range(first, frame + 1):
            lifetime = resolve_event_frames(self.project, self.particle_lifetime_spec, n,
                                            minimum=1, maximum=240 * self._time_factor)
            if frame - n >= lifetime:
                continue
            centre = self._centre(n)
            if centre is None:
                continue
            x, y, parameters = centre
            effects = self._profile_at(n)
            births = []
            if self.particle_mode in {"continuous", "hybrid"}:
                rate = parameters["particle_rate"] * effects["rate_multiplier"]
                # Counter-based fractional births; no mutable emitter accumulators.
                expected = rate / self.project.fps
                whole = math.floor(expected)
                fractional = expected - whole
                rng = _sig(self.seed, n, 999)
                births.extend((j, "continuous") for j in range(whole + int(rng.random() < fractional)))
            if self.particle_mode in {"word", "hybrid"} and n in self._events["word"]:
                amount = round(
                    self.on_word["burst_count"]
                    if "burst_count" in self.on_word["specified"]
                    else parameters["particle_burst"]
                )
                births.extend((1000 + j, "word") for j in range(min(128, amount)))
            if self.particle_mode in {"cue", "hybrid"} and n in self._events["cue"]:
                amount = round(
                    self.on_cue["burst_count"]
                    if "burst_count" in self.on_cue["specified"]
                    else parameters["particle_burst"]
                )
                births.extend((2000 + j, "cue") for j in range(min(128, amount)))
            if n == frame:
                born += len(births)
            for ident, trigger in births:
                if count >= MAX_ACTIVE:
                    return born, count
                rng = _sig(self.seed, n, ident)
                age = frame - n
                fade = (1 - age / lifetime) ** 1.5
                theta = math.radians(-90 + (rng.random() - 0.5) * self.particle_spread)
                velocity = self.particle_speed * (0.5 + rng.random())
                px = x + math.cos(theta) * velocity * age + self.particle_wind * age * age * 0.5
                py = y + math.sin(theta) * velocity * age + self.particle_gravity * age * age * 0.5
                size = max(
                    1,
                    min(
                        128,
                        parameters["particle_size"]
                        * effects["size_multiplier"]
                        * (0.7 + rng.random() * 0.6),
                    ),
                )
                a = _unit(parameters["particle_opacity"] * effects["opacity"] * fade)
                colour = effects["colour"] or self.particle_colour
                if trigger == "word" and self.on_word["colour"]:
                    colour = self.on_word["colour"]
                if trigger == "cue" and self.on_cue["colour"]:
                    colour = self.on_cue["colour"]
                if self.particle_kind in {"smoke", "fireflies"}:
                    shape = "soft"
                elif self.particle_kind == "confetti":
                    shape = "square"
                elif self.particle_kind == "sparks":
                    shape = "streak"
                else:
                    shape = "star"
                desired_size = max(3, 2*size+1)
                shape_mask = _shape_mask(shape, math.ceil(desired_size), 70 if shape == "soft" else 10)
                source = self.particle_sprite
                if loop:
                    slot = ident % 1000
                    cell = loop.index(beat, slot=slot, birth=n, seed=self.seed + ident-slot)
                    source = self.particle_sheet.cell(cell)
                if source is not None:
                    tile = source.resize(shape_mask.size, Image.Resampling.LANCZOS)
                    alpha = tile.getchannel("A")
                else:
                    tile = Image.new("RGBA", shape_mask.size, colour)
                    alpha = shape_mask
                tile.putalpha(alpha.point(lambda value: round(value * a)))
                from .transforms import stroke_rgba, transform_rgba
                tile = transform_rgba(tile, scale=desired_size/tile.width)
                if self.particle_trail:
                    stroke_rgba(canvas, (px, py),
                        (px-math.cos(theta)*self.particle_trail, py-math.sin(theta)*self.particle_trail),
                        colour=(*colour[:3], round(a*90)), width=max(1, size/3))
                x0, y0 = px - tile.width / 2, py - tile.height / 2
                glow = parameters["particle_glow"] + effects["glow"]
                if glow:
                    margin = min(72, math.ceil(glow * 2))
                    padded = Image.new("RGBA", (tile.width + margin * 2, tile.height + margin * 2))
                    padded.alpha_composite(tile, (margin, margin))
                    halo = padded.filter(ImageFilter.GaussianBlur(glow))
                    self._clip_tile(canvas, halo, x0 - margin, y0 - margin)
                self._clip_tile(canvas, tile, x0, y0)
                count += 1
        return born, count

    @staticmethod
    def _clip_tile(canvas, tile, x, y):
        from .transforms import place_rgba
        place_rgba(canvas, tile, (x, y))

    def close(self):
        for asset in (self.sprite, self.sheet, self.particle_sprite, self.particle_sheet):
            if asset is not None:
                asset.close()

    def draw(self, image, ctx):
        self.frame_report = None
        if not 0 <= ctx.frame < self.project.frame_count:
            raise ValueError("Indicator frame exceeds video duration")
        centre = self._centre(ctx.frame)
        if centre is None:
            return None
        position_word = self._position_word(ctx)
        x, y, parameters = centre
        effects = self._profile_at(ctx.frame)
        layer = Image.new("RGBA", image.size)
        born, active = self._particles(layer, ctx.frame, ctx)
        colour = effects["indicator_colour"] or self.colour
        size = parameters["indicator_size"] * effects["indicator_scale"]
        cell = None
        if self.sheet:
            loop = self.sheet.loop
            cell = loop.index(loop.beat(ctx, self.project.clock))
        tile = self._symbol(size, colour, parameters["rotation"],
                            self.sheet.cell(cell) if self.sheet is not None else None)
        opacity = parameters["indicator_opacity"] * effects["opacity"]
        tile.putalpha(tile.getchannel("A").point(lambda a: round(a * opacity)))
        glow = parameters["indicator_glow"] + effects["glow"]
        if glow:
            margin = min(72, math.ceil(glow * 2))
            padded = Image.new("RGBA", (tile.width + margin * 2, tile.height + margin * 2))
            padded.alpha_composite(tile, (margin, margin))
            blurred = padded.filter(ImageFilter.GaussianBlur(glow))
            self._clip_tile(
                layer, blurred, x - tile.width / 2 - margin, y - tile.height / 2 - margin
            )
        self._clip_tile(layer, tile, x - tile.width / 2, y - tile.height / 2)
        image.alpha_composite(layer)
        self.frame_report = dict(
            kind="word-indicator",
            animation_cell=cell,
            frame=ctx.frame,
            word=position_word["text"],
            word_index=position_word["word_index"],
            center=[round(x, 3), round(y, 3)],
            particles_births=born,
            particles_active=active,
            cue_trigger=ctx.frame in self._events["cue"],
            word_trigger=ctx.frame in self._events["word"],
            travel_mode=self.travel_mode,
            landed=bool(ctx.word and ctx.frame == ctx.word["frame"]),
        )
        if ctx.word is None:
            self.frame_report.update(bridged_gap=True, sung_word_active=False)
        return layer.getchannel("A").getbbox()
