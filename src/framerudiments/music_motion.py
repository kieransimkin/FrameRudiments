"""Beat gestures and controls derived from source-clocked native recordings.

No beat detection, FFT, or audio resampling runs in these render-time adapters.
"""

from dataclasses import asdict
from functools import lru_cache
import math

from .io import fields, file_ref, number


class BeatEnvelope:
    dimensions = ("pulse", "phase", "accent")

    def __init__(self, config, clock):
        fields(config, {"kind", "subdivision_beats", "phase_beats", "repeat_clock",
                        "accents", "swing", "attack", "hold", "release", "curve"}, "beat envelope")
        self.clock = clock
        self.step = number(config.get("subdivision_beats", 1), "beat subdivision", minimum=1/64, maximum=64)
        self.phase = number(config.get("phase_beats", 0), "beat phase", minimum=-4096, maximum=4096)
        self.scope = config.get("repeat_clock", "continuous")
        if self.scope not in ("source", "continuous"):
            raise ValueError("beat envelope repeat_clock is source or continuous")
        pattern = config.get("accents", [1])
        if not isinstance(pattern, list) or not 1 <= len(pattern) <= 64:
            raise ValueError("beat envelope requires 1..64 accent levels")
        self.accents = tuple(number(v, "beat accent", minimum=0, maximum=1) for v in pattern)
        self.swing = number(config.get("swing", 0), "beat swing", minimum=0, maximum=.49)
        shortest = self.step*(1-self.swing)
        self.attack = number(config.get("attack", 0), "beat attack", minimum=0, maximum=shortest)
        self.hold = number(config.get("hold", 0), "beat hold", minimum=0, maximum=shortest)
        self.release = number(config.get("release", shortest*.36), "beat release", minimum=0, maximum=shortest)
        if not 0 < self.attack+self.hold+self.release <= shortest+1e-12:
            raise ValueError("beat envelope duration must fit the shortest swung interval")
        self.curve = config.get("curve", "smoothstep")
        if self.curve not in ("linear", "smoothstep"):
            raise ValueError("beat envelope curve must be linear or smoothstep")
        self.files = []
        self.evidence = dict(clock=self.scope, subdivision=self.step, phase=self.phase, accents=self.accents,
                             swing=self.swing, attack=self.attack, hold=self.hold, release=self.release,
                             curve=self.curve, dimensions=self.dimensions)

    def values(self, source_seconds, continuous_beat):
        beat = self.clock.beat_at(source_seconds) if self.scope == "source" or continuous_beat is None else (
            continuous_beat)
        position = (beat-self.phase)/self.step
        step = math.floor(position+1e-10)
        if step % 2 and position < step+self.swing-1e-10:
            step -= 1
        age = max(0, (position-step-(self.swing if step % 2 else 0))*self.step)
        interval = self.step*(1-self.swing if step % 2 else 1+self.swing)
        accent = self.accents[step % len(self.accents)]
        if age < self.attack:
            level = age/self.attack
        elif age < self.attack+self.hold:
            level = 1.
        elif self.release:
            level = max(0., 1-(age-self.attack-self.hold)/self.release)
        else:
            level = 0.
        if self.curve == "smoothstep":
            level = level*level*(3-2*level)
        return 2*accent*level-1, 2*min(1, age/interval)-1, 2*accent-1


@lru_cache(maxsize=4)
def _recording(path, digest):
    from dancerudiments_authoring.recording import load_recording
    recording = load_recording(path)
    return recording.to_native(), recording.dimensions, asdict(recording.clock), recording.provenance


class AnalysisMotion:
    """Reduce and shape a pinned native StemLab recording on its own timebase."""

    dimensions = ("value", "level", "rise")

    def __init__(self, config, base):
        fields(config, {"kind", "file", "axes", "frequency_hz", "reducer", "response", "outside",
                        "source_sha256", "gain", "threshold", "rise_seconds", "hold_seconds",
                        "release_seconds", "interpolate", "source_offset_seconds"}, "analysis motion")
        ref = file_ref(config["file"], base)
        self.native, dims, clock, metadata = _recording(ref["path"], ref["sha256"])
        self.offset = number(config.get("source_offset_seconds", 0), "analysis source offset",
                             minimum=-30, maximum=30)
        self._level = lru_cache(maxsize=512)(self._reduce_pip)
        self.interpolate = config.get("interpolate", True)
        if type(self.interpolate) is not bool:
            raise ValueError("analysis motion interpolate must be boolean")
        rows = metadata.get("axes", []) if isinstance(metadata, dict) else []
        evidence = {row["name"]: row for row in rows if isinstance(row, dict) and isinstance(row.get("name"), str)}
        axes = config.get("axes")
        hz = config.get("frequency_hz")
        if hz is not None and axes is not None:
            raise ValueError("analysis motion accepts axes or an Hz range, not both")
        if hz is not None:
            if not isinstance(hz, list) or len(hz) != 2:
                raise ValueError("analysis frequency_hz needs [low, high]")
            lo = number(hz[0], "frequency low", minimum=0, maximum=384000)
            hi = number(hz[1], "frequency high", minimum=lo, maximum=384000)
            if hi <= lo:
                raise ValueError("analysis frequency_hz must be increasing")
            axes, weights = [], []
            for axis in dims:
                ev = evidence.get(axis, {})
                a, b = ev.get("frequency_low_hz"), ev.get("frequency_high_hz")
                if type(a) not in (int, float) or type(b) not in (int, float) or not 0 <= a < b <= 384000:
                    continue
                weight = min(b, hi)-max(a, lo)
                if weight > 0:
                    axes.append(axis)
                    weights.append(weight)
            if not axes:
                raise ValueError("Requested Hz range has no covered StemLab bands")
        else:
            axes = list(dims) if axes is None else axes
            weights = [1.] * len(axes) if isinstance(axes, list) else []
        if (not isinstance(axes, list) or not 1 <= len(axes) <= 64
                or any(not isinstance(x, str) or x not in dims for x in axes)
                or len(set(axes)) != len(axes)):
            raise ValueError("analysis motion needs 1..64 distinct recording axes")
        if "source_sha256" in config:
            import re
            sha = config["source_sha256"]
            if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) or any(
                    evidence.get(x, {}).get("source_sha256") != sha for x in axes):
                raise ValueError("analysis recording axes do not match source_sha256")
        self.reducer = config.get("reducer", "mean")
        self.response = config.get("response", "level")
        self.outside = config.get("outside", "error")
        if self.reducer not in ("mean", "max", "rms", "balance", "centroid"):
            raise ValueError("unknown analysis reducer")
        if self.reducer in ("balance", "centroid") and len(axes) < 2:
            raise ValueError("analysis balance/centroid needs at least two axes")
        if self.response not in ("level", "rise", "pulse"):
            raise ValueError("analysis response is level, rise or pulse")
        if self.response != "level" and self.reducer in ("balance", "centroid"):
            raise ValueError("relative spectral controls do not support transient shaping")
        if self.outside not in ("error", "neutral", "quiet"):
            raise ValueError("analysis outside policy is error, neutral or quiet")
        self.gain = number(config.get("gain", 1), "analysis gain", minimum=0, maximum=32)
        self.threshold = number(config.get("threshold", 0), "analysis threshold", minimum=0, maximum=1)
        self.window = number(config.get("rise_seconds", .035), "analysis rise window", minimum=.001, maximum=1)
        self.hold = number(config.get("hold_seconds", .04), "analysis hold", minimum=0, maximum=1)
        self.release = number(config.get("release_seconds", .14), "analysis release", minimum=0, maximum=1)
        self.indices = [dims.index(x) for x in axes]
        self.weights = weights
        self.silent = [evidence.get(x, {}).get("silent_axis", False) is True for x in axes]
        self.rate = self.native.bpm/60*64
        # Excerpts preserve their original signed start pip.
        self.first = self.native.start_pip
        self.end = self.first+self.native.sample_count
        self.files = [ref]
        self.evidence = dict(file=ref, axes=axes, frequency_hz=hz, reducer=self.reducer, response=self.response,
                             source_seconds_clock=clock, source_offset_seconds=self.offset,
                             provenance=[evidence.get(x, {}) for x in axes], source_sha256=config.get("source_sha256"),
                             dimensions=self.dimensions)

    def _reduce_pip(self, pip):
        # Used by a causal lookback; no fabricated early transient before the first sample.
        row = self.native.sample(max(self.first, pip))
        if self.reducer == "mean":
            if all(self.silent):
                return 0.
            return sum((-1 if silent else row[i])*w for i,w,silent in
                       zip(self.indices,self.weights,self.silent))/sum(self.weights)
        amplitudes = [0 if mute else (row[i]+1)/2 for i,mute in zip(self.indices,self.silent)]
        if all(self.silent):
            return 0.
        if self.reducer == "max":
            return 2*max(amplitudes)-1
        if self.reducer == "rms":
            power = sum(x*x*w for x,w in zip(amplitudes,self.weights))
            return 2*math.sqrt(power/sum(self.weights))-1
        if self.reducer == "balance":
            cut = len(amplitudes)//2
            a, b = sum(amplitudes[:cut])/cut, sum(amplitudes[cut:])/(len(amplitudes)-cut)
            return (b-a)/(a+b) if a+b else 0.
        weighted = [a*w for a,w in zip(amplitudes,self.weights)]
        strength = sum(weighted)
        return 2*sum(i*a for i,a in enumerate(weighted))/((len(weighted)-1)*strength)-1 if strength else 0.

    def _sample(self, index, *, transient=False):
        pip = math.floor(index)
        frac = index-pip
        a = self._level(pip)
        return a + frac*(self._level(pip+1)-a) if self.interpolate and not transient and pip+1 < self.end else a

    def values(self, source_seconds, continuous_beat=None):
        index = (source_seconds-self.offset-self.native.beat_zero_seconds)*self.rate
        if abs(index-round(index)) < 1e-9:
            index = round(index)
        if not self.first <= index < self.end:
            if self.outside == "error":
                raise ValueError("Source time is outside the analysis recording")
            value = -1. if self.outside == "quiet" and self.reducer not in ("balance", "centroid") else 0.
            return value, value, -1.
        level = self._sample(index)
        current = self._sample(index, transient=True)
        delta = max(0, (current-self._sample(index-self.window*self.rate, transient=True))/2)
        rise = min(1, max(0, delta-self.threshold)*self.gain)
        if self.response == "level":
            return max(-1, min(1, level*self.gain)), level, 2*rise-1
        if self.response == "rise":
            return 2*rise-1, level, 2*rise-1
        # Evaluate recorded pips, not video frames. Use a bounded coarser stride
        # only above 480 pips/sec; ordinary tempo visits every recorded pip.
        best = rise
        stride = max(1, math.ceil(self.rate/480))
        oldest = max(self.first, math.ceil(index-(self.hold+self.release)*self.rate))
        for t in range(math.floor(index), oldest-1, -stride):
            age = (index-t)/self.rate
            decay = 1. if age <= self.hold else max(0, 1-(age-self.hold)/self.release) if self.release else 0.
            delta = (self._sample(t, transient=True)
                     - self._sample(t-self.window*self.rate, transient=True))/2
            best = max(best, min(1, max(0, delta-self.threshold)*self.gain)*decay)
        return 2*best-1, level, 2*rise-1
