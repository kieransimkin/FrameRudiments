"""Finite input readers and an offline stereo-only analysis interchange."""

import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path

from .io import fields, integer, number, read_json, sha256
from .motion import Motion
from .music_motion import AnalysisMotion, _recording
from .note_timeline import NoteTimeline
from .note_view_support import ids, text
from .spectrum import peak_indices, spectrum_bands

MIX_MODES = ("standing-wave-sand", "stereo-silk", "spectral-tides", "stem-weather-map")
MIX_FIELDS = {"pitch_analysis", "pitch_midi", "stereo", "tides", "weather_tracks", "weather_history_seconds"}
STEREO_SCHEMA = "framerudiments.stereo-image.v1"
MAX_STEREO_SAMPLES = 120_000
MAX_STEREO_BYTES = 12 * 1024 * 1024


def stereo_metrics(pcm):
    """Level and simultaneous mid/side energy of one stereo PCM window."""
    import numpy as np

    pcm = np.asarray(pcm, dtype=np.float64)
    if pcm.ndim != 2 or pcm.shape[1] != 2 or not len(pcm) or not np.isfinite(pcm).all():
        raise ValueError("Stereo analysis needs a nonempty finite two-channel PCM window")
    left, right = pcm.T
    a = float(np.mean(left * left))
    b = float(np.mean(right * right))
    cross = float(np.mean(left * right))
    energy = a + b
    if energy < 1e-20:
        return (0.0, 0.0, 0.0, 0.0)
    corr = cross / math.sqrt(a * b) if a > 0 and b > 0 else 0.0
    return (
        min(1.0, math.sqrt(a)),
        min(1.0, math.sqrt(b)),
        min(1.0, max(0.0, 0.5 - cross / energy)),
        min(1.0, max(-1.0, corr)),
    )


def write_stereo_recording(source, output, *, start_seconds, end_seconds, window_seconds=0.025):
    """Scan an excerpt offline, directly from the two original stereo channels."""
    import soundfile as sf

    source, output = Path(source), Path(output)
    first_time = number(start_seconds, "Stereo excerpt start", minimum=0)
    last_time = number(end_seconds, "Stereo excerpt end", minimum=first_time)
    interval = number(window_seconds, "Stereo window duration", minimum=0.005, maximum=0.25)
    digest = sha256(source)
    with sf.SoundFile(source) as pcm:
        if pcm.channels != 2:
            raise ValueError("Stereo Silk requires an actual two-channel source, not a mono downmix")
        sr = pcm.samplerate
        first, last = round(first_time * sr), round(last_time * sr)
        stride = max(1, round(interval * sr))
        if first >= last or last > pcm.frames or math.ceil((last - first) / stride) + 1 > MAX_STEREO_SAMPLES:
            raise ValueError(
                "Stereo excerpt is empty, beyond the source, or exceeds the analysis window budget"
            )
        pcm.seek(first)
        rows = []
        for index in range(first, last, stride):
            count = min(stride, last - index)
            window = pcm.read(count, dtype="float64", always_2d=True)
            if len(window) != count:
                raise ValueError("Stereo source changed while decoding the excerpt")
            rows.append((index / sr, *stereo_metrics(window)))
        rows.append((last / sr, *rows[-1][1:]))
    if sha256(source) != digest:
        raise ValueError("Stereo source changed during analysis")
    body = (
        json.dumps(
            dict(schema=STEREO_SCHEMA, source_sha256=digest, sample_rate=sr, channels=2, samples=rows),
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    )
    if len(body.encode()) > MAX_STEREO_BYTES:
        raise ValueError("Stereo recording exceeds 12 MiB; export a shorter excerpt")
    with output.open("x", encoding="utf-8") as stream:
        stream.write(body)
    return dict(path=str(output), sha256=sha256(output))


class StereoRecording:
    def __init__(self, project, cfg):
        fields(cfg, {"file", "gain"}, "Stereo Silk")
        ref = project.ref(cfg["file"])
        if ref["bytes"] > MAX_STEREO_BYTES:
            raise ValueError("Stereo recording exceeds its byte budget")
        doc = read_json(ref["path"])
        fields(doc, {"schema", "source_sha256", "sample_rate", "channels", "samples"}, "stereo recording")
        if (
            doc.get("schema") != STEREO_SCHEMA
            or doc.get("source_sha256") != project.audio_ref["sha256"]
            or doc.get("sample_rate") != project.sample_rate
            or type(doc.get("channels")) is not int
            or doc["channels"] != 2
        ):
            raise ValueError(
                "Stereo recording must match the pinned master hash, sample rate and stereo format"
            )
        self.gain = number(cfg.get("gain", 3), "Stereo display gain", minimum=0.01, maximum=16)
        rows = doc.get("samples")
        if not isinstance(rows, list) or not 2 <= len(rows) <= MAX_STEREO_SAMPLES:
            raise ValueError("Stereo recording needs an ordered, bounded sample list")
        self.times, self.rows = [], []
        for row in rows:
            if not isinstance(row, list) or len(row) != 5:
                raise ValueError(
                    "Stereo sample needs seconds, left RMS, right RMS, side fraction and correlation"
                )
            at = number(row[0], "Stereo sample time", minimum=0)
            if self.times and at <= self.times[-1]:
                raise ValueError("Stereo sample times must increase")
            self.times.append(at)
            self.rows.append(
                tuple(
                    number(v, "Stereo sample value", minimum=-1 if i == 3 else 0, maximum=1)
                    for i, v in enumerate(row[1:])
                )
            )
        if (
            self.times[0] > project.start_sample / project.sample_rate
            or self.times[-1] < project.end_sample / project.sample_rate
        ):
            raise ValueError("Stereo recording does not cover the project excerpt")
        self.evidence = dict(
            file=ref, samples=len(rows), units="per-channel RMS, normalized side energy, signed correlation"
        )

    def at(self, now):
        i = min(len(self.times) - 2, max(0, bisect_right(self.times, now) - 1))
        fraction = min(1, max(0, (now - self.times[i]) / (self.times[i + 1] - self.times[i])))
        left, right, width, correlation = (
            a + (b - a) * fraction for a, b in zip(self.rows[i], self.rows[i + 1])
        )
        balance = (right - left) / (left + right) if left + right > 0 else 0.0
        return dict(
            left=min(1, left * self.gain),
            right=min(1, right * self.gain),
            width=width,
            balance=balance,
            correlation=correlation,
        )


class PitchInputs:
    def __init__(self, project, cfg):
        has_midi = "pitch_midi" in cfg
        if has_midi == ("pitch_analysis" in cfg):
            raise ValueError("Standing-Wave Sand needs one of pitch_midi or pitch_analysis")
        self.timeline = self.motion = None
        if has_midi:
            options = cfg["pitch_midi"]
            fields(options, {"file", "tracks", "channels", "max_pitches"}, "Sand MIDI")
            self.timeline = NoteTimeline.load(project, options["file"])
            self.tracks = ids(options.get("tracks", list(range(128))), "Sand tracks")
            self.channels = ids(options.get("channels", list(range(1, 17))), "Sand channels", low=1, high=16)
            self.evidence = dict(kind="sounding MIDI keys", timeline=self.timeline.evidence)
        else:
            options = cfg["pitch_analysis"]
            fields(
                options, {"file", "axes", "max_pitches", "floor_db", "min_contrast_db"}, "Sand pitch analysis"
            )
            ref = project.ref(options["file"])
            if ref["bytes"] > 64 * 1024 * 1024:
                raise ValueError("Sand recording exceeds its byte budget")
            self.motion = Motion(
                dict(kind="recording", file=options["file"], interpolate=True), project.base, project.clock
            )
            axes = options.get("axes")
            if (
                not isinstance(axes, list)
                or not 3 <= len(axes) <= 64
                or any(not isinstance(axis, str) or axis not in self.motion.value_dimensions for axis in axes)
                or len(set(axes)) != len(axes)
            ):
                raise ValueError("Sand needs 3..64 distinct allocated Fourier bands in frequency order")
            self.indices = tuple(self.motion.value_dimensions.index(axis) for axis in axes)
            self.bands = spectrum_bands(self.motion, self.indices)
            if self.bands[0].source_sha256 != project.audio_ref["sha256"]:
                raise ValueError("Sand Fourier bands must belong to the project master")
            native = self.motion.recording
            rate = native.bpm / 60 * 64
            total = native.start_pip + native.sample_count
            if (
                native.beat_zero_seconds + native.start_pip / rate
                > project.start_sample / project.sample_rate + 1e-9
                or native.beat_zero_seconds + total / rate < project.end_sample / project.sample_rate - 1e-9
            ):
                raise ValueError("Sand Fourier recording does not cover the project excerpt")
            self.floor = number(options.get("floor_db", -65), "Sand spectrum floor", minimum=-120, maximum=-1)
            self.contrast = number(
                options.get("min_contrast_db", 2), "Sand peak contrast", minimum=0, maximum=40
            )
            self.evidence = dict(
                kind="calibrated Fourier band maxima (not pitch transcription)", file=ref, axes=axes
            )
        self.limit = integer(options.get("max_pitches", 8), "Sand pitch count", minimum=1, maximum=12)

    def at(self, source_seconds, output_seconds):
        if self.timeline:
            keys = {}
            for note in self.timeline.window(output_seconds, output_seconds):
                if note.track in self.tracks and note.channel in self.channels:
                    keys[note.key] = max(keys.get(note.key, 0), note.velocity / 127)
            strong = sorted(keys.items(), key=lambda row: (-row[1], row[0]))[: self.limit]
            return tuple((440 * 2 ** ((key - 69) / 12), level) for key, level in sorted(strong))
        raw = self.motion.recording_values(source_seconds)
        amplitudes = [b.rms(raw[i]) for b, i in zip(self.bands, self.indices)]
        levels = [max(self.floor, 20 * math.log10(v)) if v > 0 else self.floor for v in amplitudes]
        indices = peak_indices(
            levels,
            floor=self.floor,
            threshold=self.floor,
            contrast=self.contrast,
            distance=1,
            count=self.limit,
        )
        return tuple(
            (
                math.sqrt(self.bands[i].low_hz * self.bands[i].high_hz)
                if self.bands[i].low_hz
                else self.bands[i].high_hz / 2,
                min(1.0, (levels[i] - self.floor) / -self.floor),
            )
            for i, _, _, _ in sorted(indices)
        )


class WeatherInputs:
    def __init__(self, project, config, peak_names):
        rows = config.get("weather_tracks")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 8:
            raise ValueError("Stem Weather Map needs 1..8 weather_tracks")
        self.span = number(
            config.get("weather_history_seconds", 2.5), "Weather history", minimum=0.25, maximum=8
        )
        self.tracks, self.names = [], []
        start, end = project.start_sample / project.sample_rate, project.end_sample / project.sample_rate
        for row in rows:
            fields(
                row,
                {"name", "role", "file", "axis", "source_sha256", "source_offset_seconds", "gain"},
                "weather track",
            )
            name = text(row.get("name"), "Weather track name", 32)
            role = row.get("role", "other")
            if name in self.names or role not in ("bass", "vocal", "drums", "other"):
                raise ValueError("Weather tracks need unique names and a bass, vocal, drums or other role")
            ref = project.ref(row["file"])
            if ref["bytes"] > 64 * 1024 * 1024:
                raise ValueError("Weather recording exceeds its byte budget")
            _, _, _, provenance = _recording(ref["path"], ref["sha256"])
            if not isinstance(provenance, dict) or provenance.get("producer") != "StemLab":
                raise ValueError("Weather tracks need StemLab recording provenance")
            motion = AnalysisMotion(
                dict(
                    kind="analysis",
                    file=row["file"],
                    axes=[row.get("axis")],
                    source_sha256=row.get("source_sha256", project.audio_ref["sha256"]),
                    source_offset_seconds=row.get("source_offset_seconds", 0),
                    outside="quiet",
                ),
                project.base,
            )
            metadata = motion.evidence["provenance"][0]
            if metadata.get("output_scale") != "bipolar" or metadata.get("mode") not in (
                "peak",
                "average",
                "moving-average",
                "fourier",
            ):
                raise ValueError("Weather needs rectified bipolar StemLab analysis axes")
            zero = motion.native.beat_zero_seconds + motion.offset
            if (
                zero + motion.first / motion.rate > start + 1e-9
                or zero + motion.end / motion.rate < end - 1e-9
            ):
                raise ValueError("Weather recording does not cover the project excerpt")
            gain = number(row.get("gain", 1), "Weather display gain", minimum=0.01, maximum=8)
            self.tracks.append((role, motion, gain))
            self.names.append(name)
        self.peak_map = {i: self.names.index(name) for i, name in enumerate(peak_names) if name in self.names}
        if len(self.peak_map) != len(peak_names):
            raise ValueError("Weather peak names must match the weather track they accent")
        self.evidence = dict(
            tracks=[
                dict(name=name, role=role, analysis=motion.evidence, gain=gain)
                for name, (role, motion, gain) in zip(self.names, self.tracks)
            ],
            history_seconds=self.span,
        )

    def at(self, source_seconds, start, hits):
        times = [source_seconds - self.span * (23 - i) / 23 for i in range(24)]
        return dict(
            tracks=tuple(
                (
                    role,
                    tuple(
                        0.0
                        if all(motion.silent) or now < start
                        else min(1.0, max(0.0, (motion.values(now)[1] + 1) * 0.5 * gain))
                        for now in times
                    ),
                )
                for role, motion, gain in self.tracks
            ),
            hits=tuple((self.peak_map[i], age, strength) for i, age, strength in hits),
        )


def tide_state(bands_at, now, start, peaks, memory):
    bands = bands_at(now)
    low, _, high = bands
    historical = max(
        (
            bands_at(now - age)[0] * math.exp(-age / memory)
            for j in range(1, 13)
            if now - (age := memory * j / 12) >= start
        ),
        default=0.0,
    )
    foam = min(
        1.0,
        0.65 * high
        + 0.5 * max((strength * math.exp(-age / 0.16) for _, age, strength in peaks), default=0.0),
    )
    return dict(bands=bands, swell=low, backwash=max(0.0, historical - low), foam=foam)


def cli():
    parser = argparse.ArgumentParser(description="Write a source-pinned stereo image analysis excerpt.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start-seconds", type=float, required=True)
    parser.add_argument("--end-seconds", type=float, required=True)
    parser.add_argument("--window-seconds", type=float, default=0.025)
    args = parser.parse_args()
    pin = write_stereo_recording(
        args.source,
        args.output,
        start_seconds=args.start_seconds,
        end_seconds=args.end_seconds,
        window_seconds=args.window_seconds,
    )
    print(json.dumps(pin))


if __name__ == "__main__":
    cli()
