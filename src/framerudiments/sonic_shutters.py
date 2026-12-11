"""Infinity Shutters: bounded depth projection with deliberate source-cue holds."""

import math

from .io import fields, integer, number
from .music_motion import BeatEnvelope
from .sonic_stage_track import StageTrack

PARAMETERS = dict(
    travel=(0.65, 0.0, 4.0),
    aperture=(0.48, 0.10, 0.85),
    twist=(0.42, -1.5, 1.5),
    haze=(0.34, 0.0, 0.9),
    response=(0.85, 0.0, 1.0),
)


class InfinityShutters:
    def __init__(self, project, config, stages, peak_names, seed):
        fields(
            config, {"sides", "layers", "position", "reactive", "twist_lanes", "beat"}, "infinity shutters"
        )
        sides = integer(config.get("sides", 6), "Shutter sides", minimum=3, maximum=12)
        layers = integer(config.get("layers", 15), "Shutter layers", minimum=5, maximum=30)
        xy = config.get("position", [0.5, 0.5])
        if not isinstance(xy, list) or len(xy) != 2:
            raise ValueError("Shutter position needs two normalized coordinates")
        position = tuple(number(x, "Shutter position", minimum=0.20, maximum=0.80) for x in xy)
        self.reactive = config.get("reactive", True)
        if type(self.reactive) is not bool:
            raise ValueError("Shutter reactive must be a boolean")
        lanes = config.get("twist_lanes", list(peak_names[:1]))
        if (
            not isinstance(lanes, list)
            or any(not isinstance(name, str) or name not in peak_names for name in lanes)
            or len(set(lanes)) != len(lanes)
        ):
            raise ValueError("Shutter twist_lanes must select distinct existing peak names")
        self.lanes = frozenset(peak_names.index(name) for name in lanes)
        beat = config.get("beat", {})
        fields(
            beat,
            {"subdivision_beats", "phase_beats", "accents", "swing", "attack", "hold", "release", "curve"},
            "Shutter beat controls",
        )
        self.beat = BeatEnvelope(dict(beat, kind="beat-envelope", repeat_clock="source"), project.clock)
        self.track = StageTrack(project, stages, PARAMETERS)
        self.start = project.start_sample / project.sample_rate
        from .sonic_shutter_art import ShutterArt

        self.art = ShutterArt(sides, layers, position, seed)
        self.evidence = dict(
            sides=sides,
            layers=layers,
            position=position,
            reactive=self.reactive,
            twist_lanes=lanes,
            stage_track=self.track.evidence,
            beat=self.beat.evidence,
            travel="integral of source-second scene velocity; zero velocity is an exact camera hold",
            hold="set travel and response to zero to hold both camera and audio-driven geometry",
        )

    def draw(self, canvas, ctx, bands, hits, palette):
        now = ctx.source_seconds
        stage = self.track.at(now)
        state = stage["state"]
        response = state["response"] if self.reactive else 0.0
        low, mid, high = (value * response for value in bands)
        beat = (0.5 + 0.5 * self.beat.values(now, None)[0]) * response if response > 0 else 0.0
        tap = (
            max((value * math.exp(-8 * age) for j, age, value in hits if j in self.lanes), default=0.0)
            * response
        )
        travel = self.track.integral("travel", self.start, now)
        aperture = min(1.0, state["aperture"] + 0.23 * low)
        torsion = state["twist"] + 0.68 * tap
        shimmer = min(1.0, 0.62 * high + 0.34 * beat)
        haze = min(1.0, state["haze"] + 0.20 * mid)
        self.art.draw(canvas, palette, travel, aperture, torsion, shimmer, haze)
        return dict(
            stage=stage,
            travel=travel,
            aperture=aperture,
            torsion=torsion,
            shimmer=shimmer,
            haze=haze,
            beat=beat,
            drum=tap,
            low_mid_high=(low, mid, high),
            reactive=self.reactive,
        )
