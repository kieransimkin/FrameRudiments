"""Composited, seekable artwork driven by pinned StemLab analysis recordings."""

from bisect import bisect_right
from copy import deepcopy
import json
import math
import re

from PIL import Image, ImageColor

from .effects import alpha_scaled
from .io import fields, integer, number, rectangle
from .music_motion import AnalysisMotion, _recording
from .note_view_support import text
from .sonic_show_pack import IMPACT_MODES, MODES as ART_MODES, ShowEffect
from .sonic_mix_inputs import MIX_FIELDS, MIX_MODES, PitchInputs, StereoRecording, WeatherInputs, tide_state

SPECTRAL_MODES = ("spectral-caustics", "frequency-weather", "band-braid")
TRANSIENT_MODES = ("stem-relay", "transient-shadow-theatre", "resonant-glass")
FLUID_IMPACTS = ("ripple-pool", "droplet-crowns")
DROPLET_ART = ("droplet-glass", "droplet-fountain", "droplet-merger")
DROPLET_MODES = ("droplet-crowns",) + DROPLET_ART
FLUID_FLOW = ("ink-eddies", "laminar-currents")
FLUID_MODES = FLUID_IMPACTS + FLUID_FLOW + DROPLET_ART
SHOW_MODES = (*ART_MODES, *IMPACT_MODES)

SONIC_MODES = (
    SPECTRAL_MODES
    + TRANSIENT_MODES
    + FLUID_MODES
    + MIX_MODES
    + SHOW_MODES
    + (
        "stem-conversation",
        "section-energy-map",
        "peak-phase-compass",
        "spectral-fingerprint",
        "pressure-emblem",
        "infinity-shutters",
        "circuit-atlas",
        "relight-the-set",
        "club-lens",
        "phosphor-scope",
        "living-ink",
        "motion-paint",
        "song-echo-map",
        "isf-audio",
    )
)
FLUID_CONTROLS = {
    "speed": (1.0, 0.25, 3.0),
    "damping": (1.0, 0.2, 4.0),
    "spread": (1.0, 0.25, 2.0),
    "drop_seconds": (0.22, 0.06, 0.7),
}
DEFAULT_PALETTE = ("#55e4cd", "#b49aff", "#ffab75", "#70bbff")
MAX_SCAN_PIPS = 262_144
MAX_EVENTS_PER_FRAME = 96


def peak_samples(levels, threshold, spacing):
    """First pip of a local maximum plateau, earliest wins during the refractory gap."""
    start, last = 1, -spacing
    while start + 1 < len(levels):
        end = start
        value = levels[start]
        if value >= threshold and value > levels[start - 1]:
            while end + 1 < len(levels) and levels[end + 1] == value:
                end += 1
            if end + 1 < len(levels) and value > levels[end + 1] and start - last >= spacing:
                yield start, value
                last = start
        start = end + 1


def _ref(project, pin):
    ref = project.ref(pin)
    if ref["bytes"] > 64 * 1024 * 1024:
        raise ValueError("Sonic analysis recordings may not exceed 64 MiB")
    return ref


def _axes(meta):
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError as exc:
            raise ValueError("Sonic visualisers need StemLab recording provenance") from exc
    rows = meta.get("axes") if isinstance(meta, dict) and meta.get("producer") == "StemLab" else None
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("name"), str) for row in rows
    ):
        raise ValueError("Sonic visualisers need StemLab recording provenance")
    result = {row["name"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Sonic recording axis provenance names must be unique")
    return result


class SonicVisualiserLayer:
    motion = None

    def __init__(self, project, config):
        fields(
            config,
            {
                "id",
                "type",
                "mode",
                "bounds",
                "spectrum",
                "peaks",
                "palette",
                "seed",
                "lifetime_seconds",
                "travel_seconds",
                "rendezvous_seconds",
                "opacity",
                "fluid",
                "drop_timing",
                "conversation",
                "energy_map",
                "phase_compass",
                "fingerprint",
                "emblem",
                "shutters",
                "circuit",
                "relight",
                "club_lens",
                "scope",
                "living_ink",
                "motion_paint",
                "echo_map",
                "isf_audio",
                "stage_track",
                "show_effect",
                *MIX_FIELDS,
            },
            "sonic visualiser",
        )
        self.cfg = deepcopy(config)
        self.id = config.get("id")
        self.mode = config.get("mode")
        if not isinstance(self.id, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", self.id):
            raise ValueError("Sonic visualiser needs a bounded layer id")
        if self.mode not in SONIC_MODES:
            raise ValueError("Unknown sonic visualiser mode")
        bounds = rectangle(config.get("bounds"), "Sonic bounds", project.width, project.height)
        if any(int(v) != v for v in bounds):
            raise ValueError("Sonic bounds need integer pixels")
        self.bounds = tuple(map(int, bounds))
        self.opacity = number(config.get("opacity", 1), "Sonic opacity", minimum=0, maximum=1)
        self.seed = integer(config.get("seed", 0), "Sonic seed")
        palette = config.get("palette", list(DEFAULT_PALETTE))
        if (
            not isinstance(palette, list)
            or not 4 <= len(palette) <= 8
            or any(not isinstance(value, str) for value in palette)
        ):
            raise ValueError("Sonic palette needs 4..8 CSS colours")
        self.palette = tuple(ImageColor.getcolor(value, "RGBA") for value in palette)
        self.lifetime = number(
            config.get("lifetime_seconds", 0.65), "Sonic hit lifetime", minimum=0.1, maximum=3
        )
        self.travel = number(
            config.get("travel_seconds", 0.18), "Sonic relay travel", minimum=0.05, maximum=0.8
        )
        self.rendezvous = number(
            config.get("rendezvous_seconds", 0.045), "Sonic relay rendezvous", minimum=0, maximum=0.12
        )
        if self.mode == "stem-relay" and not self.travel < self.lifetime:
            raise ValueError("Sonic relay travel must be shorter than the hit lifetime")
        self.fluid = None
        if self.mode in FLUID_MODES:
            fluid = config.get("fluid", {})
            fields(fluid, set(FLUID_CONTROLS), "sonic fluid controls")
            self.fluid = {
                key: number(fluid.get(key, default), f"Sonic fluid {key}", minimum=low, maximum=high)
                for key, (default, low, high) in FLUID_CONTROLS.items()
            }
            if self.mode in DROPLET_MODES and self.fluid["drop_seconds"] >= self.lifetime:
                raise ValueError("Droplet fall must be shorter than the hit lifetime")
        elif "fluid" in config:
            raise ValueError("Sonic fluid controls apply only to fluid modes")
        self.master = project.audio_ref["sha256"]
        self.start = project.start_sample / project.sample_rate
        self.end = project.end_sample / project.sample_rate
        self.spectrum, self.gain = [], 1.0
        if "spectrum" in config:
            self._spectrum(project, config["spectrum"])
        elif self.mode in (
            *SPECTRAL_MODES,
            "resonant-glass",
            "laminar-currents",
            "spectral-tides",
            "section-energy-map",
            "pressure-emblem",
            "infinity-shutters",
        ):
            raise ValueError("This sonic visualiser requires a spectrum recording")
        rows = config.get("peaks", [])
        if not isinstance(rows, list) or len(rows) > 8:
            raise ValueError("Sonic peaks needs a list of up to eight recorded axes")
        if self.mode in (*TRANSIENT_MODES, "ripple-pool", "ink-eddies") and not rows:
            raise ValueError("This sonic visualiser requires at least one peak axis")
        self.drop_timing = None
        if self.mode in DROPLET_MODES:
            from .sonic_drop_timing import DropTiming

            self.drop_timing = DropTiming(config.get("drop_timing", {}))
            if self.drop_timing.mix and not self.spectrum:
                raise ValueError("Drop spectrum_mix requires a spectrum recording")
            if self.drop_timing.periodic and rows:
                raise ValueError("Use peak-to-beat to combine peak tracks with beat timing")
            if not self.drop_timing.periodic and not rows:
                raise ValueError("This drop timing requires at least one peak axis")
        elif "drop_timing" in config:
            raise ValueError("drop_timing applies only to droplet modes")
        self.names, tracks, events = [], [], []
        for index, row in enumerate(rows):
            track, hits = self._peaks(project, row, index)
            self.names.append(track["name"])
            tracks.append(track)
            events.extend(hits)
        self.events = sorted(events)
        self.times = [event[0] for event in self.events]
        if self.drop_timing is not None:
            self.drop_names = self.drop_timing.lanes if self.drop_timing.periodic else tuple(self.names)
            self.drops = tuple(
                self.drop_timing.events(
                    project.clock,
                    self.start,
                    self.end,
                    self.fluid["drop_seconds"],
                    self.events,
                    self._bands_at,
                )
            )
            self.drop_times = tuple(drop.launch for drop in self.drops)
        self.evidence = dict(
            mode=self.mode,
            source_sha256=self.master,
            signal_clock="native recording pips to project source seconds; resets at each excerpt repeat",
            spectrum=[motion.evidence for motion in self.spectrum],
            peaks=tracks,
            peak_policy="first sample of each local maximum plateau, no video-frame or beat quantization",
            frame_peak_limit=MAX_EVENTS_PER_FRAME,
        )
        if self.fluid is not None:
            self.evidence["fluid"] = self.fluid.copy()
        if self.drop_timing is not None:
            self.evidence["drop_timing"] = dict(
                mode=self.drop_timing.mode,
                events=len(self.drops),
                clock=project.data["clock"],
                spectrum_mix=self.drop_timing.mix,
            )
        self.mix_input = None
        allowed_mix = {
            "standing-wave-sand": {"pitch_analysis", "pitch_midi"},
            "stereo-silk": {"stereo"},
            "spectral-tides": {"tides"},
            "stem-weather-map": {"weather_tracks", "weather_history_seconds"},
        }.get(self.mode, set())
        if set(config).intersection(MIX_FIELDS) - allowed_mix:
            raise ValueError("Sonic mix settings belong to a different mode")
        if self.mode == "standing-wave-sand":
            self.mix_input = PitchInputs(project, config)
        elif self.mode == "stereo-silk":
            if "stereo" not in config:
                raise ValueError("Stereo Silk needs a pinned stereo recording")
            self.mix_input = StereoRecording(project, config["stereo"])
        elif self.mode == "stem-weather-map":
            self.mix_input = WeatherInputs(project, config, self.names)
        elif self.mode == "spectral-tides":
            tides = config.get("tides", {})
            fields(tides, {"memory_seconds"}, "spectral tides")
            self.tide_memory = number(
                tides.get("memory_seconds", 1.2), "Tides memory", minimum=0.1, maximum=4
            )
            self.evidence["tides"] = dict(memory_seconds=self.tide_memory)
        if self.mix_input is not None:
            self.evidence["mix"] = self.mix_input.evidence
        self.conversation = None
        if self.mode == "stem-conversation":
            from .sonic_conversation import StemConversation

            self.conversation = StemConversation(
                project, config.get("conversation", {}), self.events, self.names
            )
            self.evidence["conversation"] = self.conversation.evidence
        elif "conversation" in config:
            raise ValueError("Conversation settings apply only to stem-conversation")
        self.energy_map = None
        if self.mode == "section-energy-map":
            from .sonic_energy_map import EnergyMap

            self.energy_map = EnergyMap(project, config.get("energy_map", {}), self._bands_at, self.events)
            self.evidence["energy_map"] = self.energy_map.evidence
        elif "energy_map" in config:
            raise ValueError("Energy map settings apply only to section-energy-map")
        self.phase_compass = None
        if self.mode == "peak-phase-compass":
            from .sonic_peak_phase import PeakPhaseCompass

            self.phase_compass = PeakPhaseCompass(
                project, config.get("phase_compass", {}), self.events, self.names
            )
            self.evidence["phase_compass"] = self.phase_compass.evidence
        elif "phase_compass" in config:
            raise ValueError("Phase compass settings apply only to peak-phase-compass")
        self.fingerprint = None
        if self.mode == "spectral-fingerprint":
            if "fingerprint" not in config:
                raise ValueError("Spectral Fingerprints needs pinned Fourier settings")
            from .sonic_fingerprint import SpectralFingerprint

            self.fingerprint = SpectralFingerprint(project, config["fingerprint"])
            self.evidence["fingerprint"] = self.fingerprint.evidence
        elif "fingerprint" in config:
            raise ValueError("Fingerprint settings apply only to spectral-fingerprint")
        self.emblem = None
        if self.mode == "pressure-emblem":
            if "emblem" not in config:
                raise ValueError("Pressure Emblem needs an asset and its emblem settings")
            from .sonic_pressure import PressureEmblem

            self.emblem = PressureEmblem(
                project, config["emblem"], config.get("stage_track", {}), self.names, self.seed
            )
            self.evidence["emblem"] = self.emblem.evidence
        elif "emblem" in config:
            raise ValueError("Emblem settings apply only to pressure-emblem")
        self.shutters = None
        if self.mode == "infinity-shutters":
            from .sonic_shutters import InfinityShutters

            self.shutters = InfinityShutters(
                project, config.get("shutters", {}), config.get("stage_track", {}), self.names, self.seed
            )
            self.evidence["shutters"] = self.shutters.evidence
        elif "shutters" in config:
            raise ValueError("Shutter settings apply only to infinity-shutters")
        self.circuit = None
        if self.mode == "circuit-atlas":
            from .sonic_circuit import CircuitAtlas

            self.circuit = CircuitAtlas(
                project,
                config.get("circuit", {}),
                config.get("stage_track", {}),
                self.names,
                self.events,
                self.seed,
            )
            self.evidence["circuit"] = self.circuit.evidence
        elif "circuit" in config:
            raise ValueError("Circuit settings apply only to circuit-atlas")
        self.scope = None
        if self.mode == "phosphor-scope":
            if "spectrum" in config or "peaks" in config:
                raise ValueError("Phosphor Scope uses source PCM, not saved spectrum or peak tracks")
            try:
                from .sonic_scope import PhosphorScope
            except ImportError as exc:
                raise ValueError("Install framerudiments[scope] to render Phosphor Scope") from exc

            self.scope = PhosphorScope(project, config.get("scope", {}))
            self.evidence["scope"] = self.scope.evidence
            self.evidence["signal_clock"] = self.scope.evidence["clock"]
        elif "scope" in config:
            raise ValueError("Scope settings apply only to phosphor-scope")
        self.ink = None
        if self.mode == "living-ink":
            try:
                from .sonic_living_ink import LivingInk
            except ImportError as exc:
                raise ValueError("Install framerudiments[materials] to render Living Ink") from exc

            left, top, right, bottom = self.bounds
            self.ink = LivingInk(
                config.get("living_ink", {}),
                start=self.start,
                end=self.end,
                size=(right - left, bottom - top),
                names=self.names,
                events=self.events,
                seed=self.seed,
                bands_at=self._bands_at if self.spectrum else None,
            )
            self.evidence["living_ink"] = self.ink.evidence
        elif "living_ink" in config:
            raise ValueError("Living Ink settings apply only to living-ink")
        self.paint = None
        if self.mode == "motion-paint":
            if "motion_paint" not in config:
                raise ValueError("Motion Paint requires pinned footage and a flow manifest")
            try:
                from .sonic_motion_paint import MotionPaint
            except ImportError as exc:
                raise ValueError("Install framerudiments[materials] to render Motion Paint") from exc

            self.paint = MotionPaint(
                project, config["motion_paint"], self.names, self.events, self.start, self.end
            )
            self.evidence["motion_paint"] = self.paint.evidence
        elif "motion_paint" in config:
            raise ValueError("Motion Paint settings apply only to motion-paint")
        self.echo = None
        if self.mode == "song-echo-map":
            from .sonic_echo_map import SongEchoMap

            self.echo = SongEchoMap(project, config.get("echo_map", {}))
            self.evidence["echo_map"] = self.echo.evidence
        elif "echo_map" in config:
            raise ValueError("Echo map settings apply only to song-echo-map")
        self.isf = None
        if self.mode == "isf-audio":
            if project.data.get("effects") or project.data.get("effect_graph_backend") in ("gpu", "auto"):
                raise ValueError("ISF audio cannot share this release's GL context with other GL compositor effects")
            try:
                from .sonic_isf import TrustedISFAudio
            except ImportError as exc:
                raise ValueError("Install framerudiments[gpu,scope] to render ISF audio") from exc

            left, top, right, bottom = self.bounds
            self.isf = TrustedISFAudio(project, config.get("isf_audio", {}), (right - left, bottom - top))
            self.evidence["isf_audio"] = self.isf.evidence
        elif "isf_audio" in config:
            raise ValueError("ISF audio settings apply only to isf-audio")
        self.relight = None
        if self.mode == "relight-the-set":
            try:
                from .sonic_relight import RelightSet
            except ImportError as exc:
                raise ValueError("Install framerudiments[materials] to render Relight the Set") from exc
            left, top, right, bottom = self.bounds
            self.relight = RelightSet(
                project, config.get("relight", {}), config.get("stage_track", {}),
                self.names, (right - left, bottom - top)
            )
            self.evidence["relight"] = self.relight.evidence
        elif "relight" in config:
            raise ValueError("Relight settings apply only to relight-the-set")
        self.club_lens = None
        if self.mode == "club-lens":
            from .sonic_club_lens import ClubLens

            self.club_lens = ClubLens(
                project,
                config.get("club_lens", {}),
                config.get("stage_track", {}),
                self.names,
                self.events,
                self.seed,
            )
            self.evidence["club_lens"] = self.club_lens.evidence
        elif "club_lens" in config:
            raise ValueError("Club Lens settings apply only to club-lens")
        self.show_effect = None
        if self.mode in SHOW_MODES:
            self.show_effect = ShowEffect(project, self.mode, config.get("show_effect", {}),
                                          config.get("stage_track", {}), self.names, self.events)
            self.evidence["show_effect"] = self.show_effect.evidence
        elif "show_effect" in config:
            raise ValueError("show_effect requires a show pack mode")
        if "stage_track" in config and self.mode not in (
            *SHOW_MODES,
            "pressure-emblem",
            "infinity-shutters",
            "circuit-atlas",
            "relight-the-set",
            "club-lens",
        ):
            raise ValueError("stage_track needs a supported scene visualiser")
        self.frame_report = None

    @property
    def reads_backdrop(self):
        return self.show_effect is not None and self.show_effect.reads_backdrop

    def _spectrum(self, project, cfg):
        fields(cfg, {"file", "bands", "gain"}, "sonic spectrum")
        ref = _ref(project, cfg["file"])
        bands = cfg.get("bands", [[35, 180], [180, 1500], [1500, 9000]])
        if not isinstance(bands, list) or len(bands) != 3:
            raise ValueError("Sonic spectrum requires exactly three low/mid/high frequency ranges")
        self.gain = number(cfg.get("gain", 1), "Sonic spectrum gain", minimum=0.01, maximum=8)
        _, _, _, meta = _recording(ref["path"], ref["sha256"])
        _axes(meta)
        previous = 0
        for bounds in bands:
            motion = AnalysisMotion(
                dict(
                    kind="analysis",
                    file=cfg["file"],
                    frequency_hz=bounds,
                    reducer="rms",
                    source_sha256=self.master,
                ),
                project.base,
            )
            if bounds[0] < previous:
                raise ValueError("Sonic spectrum requires ordered, non-overlapping frequency ranges")
            previous = bounds[1]
            if any(
                row.get("mode") != "fourier" or row.get("output_scale") != "bipolar"
                for row in motion.evidence["provenance"]
            ):
                raise ValueError("Sonic spectrum needs bipolar Fourier recording axes")
            if motion.native.beat_zero_seconds + motion.end / motion.rate < self.end - 1e-9:
                raise ValueError("Sonic spectrum recording ends before the project excerpt")
            if motion.native.beat_zero_seconds + motion.first / motion.rate > self.start + 1e-9:
                raise ValueError("Sonic spectrum recording starts after the project excerpt")
            self.spectrum.append(motion)

    def _peaks(self, project, cfg, index):
        fields(
            cfg,
            {
                "name",
                "file",
                "axis",
                "threshold",
                "minimum_gap_seconds",
                "source_sha256",
                "source_offset_seconds",
            },
            "sonic peak axis",
        )
        name = text(cfg.get("name"), "Sonic peak name", 32)
        if name in self.names:
            raise ValueError("Sonic peak names must be unique")
        ref = _ref(project, cfg["file"])
        native, dims, _, meta = _recording(ref["path"], ref["sha256"])
        provenance = _axes(meta)
        axis = text(cfg.get("axis"), "Sonic peak recording axis", 128)
        row = provenance.get(axis, {})
        digest = cfg.get("source_sha256", self.master)
        if (
            not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or axis not in dims
            or row.get("source_sha256") != digest
            or row.get("output_scale") != "bipolar"
            or row.get("mode") not in ("peak", "average", "moving-average", "fourier")
        ):
            raise ValueError(
                "Sonic peak axis must be bipolar and match the pinned master or explicit stem SHA-256"
            )
        offset = number(
            cfg.get("source_offset_seconds", 0), "Sonic peak time offset", minimum=-30, maximum=30
        )
        threshold = number(cfg.get("threshold", 0.22), "Sonic peak threshold", minimum=0.001, maximum=1)
        gap = number(cfg.get("minimum_gap_seconds", 0.025), "Sonic peak gap", minimum=0, maximum=2)
        rate = native.bpm / 60 * 64
        zero = native.beat_zero_seconds + offset
        source_first = native.start_pip
        source_end = source_first + native.sample_count
        if zero + source_first / rate > self.start + 1e-9 or zero + source_end / rate < self.end - 1e-9:
            raise ValueError("Sonic peak axis does not cover the project excerpt after its source offset")
        lo = max(source_first, math.floor((self.start - zero) * rate) - 1)
        hi = min(source_end, math.ceil((self.end - zero) * rate) + 1)
        if hi - lo > MAX_SCAN_PIPS:
            raise ValueError("Sonic peak scan exceeds 262144 native samples; use a shorter excerpt")
        dim = dims.index(axis)
        events = []
        if row.get("silent_axis") is not True:
            levels = [max(0.0, min(1.0, (native.sample(pip)[dim] + 1) / 2)) for pip in range(lo, hi)]
            for i, strength in peak_samples(levels, threshold, math.ceil(gap * rate)):
                seconds = zero + (lo + i) / rate
                if self.start - 1e-9 <= seconds < self.end:
                    events.append((seconds, index, strength))
        return dict(
            name=name,
            file=ref,
            axis=axis,
            source_sha256=digest,
            source_offset_seconds=offset,
            native_pips_per_second=rate,
            peak_count=len(events),
        ), events

    def close(self):
        if self.isf is not None:
            self.isf.close()

    def _bands_at(self, now):
        bands = tuple(
            0.0 if all(motion.silent) else min(1.0, max(0.0, (motion.values(now)[1] + 1) / 2 * self.gain))
            for motion in self.spectrum
        )
        return bands or (0.0, 0.0, 0.0)

    def _mix_frame(self, ctx, hits):
        now = ctx.source_seconds
        if self.mode == "standing-wave-sand":
            return dict(pitches=self.mix_input.at(now, ctx.output_seconds))
        if self.mode == "stereo-silk":
            return self.mix_input.at(now)
        if self.mode == "stem-weather-map":
            return self.mix_input.at(now, self.start, hits)
        return tide_state(self._bands_at, now, self.start, hits, self.tide_memory)

    def draw(self, image, ctx):
        now = ctx.source_seconds
        start = bisect_right(self.times, now - self.lifetime)
        stop = bisect_right(self.times, now + 1e-9)
        hits = self.events[max(start, stop - MAX_EVENTS_PER_FRAME) : stop]
        bands = self._bands_at(now)
        active = tuple((index, max(0.0, now - time), strength) for time, index, strength in hits)
        self.frame_report = dict(
            mode=self.mode,
            source_seconds=now,
            bands=bands,
            bounds=self.bounds,
            active_peaks=[
                dict(name=self.names[index], source_seconds=time, strength=strength, age_seconds=age)
                for (time, index, strength), (_, age, _) in zip(hits, active)
            ],
            omitted_peak_count=max(0, stop - start - MAX_EVENTS_PER_FRAME),
        )
        left, top, right, bottom = self.bounds
        canvas = Image.new("RGBA", (right - left, bottom - top))
        if self.show_effect is not None:
            plate = image.crop(self.bounds) if self.reads_backdrop else None
            self.frame_report["show_effect"] = self.show_effect.draw(
                canvas, ctx, bands, active, self.palette, self.seed, plate=plate,
            )
            if self.reads_backdrop:
                if self.opacity:
                    treatment = canvas if self.opacity == 1 else Image.blend(plate, canvas, self.opacity)
                    image.paste(treatment, (left, top))
                return self.bounds
        elif self.isf is not None:
            self.frame_report["isf_audio"] = self.isf.draw(canvas, ctx)
        elif self.echo is not None:
            self.frame_report["echo_map"] = self.echo.draw(canvas, now, self.palette)
        elif self.paint is not None:
            self.frame_report["motion_paint"] = self.paint.draw(canvas, now, self.palette)
        elif self.ink is not None:
            self.frame_report["living_ink"] = self.ink.draw(canvas, now, self.palette)
        elif self.scope is not None:
            self.frame_report["scope"] = self.scope.draw(canvas, ctx, self.palette)
        elif self.relight is not None:
            self.frame_report["relight"] = self.relight.draw(canvas, ctx, bands, active)
        elif self.club_lens is not None:
            self.frame_report["club_lens"] = self.club_lens.draw(canvas, ctx, bands, self.palette)
        elif self.circuit is not None:
            self.frame_report["circuit"] = self.circuit.draw(canvas, ctx, bands, self.palette)
        elif self.shutters is not None:
            self.frame_report["shutters"] = self.shutters.draw(canvas, ctx, bands, active, self.palette)
        elif self.emblem is not None:
            self.frame_report["emblem"] = self.emblem.draw(canvas, ctx, bands, active, self.palette)
        elif self.fingerprint is not None:
            self.frame_report["fingerprint"] = self.fingerprint.draw(canvas, now, self.palette)
        elif self.phase_compass is not None:
            self.frame_report["phase_compass"] = self.phase_compass.draw(canvas, now, self.palette)
        elif self.energy_map is not None:
            self.frame_report["energy_map"] = self.energy_map.draw(canvas, now, bands, self.palette)
        elif self.conversation is not None:
            self.frame_report["conversation"] = self.conversation.draw(canvas, now, self.palette)
        elif self.mode in MIX_MODES:
            data = self._mix_frame(ctx, active)
            self.frame_report["mix"] = data
            if self.mode in ("standing-wave-sand", "stereo-silk"):
                from .sonic_mix_fields import draw_fields

                draw_fields(self.mode, canvas, now, self.palette, self.seed, data)
            else:
                from .sonic_mix_landscapes import draw_landscapes

                draw_landscapes(self.mode, canvas, now, self.palette, self.seed, data)
        elif self.mode in SPECTRAL_MODES:
            from .sonic_spectral_art import draw_spectral

            draw_spectral(self.mode, canvas, bands, active, now, self.palette, self.seed, self.lifetime)
        elif self.drop_timing is not None:
            from .sonic_fluid_impacts import draw_impacts, drop_has_landed

            begin = bisect_right(self.drop_times, now - self.lifetime)
            end = bisect_right(self.drop_times, now + 1e-9)
            drops = self.drops[max(begin, end - MAX_EVENTS_PER_FRAME) : end]
            drop_hits = tuple((drop.axis, max(0.0, now - drop.launch), drop.strength) for drop in drops)
            if self.mode == "droplet-crowns":
                draw_impacts(
                    self.mode,
                    canvas,
                    bands,
                    drop_hits,
                    now,
                    self.palette,
                    self.seed,
                    self.lifetime,
                    self.fluid,
                )
            else:
                from .sonic_droplet_art import draw_droplets

                draw_droplets(
                    self.mode,
                    canvas,
                    bands,
                    drop_hits,
                    now,
                    self.palette,
                    self.seed,
                    self.lifetime,
                    self.fluid,
                )
            falling, landed = [], []
            for drop, (_, age, _) in zip(drops, drop_hits):
                row = drop.report(self.drop_names, now, self.drop_timing.mode)
                stage = landed if drop_has_landed(age, self.fluid["drop_seconds"]) else falling
                stage.append(row)
            self.frame_report["fluid"] = dict(falling=falling, landed=landed)
            self.frame_report["omitted_drop_count"] = max(0, end - begin - MAX_EVENTS_PER_FRAME)
        elif self.mode == "ripple-pool":
            from .sonic_fluid_impacts import draw_impacts

            draw_impacts(
                self.mode, canvas, bands, active, now, self.palette, self.seed, self.lifetime, self.fluid
            )
            self.frame_report["fluid"] = dict(wave_impulses=len(active))
        elif self.mode in FLUID_FLOW:
            from .sonic_fluid_flow import draw_flow

            draw_flow(
                self.mode, canvas, bands, active, now, self.palette, self.seed, self.lifetime, self.fluid
            )
            self.frame_report["fluid"] = dict(pulses=len(active))
        else:
            from .sonic_transient_art import draw_transient

            draw_transient(
                self.mode,
                canvas,
                bands,
                active,
                now,
                self.palette,
                self.seed,
                self.lifetime,
                self.travel,
                self.rendezvous,
            )
        image.alpha_composite(alpha_scaled(canvas, self.opacity), (left, top))
        return self.bounds
