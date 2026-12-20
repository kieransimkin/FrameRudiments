"""Offline temporal coherence benchmark for diffusion output; no model rerender."""

from pathlib import Path
import argparse
import json
import subprocess
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont


def srgb_to_linear(x):
    x = x.astype(np.float32) / 255
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(x):
    x = np.clip(x, 0, 1)
    return np.uint8(np.rint(255 * np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)))


def blur(x, s):
    return cv2.GaussianBlur(x, (0, 0), s)


def protect_mask(a):
    p = cv2.dilate(np.uint8(a > 127), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    feather = blur(p.astype(np.float32), 2.0)
    return np.maximum(feather, p)[..., None]


def locked(v, source, protect):
    out = np.uint8(np.rint(v.astype(np.float32) * (1 - protect) + source * protect))
    out[[0, -1]] = source[[0, -1]]
    return out


def adjacent(frames, roi):
    return np.mean(abs(np.diff(frames.astype(np.float32), axis=0))[:, roi], axis=(1, 2))


def jump_gains(s):
    j = np.r_[s[0], np.maximum(s[:-1], s[1:]), s[-1]]
    scale = max(4.0, np.median(s) * 0.55)
    return np.clip((j - 3) / scale, 0.05, 1)


def dissolve(v, gain):
    """Adaptive, symmetric five-tap linear-light dissolve; easy baseline."""
    n = len(v)
    padded = np.pad(v, ((2, 2), (0, 0), (0, 0), (0, 0)), mode="edge")
    average = sum(w * padded[i : i + n] for i, w in enumerate([1, 2, 3, 2, 1])) / 9.0
    return v + (average - v) * (0.95 * gain[:, None, None, None])


def gray(im):
    return cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)


def aligned(v, u, gain, protected):
    """Flow-align a five-frame window; bidirectional occlusion and color rejection."""
    points_y, points_x = np.indices(v.shape[1:3], dtype=np.float32)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setUseSpatialPropagation(True)
    greys = [blur(gray(p), 0.8) for p in u]
    accum = v.copy()
    weights = np.ones(v.shape[:3] + (1,), np.float32)
    support = []

    def remap(data, f):
        return cv2.remap(
            data,
            points_x + f[..., 0],
            points_y + f[..., 1],
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )

    for delta, decay in [(1, 1.0), (2, 0.52)]:
        for i in range(len(v) - delta):
            j = i + delta
            f = dis.calc(greys[i], greys[j], None)
            r = dis.calc(greys[j], greys[i], None)
            for a, b, x, y in [(i, j, f, r), (j, i, r, f)]:
                xy = points_x + x[..., 0]
                yy = points_y + x[..., 1]
                good = (xy >= 0) & (xy <= points_x.max()) & (yy >= 0) & (yy <= points_y.max())
                err = np.linalg.norm(x + remap(y, x), axis=-1)
                cycle = np.exp(-0.5 * (err / 1.65) ** 2)
                warped = remap(v[b], x)
                color = np.mean(abs(blur(warped, 2) - blur(v[a], 2)), axis=-1)
                reliable = blur(
                    np.float32(good) * (1 - protected[..., 0]) * np.clip((0.24 - color) / 0.15, 0, 1) * cycle,
                    1.3,
                )
                reliable *= good * (1 - remap(protected[..., 0], x))
                support.append(float(np.mean(reliable)))
                w = (1.2 * decay * gain[a] * reliable)[..., None]
                accum[a] += warped * w
                weights[a] += w
    return accum / weights, float(np.mean(support))


def solve_temporal(v, w, delta):
    """Vectorized independent tridiagonal least squares, with exact endpoints."""
    n = len(v)
    assert len(w) == n - 1 and delta.shape == v[1:].shape
    rhs = v.copy()
    rhs[:-1] -= w * delta
    rhs[1:] += w * delta
    diag = np.ones(v.shape[:3] + (1,), np.float32)
    diag[:-1] += w
    diag[1:] += w
    lo = np.zeros_like(diag)
    hi = np.zeros_like(diag)
    lo[1:] = -w
    hi[:-1] = -w
    # Replacing the endpoint rows with identity keeps the neighbors anchored.
    diag[0] = 1
    diag[-1] = 1
    hi[0] = 0
    lo[-1] = 0
    rhs[0] = v[0]
    rhs[-1] = v[-1]
    for i in range(1, n):
        m = lo[i] / diag[i - 1]
        diag[i] -= m * hi[i - 1]
        rhs[i] -= m * rhs[i - 1]
    out = np.empty_like(v)
    out[-1] = rhs[-1] / diag[-1]
    for i in range(n - 2, -1, -1):
        out[i] = (rhs[i] - hi[i] * out[i + 1]) / diag[i]
    return out


def multiband(v, guide, gain):
    """Guide-referenced temporal regularization: strongest on broad tones."""
    good_guide = np.stack([blur(im, 4.2) for im in guide])
    gd = np.diff(good_guide, axis=0)
    shape = np.stack([blur(np.mean(abs(x), axis=2), 1.6) for x in gd])
    strength = np.maximum(gain[:-1], gain[1:])[:, None, None]
    stable = np.exp(-6 * shape)
    w = (strength * (0.39 + 0.61 * stable))[..., None].astype(np.float32)
    low = np.stack([blur(im, 4.2) for im in v])
    broad = np.stack([blur(im, 1.45) for im in v])
    mid = broad - low
    high = v - broad
    low2 = solve_temporal(low, 7.0 * w, 0.54 * np.clip(gd, -0.14, 0.14))
    mid2 = solve_temporal(mid, 1.5 * w, np.zeros_like(mid[1:]))
    # Keep high-band edges from this frame, especially where the shape guide moves.
    h2 = solve_temporal(high, 0.20 * w, np.zeros_like(high[1:]))
    return low2 + mid2 + h2


def grad(frames):
    return np.stack([cv2.Laplacian(gray(f), cv2.CV_32F, ksize=1) for f in frames])


def metrics(x, original, roi, guides):
    a = adjacent(x, roi)
    edges = grad(x)
    raw_edges = grad(original)
    # Geometry preservation on strong edges of the animated guide, not just generic sharpness.
    ge = np.stack([cv2.Canny(gray(q), 75, 150) > 0 for q in guides])
    focus = ge & roi[None, ...]

    def recall(y):
        d = np.stack([cv2.dilate(cv2.Canny(gray(q), 60, 130), np.ones((5, 5), np.uint8)) > 0 for q in y])
        return np.count_nonzero(d & focus) / max(1, np.count_nonzero(focus))

    return dict(
        median_jump=round(float(np.median(a)), 3),
        p95_jump=round(float(np.percentile(a, 95)), 3),
        max_jump=round(float(a.max()), 3),
        sharpness_fraction=round(float(np.mean(abs(edges[:, roi])) / np.mean(abs(raw_edges[:, roi]))), 3),
        guide_edge_hits=round(recall(x), 3),
        mean_deviation=round(
            float(np.mean(abs(x.astype(np.float32) - original.astype(np.float32))[:, roi])), 3
        ),
    )


def compare(source, guides, mask):
    source = np.asarray(source, dtype=np.uint8)
    guides = np.asarray(guides, dtype=np.uint8)
    if len(source) < 3 or source.shape != guides.shape or source.ndim != 4 or source.shape[-1] != 3:
        raise ValueError("Source and guide must be matching RGB sequences of at least three frames")
    if mask.shape != source.shape[1:3]:
        raise ValueError("Expected a matte matching the frame size")
    protect = protect_mask(mask)
    roi = protect[..., 0] < 0.10
    if not np.any(roi):
        raise ValueError("No editable region")
    jumps = adjacent(source, roi)
    gain = jump_gains(jumps)
    v = srgb_to_linear(source)
    q = srgb_to_linear(guides)
    motion, reliable = aligned(v, source, gain, protect)
    outs = {
        "Raw": source,
        "Adaptive dissolve": locked(linear_to_srgb(dissolve(v, gain)), source, protect),
        "Motion-aligned": locked(linear_to_srgb(motion), source, protect),
        "Guide-aware multiband": locked(linear_to_srgb(multiband(v, q, gain)), source, protect),
    }
    report = {}
    for k, out in outs.items():
        assert np.array_equal(out[[0, -1]], source[[0, -1]])
        assert np.array_equal(out[:, protect[..., 0] == 1], source[:, protect[..., 0] == 1])
        report[k] = metrics(out, source, roi, guides)
    return outs, report, jumps, reliable


def selftest():
    rng = np.random.default_rng(2)
    x = np.full((9, 42, 58, 3), 120, dtype=np.uint8)
    x[1:-1] = np.clip(x[1:-1].astype(int) + rng.integers(-50, 51, (7, 42, 58, 3)), 0, 255)
    g = np.full_like(x, 120)
    m = np.zeros(x.shape[1:3], np.uint8)
    m[12:22, 16:26] = 255
    out, report, _, _ = compare(x, g, m)
    assert len(out) == 4 and all(report[k]["max_jump"] < report["Raw"]["max_jump"] for k in list(out)[1:])
    v = np.ones((5, 6, 7, 3), np.float32)
    assert np.allclose(solve_temporal(v, np.ones((4, 6, 7, 1), np.float32), np.zeros_like(v[1:])), v)
    assert all(np.array_equal(a[[0, -1]], x[[0, -1]]) for a in out.values())
    print("Synthetic temporal, endpoint, and foreground tests passed", flush=True)


def read_sequence(directory):
    names = sorted(Path(directory).glob("*.png"))
    if not names:
        raise ValueError(f"No PNGs in {directory}")
    return np.stack([np.asarray(Image.open(f).convert("RGB")) for f in names])


def run(parent, outdir):
    cv2.setNumThreads(3)
    selftest()
    doc = {}
    for sample in ("prompt", "seed"):
        if sample == "prompt":
            p = parent / "Animated-ControlNet"
            raw = read_sequence(p / "shape-frames")
            guides = read_sequence(p / "shape-guides")
        else:
            p = parent / "Seed-and-Prompt-Sweeps"
            raw = read_sequence(p / "structure")
            guides = np.tile(
                np.asarray(
                    Image.open(parent / "Mushroom-Layout-Guide.png")
                    .convert("RGB")
                    .resize((raw.shape[2], raw.shape[1]), Image.Resampling.LANCZOS)
                )[None, ...],
                (len(raw), 1, 1, 1),
            )
        alpha = np.asarray(
            Image.open(parent / "masks" / "0000.png")
            .convert("L")
            .resize((raw.shape[2], raw.shape[1]), Image.Resampling.NEAREST)
        )
        out, stats, jumps, reliable = compare(raw, guides, alpha)
        info = {
            "samples": len(raw),
            "methods": stats,
            "flow_mean_confidence": round(reliable, 3),
            "worst_raw_transition": int(np.argmax(jumps)) + 1,
            "foreground_and_endpoints": "pixel-identical before encoding",
        }
        print(sample, json.dumps(info), flush=True)
        doc[sample] = info
        encode(out, outdir, sample, info["worst_raw_transition"])
        (outdir / "metrics.json").write_text(json.dumps(doc, indent=2))


def movie_writer(path, w, h):
    return subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-r",
            "24",
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(path),
        ],
        stdin=subprocess.PIPE,
    )


def close_video(p, path):
    p.stdin.close()
    if p.wait():
        raise RuntimeError(f"Encode failed: {path}")
    subprocess.run(["ffmpeg", "-xerror", "-v", "error", "-i", str(path), "-f", "null", "NUL"], check=True)
    subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=width,height,nb_frames",
            "-of",
            "json",
            str(path),
        ],
        check=True,
    )


def font(n):
    return ImageFont.truetype("arial.ttf", n)


def encode(methods, d, kind, worst, label=None):
    names = list(methods)
    f = methods["Raw"]
    n, h, w, _ = f.shape
    width = w * 2 + 36
    height = (h + 32) * 2 + 52

    def panel(i, label):
        a = Image.new("RGB", (width, height), (19, 22, 30))
        draw = ImageDraw.Draw(a)
        draw.text((12, 8), label, font=font(19), fill=(235, 237, 245))
        for k, name in enumerate(names):
            x = 12 + (w + 12) * (k % 2)
            y = 39 + (h + 32) * (k // 2)
            draw.text((x, y), name, font=font(17), fill=(248, 194, 111) if k == 3 else (225, 228, 239))
            a.paste(Image.fromarray(methods[name][i]), (x, y + 24))
        draw.text(
            (12, height - 18),
            f"Sample {i + 1}/{n} | same foreground, direction and timing in all panels",
            font=font(13),
            fill=(185, 192, 210),
        )
        return a

    path = d / f"Squirrel-{kind.capitalize()}-Temporal-Smoothing-Comparison.mp4"
    p = movie_writer(path, width, height)
    title = label or (
        "Mushrooms to crystals | prompt and guide change"
        if kind == "prompt"
        else "Structure-seed sweep | 1842.000 to 1842.240, fixed prompt"
    )
    # Every panel displays exactly the same sample clock. Seed has 9 actual samples.
    order = [0] * 10 + [i for i in range(n) for _ in range(1 if kind == "prompt" else 5)] + [n - 1] * 14
    for i in order:
        p.stdin.write(panel(i, title).tobytes())
    close_video(p, path)
    qa = Image.new("RGB", (width, height * 2))
    for j, i in enumerate([max(0, worst - 1), worst]):
        qa.paste(panel(i, title), (0, j * height))
    qa.save(d / f"{kind}-jumps.jpg", quality=91)
    if kind == "prompt":
        for name, slug in [
            ("Adaptive dissolve", "Dissolve"),
            ("Motion-aligned", "Motion-Aligned"),
            ("Guide-aware multiband", "Guide-Aware"),
        ]:
            dest = d / f"Squirrel-{slug}.mp4"
            p = movie_writer(dest, w, h)
            for i in order:
                p.stdin.write(methods[name][i].tobytes())
            close_video(p, dest)


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    group = arg.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="Run the original squirrel fixture")
    group.add_argument(
        "--frames", type=Path, help="Directory of equally spaced, sorted RGB PNG frame samples"
    )
    arg.add_argument(
        "--guides",
        type=Path,
        help="Matching source guide PNGs, or one static guide PNG; defaults to frame 0 as a static reference",
    )
    arg.add_argument(
        "--protect", type=Path, help="Optional white-is-protected PNG matte in frame coordinates"
    )
    arg.add_argument("--label", default="Diffusion-output temporal smoothing")
    arg.add_argument(
        "--sample-mode",
        choices=("prompt", "seed"),
        default="prompt",
        help="At 24 fps hold one frame per prompt sample or five per sparse seed sample",
    )
    arg.add_argument("--output", type=Path, required=True)
    opt = arg.parse_args()
    opt.output.mkdir(parents=True, exist_ok=True)
    if opt.input:
        run(opt.input, opt.output)
    else:
        cv2.setNumThreads(3)
        selftest()
        raw = read_sequence(opt.frames)
        if opt.guides and opt.guides.is_dir():
            guides = read_sequence(opt.guides)
        else:
            g = np.asarray(Image.open(opt.guides).convert("RGB")) if opt.guides else raw[0]
            guides = np.repeat(g[None, ...], len(raw), axis=0)
        alpha = (
            np.asarray(Image.open(opt.protect).convert("L"))
            if opt.protect
            else np.zeros(raw.shape[1:3], np.uint8)
        )
        out, stats, jumps, reliable = compare(raw, guides, alpha)
        worst = int(np.argmax(jumps)) + 1
        encode(out, opt.output, opt.sample_mode, worst, label=opt.label)
        (opt.output / "metrics.json").write_text(
            json.dumps(
                {
                    "samples": len(raw),
                    "methods": stats,
                    "worst_raw_transition": worst,
                    "flow_mean_confidence": round(reliable, 3),
                },
                indent=2,
            )
        )
