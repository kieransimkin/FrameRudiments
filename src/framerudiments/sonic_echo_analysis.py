"""Compile bounded, source-pinned similarity evidence offline with librosa."""

import argparse
from importlib.metadata import version
import json
from pathlib import Path

from .io import integer, number, sha256
from .preview_stream_profile import temporary_preflight
from .sonic_echo_map import MAX_WINDOWS, SCHEMA

MAX_SECONDS = 600
MAX_SOURCE_FRAMES = 32_000_000
ANALYSIS_RATE = 16000
FFT = 2048
HOP = 320


def boundaries(total, rate, duration, anchor):
    step = duration * rate
    start = (anchor % duration) * rate
    index = 0
    rows = [0]
    while True:
        boundary = round(start + index * step)
        if boundary >= total:
            break
        if boundary > rows[-1]:
            rows.append(boundary)
            if len(rows) > MAX_WINDOWS:
                raise ValueError("Echo analysis exceeds 640 windows; use longer windows")
        index += 1
    rows.append(total)
    if len(rows) < 3:
        raise ValueError("Echo analysis needs at least two source windows")
    return rows


def pool(np, matrix, times, bounds, source_rate, subdivisions):
    slices = []
    for a, b in zip(bounds, bounds[1:]):
        edges = np.linspace(a / source_rate, b / source_rate, subdivisions + 1)
        bins = np.searchsorted(times, edges, side="left")
        pieces = [
            matrix[:, lo:hi].mean(axis=1) if hi > lo else np.zeros(matrix.shape[0])
            for lo, hi in zip(bins, bins[1:])
        ]
        slices.append(np.concatenate(pieces))
    return np.asarray(slices, dtype=np.float32)


def links(features, live, min_gap, minimum, degree=3):
    """Rank by cosine similarity, then sparsify with an incident link cap."""
    import numpy as np

    strength = np.linalg.norm(features, axis=1, keepdims=True)
    norm = np.divide(features, strength, out=np.zeros_like(features), where=strength > 1e-8)
    distance = norm @ norm.T
    ids = np.flatnonzero(np.asarray(live, dtype=bool) & (strength[:, 0] > 1e-8))
    ranked = [
        (float(distance[a, b]), int(a), int(b))
        for a in ids
        for b in ids
        if b - a >= min_gap and distance[a, b] >= minimum
    ]
    uses, selected = [0] * len(features), []
    for score, a, b in sorted(ranked, key=lambda v: (-v[0], v[1], v[2])):
        if uses[a] >= degree or uses[b] >= degree:
            continue
        uses[a] += 1
        uses[b] += 1
        selected.append(dict(a=a, b=b, score=round(min(1, max(0, score)), 7)))
    return selected


def compile_echo(
    source, output, *, window_seconds=2.0, anchor_seconds=0, gap_windows=2, harmony_min=0.80, rhythm_min=0.67
):
    try:
        import librosa
        import numpy as np
        import soundfile as sf
    except ImportError as exc:
        raise ValueError("Install framerudiments[echo_analysis] to prepare Song Echo Map evidence") from exc
    source, output = Path(source), Path(output)
    if output.exists():
        raise FileExistsError(output)
    temporary_preflight(output.parent)
    duration = number(window_seconds, "Echo window seconds", minimum=1, maximum=12)
    anchor = number(anchor_seconds, "Echo anchor seconds", minimum=0, maximum=MAX_SECONDS)
    gap = integer(gap_windows, "Echo window gap", minimum=2, maximum=16)
    harmony_min = number(harmony_min, "Echo harmony threshold", minimum=0.1, maximum=1)
    rhythm_min = number(rhythm_min, "Echo rhythm threshold", minimum=0.1, maximum=1)
    info = sf.info(source)
    rate, total = info.samplerate, info.frames
    if (
        not 1 <= info.channels <= 2
        or rate > 192000
        or total > MAX_SOURCE_FRAMES
        or total > MAX_SECONDS * rate
        or total < rate
    ):
        raise ValueError("Echo preparation requires a bounded mono/stereo source of at most ten minutes")
    windows = boundaries(total, rate, duration, anchor)
    long_enough = np.diff(windows) >= duration * rate * 0.74
    digest = sha256(source)
    y, sr = librosa.load(source, sr=ANALYSIS_RATE, mono=True)
    if sha256(source) != digest or len(y) < sr or not np.isfinite(y).all():
        raise ValueError("Echo master changed, or invalid audio during preparation")
    stft = np.abs(librosa.stft(y, n_fft=FFT, hop_length=HOP))
    harmonic, percussive = librosa.decompose.hpss(stft, kernel_size=(17, 17), margin=(1.5, 1.5))
    chroma = librosa.feature.chroma_stft(S=harmonic**2, sr=sr, n_fft=FFT, hop_length=HOP, tuning=0)
    mel = librosa.feature.melspectrogram(S=percussive**2, sr=sr, n_fft=FFT, hop_length=HOP, n_mels=48)
    onsets = librosa.onset.onset_strength_multi(
        S=librosa.power_to_db(mel, ref=np.max),
        sr=sr,
        n_fft=FFT,
        hop_length=HOP,
        channels=[0, 12, 28, 48],
        aggregate=np.mean,
    )
    turns = {}
    for lane, matrix, cells, threshold, levels, floor in (
        ("harmony", chroma, 4, harmony_min, librosa.feature.rms(S=harmonic, frame_length=FFT), 0.007),
        ("rhythm", onsets, 16, rhythm_min, np.max(onsets, axis=0, keepdims=True), 0.06),
    ):
        times = librosa.times_like(matrix, sr=sr, hop_length=HOP)
        feats = pool(np, matrix, times, windows, rate, cells)
        envelope = pool(np, levels, times, windows, rate, 1)[:, 0]
        gate = max(1e-8, float(np.max(envelope)) * floor)
        turns[lane] = links(feats, (envelope >= gate) & long_enough, gap, threshold)
    method = dict(
        producer=f"FrameRudiments Song Echo compiler / librosa {version('librosa')}",
        window_policy=f"Absolute source samples; {duration:.9g} s windows, origin {anchor:.9g} s; short edge windows excluded",
        harmony="HPSS harmonic magnitude; 12 pitch-class chroma bins across four ordered subwindows; cosine similarity",
        rhythm="HPSS percussive magnitude; three Mel onset bands across 16 ordered subwindows; cosine similarity",
        minimum_gap_windows=gap,
        score_floor=dict(harmony=harmony_min, rhythm=rhythm_min),
    )
    with output.open("x", encoding="utf-8") as out:
        json.dump(
            dict(
                schema=SCHEMA,
                source_sha256=digest,
                sample_rate=rate,
                bounds_samples=windows,
                lanes=turns,
                method=method,
            ),
            out,
            indent=2,
            allow_nan=False,
        )
        out.write("\n")
    return output


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--window-seconds", type=float, default=2.0)
    parser.add_argument("--anchor-seconds", type=float, default=0.0)
    parser.add_argument("--gap-windows", type=int, default=2)
    parser.add_argument("--harmony-min", type=float, default=0.80)
    parser.add_argument("--rhythm-min", type=float, default=0.67)
    args = parser.parse_args()
    print(
        compile_echo(
            args.source,
            args.output,
            window_seconds=args.window_seconds,
            anchor_seconds=args.anchor_seconds,
            gap_windows=args.gap_windows,
            harmony_min=args.harmony_min,
            rhythm_min=args.rhythm_min,
        )
    )


if __name__ == "__main__":
    cli()
