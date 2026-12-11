"""Source-clocked phosphor traces from the actual paired waveform samples."""

from hashlib import sha256 as hash_bytes
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import soundfile as sf

from .io import fields, integer, number, sha256

MODES = ("stereo", "mono-fold", "mid-side")
MAX_BYTES = 128 * 1024 * 1024
MAX_RASTER = 1024


def source_pcm(project):
    """Share one validated, immutable stereo decode between scopes on this project."""
    ref = project.audio_ref
    start, end, rate = project.start_sample, project.end_sample, project.sample_rate
    if rate > 192_000 or (end - start) * 8 > MAX_BYTES:
        raise ValueError("Phosphor Scope requires <=192 kHz and at most 128 MiB of decoded excerpt")
    key = ref["sha256"], start, end, rate
    cached = getattr(project, "_phosphor_pcm", None)
    if cached is not None and cached[0] == key:
        return cached[1:]
    try:
        with sf.SoundFile(ref["path"]) as source:
            if source.channels != 2 or source.samplerate != rate:
                raise ValueError(
                    "Phosphor Scope requires genuine two-channel audio at the configured sample rate"
                )
            if end > source.frames:
                raise ValueError("Phosphor Scope excerpt exceeds the source sample extent")
            if source.seek(start) != start:
                raise ValueError("Phosphor Scope decoder could not seek to the requested sample")
            pcm = source.read(end - start, dtype="float32", always_2d=True)
    except sf.LibsndfileError as exc:
        raise ValueError("Phosphor Scope needs source audio decodable by libsndfile") from exc
    if len(pcm) != end - start or not np.isfinite(pcm).all():
        raise ValueError("Phosphor Scope decoded incomplete or non-finite audio")
    if sha256(ref["path"]) != ref["sha256"]:
        raise ValueError("Phosphor Scope source changed during decode")
    digest = hash_bytes(pcm.astype("<f4", copy=False)).hexdigest()
    pcm.flags.writeable = False
    project._phosphor_pcm = key, pcm, digest
    return pcm, digest


def coordinates(pcm, mode):
    left, right = pcm.T
    if mode == "stereo":
        return pcm
    mid = left * 0.5 + right * 0.5
    if mode == "mono-fold":
        return np.column_stack((mid, mid))
    if mode == "mid-side":
        return np.column_stack((mid, left * 0.5 - right * 0.5))
    raise ValueError("Unknown Phosphor Scope channel mode")


class PhosphorScope:
    def __init__(self, project, config):
        fields(config, {"channels", "window_ms", "persistence_ms", "gain", "trace_width", "grid"}, "scope")
        self.mode = config.get("channels", "stereo")
        if self.mode not in MODES:
            raise ValueError("Scope channels must be stereo, mono-fold or mid-side")
        self.rate = project.sample_rate
        window = number(config.get("window_ms", 24), "Scope window_ms", minimum=5, maximum=40)
        persistence = number(
            config.get("persistence_ms", 105), "Scope persistence_ms", minimum=0, maximum=240
        )
        self.window = max(1, round(window * self.rate / 1000))
        self.tail = round(persistence * self.rate / 1000)
        self.gain = number(config.get("gain", 1.45), "Scope gain", minimum=0.125, maximum=12)
        self.width = integer(config.get("trace_width", 2), "Scope trace_width", minimum=1, maximum=8)
        self.grid = config.get("grid", True)
        if type(self.grid) is not bool:
            raise ValueError("Scope grid must be a boolean")
        self.start = project.start_sample
        self.pcm, digest = source_pcm(project)
        self.evidence = dict(
            source_sha256=project.audio_ref["sha256"],
            decoded_pcm_sha256=digest,
            decoded_format="interleaved stereo float32 little endian",
            sample_rate=self.rate,
            first_source_sample=self.start,
            end_source_sample_exclusive=project.end_sample,
            channels=self.mode,
            active_window_samples=self.window,
            persistence_samples=self.tail,
            clock="causal source samples, resets with excerpt repeats; unaffected by output fade",
        )

    def spans(self, now):
        # Tolerate float rounding at exact sample boundaries (sub-nanosecond).
        end = max(0, min(len(self.pcm), math.floor(now * self.rate + 1e-7) - self.start))
        first = max(0, end - self.window)
        earliest = max(0, first - self.tail)
        for lo in range(earliest, first, self.window):
            hi = min(first, lo + self.window)
            age = first - (lo + hi) / 2
            yield lo, hi, 0.5 ** (age / max(1, self.tail * 0.31)) * 0.67
        yield first, end, 1.0

    def draw(self, canvas, ctx, palette):
        side = max(1, min(MAX_RASTER, *canvas.size))
        rim = max(0, (side - 1) * 0.09)
        center = (side - 1) / 2
        scale = center - rim
        trace = Image.new("L", (side, side))
        pen = ImageDraw.Draw(trace)
        clipped = 0
        for lo, hi, weight in self.spans(ctx.source_seconds):
            pairs = coordinates(self.pcm[lo:hi], self.mode) * self.gain
            if len(pairs) < 2 or not np.any(pairs):
                continue
            clipped += int(np.count_nonzero(np.any(np.abs(pairs) > 1, axis=1)))
            np.clip(pairs, -1, 1, out=pairs)
            pairs *= (scale, -scale)
            pairs += center
            pen.line([tuple(pair) for pair in pairs], fill=round(weight * 255), width=self.width)
        board = Image.new("RGBA", trace.size)
        if self.grid:
            guide = ImageDraw.Draw(board)
            guide.rounded_rectangle(
                (rim, rim, side - 1 - rim, side - 1 - rim),
                radius=round(side * 0.045),
                outline=(94, 137, 156, 100),
            )
            for i in range(1, 8):
                v = rim + (side - 1 - 2 * rim) * i / 8
                colour = (107, 155, 174, 62 if i == 4 else 25)
                guide.line((v, rim, v, side - 1 - rim), fill=colour)
                guide.line((rim, v, side - 1 - rim, v), fill=colour)
        for mask, colour in (
            (trace.filter(ImageFilter.GaussianBlur(max(1, side / 100))), palette[1]),
            (trace.filter(ImageFilter.GaussianBlur(max(0.5, side / 310))), palette[0]),
            (trace, palette[3]),
        ):
            ink = Image.new("RGBA", trace.size, colour)
            ink.putalpha(mask.point(lambda alpha: alpha * colour[3] // 255))
            board.alpha_composite(ink)
        display = min(canvas.size)
        if display != side:
            board = board.resize((display, display), Image.Resampling.LANCZOS)
        canvas.alpha_composite(board, ((canvas.width - display) // 2, (canvas.height - display) // 2))
        return dict(
            channels=self.mode,
            active_source_samples=[lo + self.start, hi + self.start],
            active_sample_count=hi - lo,
            clipped_sample_pairs=clipped,
        )
