"""Pressure Emblem layer: stable artwork, independent musical inputs and scene cues."""

from PIL import Image

from .io import fields, number
from .music_motion import BeatEnvelope
from .sonic_stage_track import StageTrack

PARAMETERS = dict(
    rim=(0.55, 0.0, 2.0), field=(0.25, 0.0, 2.0), spread=(0.8, 0.0, 2.0), pressure=(0.55, 0.0, 2.0)
)


class PressureEmblem:
    def __init__(self, project, config, stages, peak_names, seed):
        fields(config, {"asset", "scale", "position", "reactive", "beat", "kick_lanes"}, "pressure emblem")
        self.reactive = config.get("reactive", True)
        if type(self.reactive) is not bool:
            raise ValueError("Pressure Emblem reactive must be a boolean")
        self.scale = number(config.get("scale", 0.48), "Pressure Emblem scale", minimum=0.15, maximum=0.70)
        position = config.get("position", [0.5, 0.5])
        if not isinstance(position, list) or len(position) != 2:
            raise ValueError("Pressure Emblem position needs two normalized coordinates")
        edge = max(0.20, self.scale / 2 + 0.03)
        self.position = tuple(
            number(v, "Pressure Emblem position", minimum=edge, maximum=1 - edge) for v in position
        )
        ref = project.ref(config["asset"])
        if ref["bytes"] > 32 * 1024 * 1024:
            raise ValueError("Pressure Emblem asset exceeds its byte budget")
        with Image.open(ref["path"]) as image:
            if image.format not in ("PNG", "WEBP") or image.width * image.height > 4_194_304:
                raise ValueError("Pressure Emblem needs a bounded PNG or WebP asset")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Pressure Emblem needs a static asset")
            asset = image.convert("RGBA")
        if asset.getchannel("A").getbbox() is None:
            raise ValueError("Pressure Emblem asset is entirely transparent")
        beat = config.get("beat", {})
        fields(
            beat,
            {"subdivision_beats", "phase_beats", "accents", "swing", "attack", "hold", "release", "curve"},
            "Pressure Emblem beat controls",
        )
        self.beat = BeatEnvelope(dict(beat, kind="beat-envelope", repeat_clock="source"), project.clock)
        lanes = config.get("kick_lanes", list(peak_names[:1]))
        if (
            not isinstance(lanes, list)
            or any(not isinstance(name, str) or name not in peak_names for name in lanes)
            or len(set(lanes)) != len(lanes)
        ):
            raise ValueError("Pressure Emblem kick_lanes must select distinct existing peak names")
        self.kick = frozenset(peak_names.index(name) for name in lanes)
        self.track = StageTrack(project, stages, PARAMETERS)
        from .sonic_pressure_art import PressureArt

        self.art = PressureArt(asset, self.scale, self.position, seed)
        self.evidence = dict(
            asset=ref,
            reactive=self.reactive,
            beat=self.beat.evidence,
            kick_lanes=lanes,
            stage_track=self.track.evidence,
            scale=self.scale,
            position=self.position,
            motion_policy="source-clock local rim, field and waves; static protected artwork",
        )

    def draw(self, canvas, ctx, bands, hits, palette):
        now = ctx.source_seconds
        stage = self.track.at(now)
        if self.reactive:
            spectrum = bands
            beat = (self.beat.values(now, None)[0] + 1) * 0.5
            waves = tuple((age, value) for i, age, value in hits if i in self.kick)
        else:
            spectrum = (0.0, 0.0, 0.0)
            beat = 0.0
            waves = ()
        self.art.draw(canvas, now, palette, spectrum, beat, waves, stage["state"])
        w, h = canvas.size
        r = min(w, h) * self.scale / 2
        x, y = self.position[0] * w, self.position[1] * h
        return dict(
            stage=stage,
            beat=beat,
            low_mid_high=spectrum,
            waves=waves,
            reactive=self.reactive,
            protected_bounds=(x - r, y - r, x + r, y + r),
        )
