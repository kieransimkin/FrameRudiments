"""Source-clocked show artwork: optics, materials and kinetic graphics."""

from types import SimpleNamespace

from PIL import Image

from .io import fields, number
from .modulation import RudimentModulations
from .sonic_impact_timing import ImpactTiming
from .sonic_pack_impact import IMPACT_MODES, render_impact
from .sonic_pack_matter import MATTER_MODES, render_matter
from .sonic_pack_motion import MOTION_MODES, render_motion
from .sonic_pack_optics import OPTICS_MODES, render_optics
from .sonic_stage_track import StageTrack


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


class ShowEffect:
    """Share cue, beat, spectrum, peak and DanceRudiment inputs across modes."""

    def __init__(self, project, mode, config, stage, names, events=()):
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
            self.timing = ImpactTiming(project, config["impact_timing"], events, names, self.lanes)
            if self.timing.locked_rejoin and mode != "chromatic-shatter":
                raise ValueError("rejoin_grid applies only to Chromatic Shatter")
        elif self.reads_backdrop and mode != "spectral-caustics-artwork":
            raise ValueError(f"{mode} requires show_effect.impact_timing")
        self.cue_looks = config.get("cue_looks", {})
        if "cue_looks" in config:
            if not self.timing:
                raise ValueError("show_effect.cue_looks requires impact_timing")
            fields(self.cue_looks, self.timing.anchor_names, "show effect cue_looks")
            if any(mode not in IMPACT_MODES for mode in self.cue_looks.values()):
                raise ValueError("show_effect.cue_looks values must be artwork impact modes")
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
                                 cue_looks=self.cue_looks)

    def draw(self, canvas, ctx, bands, active, palette, seed, *, plate=None):
        stage = self.track.at(ctx.source_seconds)
        controls, _, modulation = self.modulations.apply(ctx, stage["state"], {})
        controls = {key: min(1., max(0., value)) for key, value in controls.items()}
        driven = tuple(v*g for v, g in zip(bands, self.gains, strict=True)) if self.reactive else (0., 0., 0.)
        peaks = tuple((age, value) for i, age, value in active if i in self.lanes) if self.reactive else ()
        beat = self.project.clock.beat_at(ctx.source_seconds) if self.clock == "source" else ctx.beat
        if self.reads_backdrop:
            timing = (self.timing.at(ctx) if self.timing and (self.reactive or self.timing.source != "peak")
                      else None)
            handoff = timing.get("handoff") if timing is not None else None
            look = self.cue_looks.get(timing["anchor"], self.mode) if timing is not None else self.mode
            if timing is not None and timing["phase"] in ("clear", "rejoin"):
                look = self.mode  # Return to the layer's actual idle look.
            colours = tuple(c[:3] for c in palette)
            try:
                tile = self.renderer(look, canvas.size, plate, ctx.source_seconds, beat, driven,
                                     colours, seed, controls, timing)
                if handoff:
                    incoming = handoff["incoming"]
                    incoming_look = self.cue_looks.get(incoming["anchor"], self.mode)
                    next_tile = self.renderer(incoming_look, canvas.size, plate, ctx.source_seconds, beat, driven,
                                              colours, seed, controls, incoming)
                    weight = handoff["mix"]
                    if tile.getchannel("A").getextrema() == next_tile.getchannel("A").getextrema() == (255, 255):
                        tile = Image.blend(tile, next_tile, weight)
                    else:
                        tile = Image.blend(tile.convert("RGBa"), next_tile.convert("RGBa"), weight).convert("RGBA")
                    handoff["incoming_look"] = incoming_look
            except ModuleNotFoundError as exc:
                if exc.name == "numpy":
                    raise ValueError("Install framerudiments[materials] to render this show effect") from exc
                raise
            canvas.paste(tile)
            return dict(family=self.family, audio_response=self.reactive, beat=beat, bands=driven,
                        peak_count=len(peaks), controls=controls, stage=stage, modulation=modulation,
                        timing=timing, look=look)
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
