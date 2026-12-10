"""Source-clocked show artwork: optics, materials and kinetic graphics."""

from types import SimpleNamespace

from .io import fields, number
from .modulation import RudimentModulations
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

    def __init__(self, project, mode, config, stage, names):
        fields(config, {"reactive", "band_gains", "peak_lanes", "beat_clock", "modulations", *PARAMETERS},
               "show effect")
        self.mode = mode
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

    def draw(self, canvas, ctx, bands, active, palette, seed):
        stage = self.track.at(ctx.source_seconds)
        controls, _, modulation = self.modulations.apply(ctx, stage["state"], {})
        controls = {key: min(1., max(0., value)) for key, value in controls.items()}
        driven = tuple(v*g for v, g in zip(bands, self.gains, strict=True)) if self.reactive else (0., 0., 0.)
        peaks = tuple((age, value) for i, age, value in active if i in self.lanes) if self.reactive else ()
        beat = self.project.clock.beat_at(ctx.source_seconds) if self.clock == "source" else ctx.beat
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
