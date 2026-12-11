"""Source-clocked show artwork: optics, materials and kinetic graphics."""

from types import SimpleNamespace

from PIL import Image, ImageColor

from .io import fields, integer, number
from .modulation import RudimentModulations
from .sonic_impact_timing import ImpactTiming
from .sonic_pack_impact import GRID_REJOIN_IMPACT_MODES, IMPACT_MODES, render_impact
from .sonic_pack_matter import MATTER_MODES, render_matter
from .sonic_pack_motion import MOTION_MODES, render_motion
from .sonic_pack_optics import OPTICS_MODES, render_optics
from .sonic_stage_track import StageTrack
from .sonic_style_cues import StyleCues, pinned_style_events


FAMILIES = (
    ("optics", OPTICS_MODES, render_optics),
    ("matter", MATTER_MODES, render_matter),
    ("kinetic", MOTION_MODES, render_motion),
)
MODES = tuple(mode for _, modes, _ in FAMILIES for mode in modes)
PARAMETERS = {
    "amount": (0.8, 0.0, 1.0),
    "speed": (0.48, 0.0, 1.0),
    "density": (0.62, 0.0, 1.0),
    "phase": (0.0, 0.0, 1.0),
}


def parse_sonic_palette(palette, label="Sonic palette"):
    if not isinstance(palette, list) or not 4 <= len(palette) <= 8 or any(
        not isinstance(value, str) for value in palette
    ):
        raise ValueError(f"{label} needs 4..8 CSS colours")
    try:
        return tuple(ImageColor.getcolor(value, "RGBA") for value in palette)
    except ValueError as exc:
        raise ValueError(f"{label} has an invalid CSS colour") from exc


def cue_style(value):
    if isinstance(value, str):
        value = {"mode": value}
    fields(value, {"mode", "palette", "seed", "style_cues", *PARAMETERS}, "show effect cue look")
    result = {}
    if "mode" in value:
        if value["mode"] not in IMPACT_MODES:
            raise ValueError("show_effect.cue_looks values must choose artwork impact modes")
        result["mode"] = value["mode"]
    if "palette" in value:
        result["palette"] = parse_sonic_palette(value["palette"], "Cue look palette")
    if "seed" in value:
        result["seed"] = integer(value["seed"], "Cue look seed")
    if "style_cues" in value:
        result["style_cues"] = value["style_cues"]
    result["controls"] = {k: number(value[k], f"Cue look {k}", minimum=0, maximum=1)
                          for k in PARAMETERS if k in value}
    return result


class ShowEffect:
    """Share cue, beat, spectrum, peak and DanceRudiment inputs across modes."""

    def __init__(self, project, mode, config, stage, names, events=(), *, palette=()):
        fields(config, {"reactive", "band_gains", "peak_lanes", "beat_clock", "modulations",
                        "impact_timing", "cue_looks", *PARAMETERS},
               "show effect")
        self.mode = mode
        self.reads_backdrop = mode in IMPACT_MODES
        if self.reads_backdrop:
            self.family, self.renderer = "impact", render_impact
        else:
            self.family, self.renderer = next((family, draw) for family, modes, draw in FAMILIES if mode in modes)
        self.reactive = config.get("reactive", True)
        if type(self.reactive) is not bool:
            raise ValueError("show_effect.reactive must be a boolean")
        band_gains = config.get("band_gains", [1, 1, 1])
        if not isinstance(band_gains, list) or len(band_gains) != 3:
            raise ValueError("show_effect.band_gains needs low, mid and high in that order")
        self.gains = tuple(number(v, "Show effect band gain", minimum=0, maximum=1) for v in band_gains)
        lanes = config.get("peak_lanes", list(names))
        if (not isinstance(lanes, list) or any(not isinstance(n, str) or n not in names for n in lanes)
                or len(lanes) != len(set(lanes))):
            raise ValueError("Show effect peak_lanes must select unique configured peak names")
        self.lanes = frozenset(names.index(name) for name in lanes)
        self.clock = config.get("beat_clock", "continuous")
        if self.clock not in ("source", "continuous"):
            raise ValueError("Show effect beat_clock must be source or continuous")
        self.timing = None
        if "impact_timing" in config:
            if not self.reads_backdrop:
                raise ValueError("impact_timing needs a backdrop impact effect")
            timing_config = config["impact_timing"]
            if isinstance(timing_config, dict) and timing_config.get("source") == "cue+peak" and not self.reactive:
                events = ()
            self.timing = ImpactTiming(project, timing_config, events, names, self.lanes)
            if self.timing.locked_rejoin and mode not in GRID_REJOIN_IMPACT_MODES:
                raise ValueError("rejoin_grid applies only to Chromatic Shatter and Tape Splice")
        elif self.reads_backdrop and mode != "spectral-caustics-artwork":
            raise ValueError(f"{mode} requires show_effect.impact_timing")
        self.cue_looks = config.get("cue_looks", {})
        if "cue_looks" in config:
            if not self.timing:
                raise ValueError("show_effect.cue_looks requires impact_timing")
            fields(self.cue_looks, self.timing.anchor_names, "show effect cue_looks")
        self.variants = {name: cue_style(value) for name, value in self.cue_looks.items()}
        style_cue_ref = None
        if any("style_cues" in v for v in self.variants.values()):
            style_cue_ref, entries = pinned_style_events(project)
            for variant in self.variants.values():
                if "style_cues" in variant:
                    variant["program"] = StyleCues(project.clock, entries, variant.pop("style_cues"),
                                                   PARAMETERS, len(variant.get("palette", palette)),
                                                   parse_sonic_palette)
        if self.timing and self.timing.locked_rejoin and any(
            row.get("mode", self.mode) not in GRID_REJOIN_IMPACT_MODES for row in self.variants.values()
        ):
            raise ValueError("rejoin_grid applies only to Chromatic Shatter and Tape Splice, including cue looks")
        self.project = project
        fields(stage, {"default", "cues"}, "show effect stage track")
        stage_defaults = stage.get("default", {})
        fields(stage_defaults, set(PARAMETERS), "show effect stage defaults")
        defaults = {key: config[key] for key in PARAMETERS.keys() & config.keys()}
        self.track = StageTrack(project, {**stage, "default": {**defaults, **stage_defaults}}, PARAMETERS, musical=True)

        def context_at(frame):
            return SimpleNamespace(frame=frame, source_seconds=project.source_time(frame),
                                   beat=project.continuous_beat(frame))

        self.modulations = RudimentModulations(project, config.get("modulations", []), context_at)
        if any(d.scope != "style" or d.property not in PARAMETERS for d in self.modulations.drivers):
            raise ValueError("Show effect only modulates style.amount, style.speed, style.density, style.phase")
        project.inputs.extend(self.modulations.files)
        self.evidence = dict(family=self.family, mode=mode, seed_policy="authored integer",
                             beat_clock=self.clock, band_gains=self.gains, peak_lanes=lanes,
                             audio_response=self.reactive, stage_track=self.track.evidence,
                             modulations=self.modulations.evidence)

        if self.reads_backdrop:
            self.evidence.update(reads_backdrop=True, impact_timing=self.timing.evidence if self.timing else None,
                                 cue_looks=self.cue_looks,
                                 style_cue_file=style_cue_ref,
                                 cue_control_order="stage, cue overrides, style cues, live rudiment modulation")

    def timing_at(self, ctx):
        if self.timing and (self.reactive or self.timing.source != "peak"):
            return self.timing.at(ctx)
        return None

    def _driven_controls(self, ctx, state):
        values, _, modulation = self.modulations.apply(ctx, state, {})
        return {key: min(1., max(0., value)) for key, value in values.items()}, modulation

    def style_at(self, ctx, event, palette, seed, *, stage=None):
        """Resolve native look state without reading the backdrop or drawing pixels."""
        if stage is None:
            stage = self.track.at(ctx.source_seconds)
        if event is None or event["phase"] in ("clear", "rejoin"):
            variant = {}
        else:
            variant = self.variants.get(event["anchor"], {})
        colours = variant.get("palette", palette)
        controls = variant.get("controls", {})
        readings = {}
        if "program" in variant and event["phase"] != "lead":
            def base_at(prop, seconds):
                if prop == "palette":
                    return colours
                return controls[prop] if prop in controls else self.track.at(seconds)["state"][prop]

            updates, readings = variant["program"].at(
                event["impact_source_seconds"], event["activation_end_source_seconds"], ctx.source_seconds, base_at,
            )
            colours = updates.pop("palette", colours)
            controls = {**controls, **updates}
        controls, modulation = self._driven_controls(ctx, {**stage["state"], **controls})
        return dict(mode=variant.get("mode", self.mode), palette=tuple(c[:3] for c in colours),
                    seed=variant.get("seed", seed), controls=controls, modulation=modulation, style_cues=readings)

    def draw(self, canvas, ctx, bands, active, palette, seed, *, plate=None):
        stage = self.track.at(ctx.source_seconds)
        driven = tuple(v*g for v, g in zip(bands, self.gains, strict=True)) if self.reactive else (0., 0., 0.)
        peaks = tuple((age, value) for i, age, value in active if i in self.lanes) if self.reactive else ()
        beat = self.project.clock.beat_at(ctx.source_seconds) if self.clock == "source" else ctx.beat
        if self.reads_backdrop:
            timing = self.timing_at(ctx)
            handoff = timing.get("handoff") if timing is not None else None
            style = self.style_at(ctx, timing, palette, seed, stage=stage)

            def render(event, inputs):
                return self.renderer(inputs["mode"], canvas.size, plate, ctx.source_seconds, beat, driven,
                                     inputs["palette"], inputs["seed"], inputs["controls"], event)

            try:
                tile = render(timing, style)
                if handoff:
                    incoming = handoff["incoming"]
                    next_style = self.style_at(ctx, incoming, palette, seed, stage=stage)
                    next_tile = render(incoming, next_style)
                    weight = handoff["mix"]
                    if tile.getchannel("A").getextrema() == next_tile.getchannel("A").getextrema() == (255, 255):
                        tile = Image.blend(tile, next_tile, weight)
                    else:
                        tile = Image.blend(tile.convert("RGBa"), next_tile.convert("RGBa"), weight).convert("RGBA")
                    handoff.update(incoming_look=next_style["mode"], incoming_style=next_style)
            except ModuleNotFoundError as exc:
                if exc.name == "numpy":
                    raise ValueError("Install framerudiments[materials] to render this show effect") from exc
                raise
            canvas.paste(tile)
            return dict(family=self.family, audio_response=self.reactive, beat=beat, bands=driven,
                        peak_count=len(peaks), controls=style["controls"], stage=stage, modulation=style["modulation"],
                        timing=timing, look=style["mode"], look_style=style)
        controls, modulation = self._driven_controls(ctx, stage["state"])
        try:
            tile = self.renderer(self.mode, canvas.size, ctx.source_seconds, beat, driven, peaks,
                                 tuple(c[:3] for c in palette), seed, controls)
        except ModuleNotFoundError as exc:
            if exc.name == "numpy" and self.family == "optics":
                raise ValueError("Install framerudiments[materials] to render the optical show effects") from exc
            raise
        canvas.alpha_composite(tile)
        return dict(family=self.family, audio_response=self.reactive, beat=beat, bands=driven,
                    peak_count=len(peaks), controls=controls, stage=stage, modulation=modulation)
