"""Insert motion-morphed, authored or native AI Fill frames on a fixed sample clock."""

from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import argparse
import copy
import json
import subprocess
from itertools import chain
from tempfile import NamedTemporaryFile
import numpy as np
import cv2
from PIL import Image
from compare import linear_to_srgb, srgb_to_linear

SEEDS = ("ai_structure_seed", "ai_detail_seed")
CONTROLS = ("ai_prompt_mix", *SEEDS)


def rgb(path):
    with Image.open(path) as im:
        return np.array(im.convert("RGB"))


def gray(a):
    return cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)


def interpolate(a, b, t):
    return linear_to_srgb((1 - t) * srgb_to_linear(a) + t * srgb_to_linear(b))


def project(a, b, t, guide_a=None, guide_b=None):
    """Two-way inverse warp plus cycle and occlusion confidence, with RGB fallback."""
    if t <= 0:
        return a.copy()
    if t >= 1:
        return b.copy()
    ga = gray(a if guide_a is None else guide_a)
    gb = gray(b if guide_b is None else guide_b)
    if np.array_equal(ga, gb):
        # A fixed edge guide cannot track moving generated details. Use the output pair.
        ga = gray(a)
        gb = gray(b)
    h, w = ga.shape
    if min(h, w) < 16:
        return interpolate(a, b, t)
    y, x = np.indices((h, w), dtype=np.float32)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    shift, confidence = cv2.phaseCorrelate(ga.astype(np.float32), gb.astype(np.float32))
    along = confidence > 0.64 and np.linalg.norm(shift) < 0.46 * max(h, w) and np.linalg.norm(shift) > 1.2
    if along:
        dx, dy = shift
        moved = cv2.warpAffine(ga, np.float32([[1, 0, dx], [0, 1, dy]]), (w, h))
        improvement = float(np.mean(cv2.absdiff(moved, gb))) < 0.33 * float(np.mean(cv2.absdiff(ga, gb)))
    else:
        improvement = False
    if improvement:
        f = np.empty((h, w, 2), np.float32)
        f[:] = shift
        r = -f
    else:
        f = dis.calc(ga, gb, None)
        r = dis.calc(gb, ga, None)

    def sample(z, X, Y):
        return cv2.remap(z, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def side(src, u, v, amount):
        # Invert p + amount*flow(p) locally rather than using an unwarped vector.
        X = x.copy()
        Y = y.copy()
        for _ in range(3):
            step = sample(u, X, Y)
            X = x - amount * step[..., 0]
            Y = y - amount * step[..., 1]
        step = sample(u, X, Y)
        qx = X + step[..., 0]
        qy = Y + step[..., 1]
        cyc = np.linalg.norm(step + sample(v, qx, qy), axis=-1)
        covered = (
            (X >= 0)
            & (Y >= 0)
            & (X < w - 1)
            & (Y < h - 1)
            & (qx >= 0)
            & (qy >= 0)
            & (qx < w - 1)
            & (qy < h - 1)
        )
        return sample(srgb_to_linear(src), X, Y), covered * np.exp(-0.5 * (cyc / 1.75) ** 2)

    A, ca = side(a, f, r, t)
    B, cb = side(b, r, f, 1 - t)
    wa = ca[..., None] * (1 - t)
    wb = cb[..., None] * t
    denom = wa + wb
    warped = (wa * A + wb * B) / np.maximum(denom, 1e-6)
    # Resist creating an extra object across semantic changes that flow cannot explain.
    discrepancy = cv2.GaussianBlur(np.mean(np.abs(A - B), axis=-1), (0, 0), 1.4)
    trust = np.clip((0.22 - discrepancy) / 0.14, 0, 1)[..., None] * np.minimum(1, denom * 1.65)
    fallback = (1 - t) * srgb_to_linear(a) + t * srgb_to_linear(b)
    return linear_to_srgb(warped * trust + fallback * (1 - trust))


def parameters(a, b, t):
    answer = {}
    for k in CONTROLS:
        if k in a or k in b:
            if k not in a or k not in b:
                raise ValueError(f"{k} is required on both neighboring keyframes")
            # Avoid loss of integral anchor precision from binary floats.
            v = Fraction(str(a[k])) * (1 - t) + Fraction(str(b[k])) * t
            if k in SEEDS:
                if not 0 <= v < 2**63:
                    raise ValueError("Seed outside native range")
                if v.denominator != 1 and v >= 2**52:
                    raise ValueError("Fractional seeds need a base below 2**52")
            elif not 0 <= v <= 1:
                raise ValueError("Prompt mix outside 0..1")
            answer[k] = int(v) if v.denominator == 1 else float(v)
    return answer


class Native:
    def __init__(self, spec, asset_base, matte, fg):
        from framerudiments.effect_graph import EffectGraph

        self.spec = copy.deepcopy(spec)
        self.matte = matte
        self.fg = fg
        chosen = [n for n in self.spec["nodes"] if n["id"] == "fill" and n["type"] == "ai_redetail"]
        if len(chosen) != 1:
            raise ValueError("graph must include one ai_redetail node named fill")
        f = chosen[0]
        if self.spec.get("output") != "fill" or f.get("inputs") not in (["source"], ["source", "animal"]):
            raise ValueError("example expects fill as output and source, optionally animal, as inputs")
        f["ai_reference"] = "plate"
        f["ai_seed_fade_frames"] = 0
        # Each reconfigured guide must build a new plate. Non-consecutive frame IDs
        # below guarantee it without reloading the diffusion pipeline.
        f["ai_reset_frames"] = []
        f.get("ai_ramps", {}).pop("ai_prompt_mix", None)
        self.use_matte = "animal" in f["inputs"]
        if self.use_matte and matte is None:
            raise ValueError("graph expects a protect matte")
        self.g = EffectGraph(self.spec, asset_base=asset_base)
        self.i = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.g.close()

    def __call__(self, guide, controls):
        src = {"source": Image.fromarray(guide).convert("RGBA")}
        if self.use_matte:
            animal = Image.new("RGBA", src["source"].size, "white")
            animal.putalpha(Image.fromarray(self.matte))
            src["animal"] = animal
        self.i += 2
        context = SimpleNamespace(frame=self.i, source_seconds=0.0, output_seconds=0.0)
        self.g.render(src, parameter_values={("fill", k): v for k, v in controls.items()}, context=context)
        evidence = self.g.rastermoves_reports()["fill"]
        if evidence["history"] != "fresh" or evidence["model_calls"] < 1:
            raise RuntimeError("No fresh native diffusion render was reported")
        for k, v in controls.items():
            if evidence[k] != v:
                raise RuntimeError(f"Native control did not take effect: {k}")
        # Use full native plate, so an authored RGB guide cannot leak through the matte.
        return np.asarray(self.g.redetail_assets["fill"].plate[-1].convert("RGB"))


def restore(img, fg, matte):
    if matte is None:
        return img
    opacity = np.float32(matte) / 255
    opacity = np.maximum(opacity, cv2.GaussianBlur(opacity, (0, 0), 1.4))[..., None]
    return np.uint8(np.rint(img * (1 - opacity) + fg * opacity))


def distance(a, b, roi):
    return float(np.mean(np.abs(a[roi].astype(np.float32) - b[roi].astype(np.float32))))


def insert(
    a,
    b,
    steps,
    mode,
    left,
    right,
    exact_guides=None,
    generated=None,
    foreground=None,
    matte=None,
    min_gain=0.05,
    budget=3,
    threshold=10.0,
):
    """Return a regularly sampled interval, each original endpoint exactly retained."""
    if not 2 <= steps <= 16 or not 0 <= min_gain <= 1 or not 0 <= budget <= 15 or threshold < 0:
        raise ValueError("Invalid interpolation limits")
    if a.shape != b.shape or a.ndim != 3 or a.shape[-1] != 3:
        return _invalid()
    if matte is not None and (
        matte.shape != a.shape[:2] or foreground is None or foreground.shape != a.shape
    ):
        raise ValueError("Matte and fixed foreground must match the frame")
    exact_guides = exact_guides or {}
    if mode not in ("linear", "flow", "guide-flow", "diffusion", "adaptive-diffusion"):
        raise ValueError("Unknown interpolation mode")
    if mode in ("diffusion", "adaptive-diffusion") and generated is None:
        raise ValueError("A native renderer is required")
    roi = np.ones(a.shape[:2], bool) if matte is None else cv2.dilate(matte, np.ones((9, 9), np.uint8)) < 32
    if not np.any(roi):
        raise ValueError("No unprotected background.")
    anchors = {0: a, steps: b}
    reports = []

    def guide_at(n):
        # Give authored intermediate guide pixel geometry precedence over an estimate.
        if n in exact_guides:
            return exact_guides[n]
        if 0 in exact_guides and steps in exact_guides:
            return project(exact_guides[0], exact_guides[steps], n / steps)
        raise ValueError("Diffusion mode needs an exact guide or two endpoint guides")

    def fresh(n, lo, hi):
        v = generated(guide_at(n), parameters(left, right, Fraction(n, steps)))
        if v.shape != a.shape:
            raise ValueError("Native frame size differs from the endpoints")
        v = restore(v, foreground, matte)
        direct = distance(anchors[lo], anchors[hi], roi)
        peak = max(distance(anchors[lo], v, roi), distance(v, anchors[hi], roi))
        ok = mode == "diffusion" or (direct > 0 and peak <= direct * (1 - min_gain))
        reports.append(
            {
                "sample": n,
                "left": lo,
                "right": hi,
                "direct_jump": direct,
                "split_peak": peak,
                "accepted": ok,
                "source": "diffusion",
            }
        )
        if ok:
            anchors[n] = v
        return ok

    if mode == "diffusion":
        for n in range(1, steps):
            fresh(n, 0, steps)
    elif mode == "adaptive-diffusion":
        segments = [(0, steps)]
        for _ in range(budget):
            candidates = [
                (distance(anchors[lo], anchors[hi], roi), lo, hi) for lo, hi in segments if hi - lo >= 2
            ]
            if not candidates:
                break
            score, lo, hi = max(candidates)
            if score < threshold:
                break
            segments.remove((lo, hi))
            n = (lo + hi) // 2
            if fresh(n, lo, hi):
                segments.extend(((lo, n), (n, hi)))
    samples = []
    for n in range(steps + 1):
        if n in anchors:
            samples.append(anchors[n])
            continue
        lo = max(k for k in anchors if k < n)
        hi = min(k for k in anchors if k > n)
        t = (n - lo) / (hi - lo)
        if mode == "linear":
            v = interpolate(anchors[lo], anchors[hi], t)
        elif mode in ("guide-flow", "adaptive-diffusion") and 0 in exact_guides and steps in exact_guides:
            v = project(anchors[lo], anchors[hi], t, guide_at(lo), guide_at(hi))
        else:
            v = project(anchors[lo], anchors[hi], t)
        samples.append(restore(v, foreground, matte))
    return samples, reports


def _invalid():
    raise ValueError("Expected same-size RGB endpoint frames")


def movie(frames, fps, out):
    frames = iter(frames)
    first = next(frames)
    h, w = first.shape[:2]
    if w % 2 or h % 2:
        raise ValueError("MP4 output requires even dimensions")
    with NamedTemporaryFile(dir=out.parent, suffix=".mp4", delete=False) as tmp:
        staging = Path(tmp.name)
    try:
        with subprocess.Popen(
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
                str(fps),
                "-i",
                "pipe:0",
                "-c:v",
                "libx264",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(staging),
            ],
            stdin=subprocess.PIPE,
        ) as p:
            for im in chain((first,), frames):
                if im.shape != first.shape:
                    raise ValueError("Frame size changed")
                p.stdin.write(im.tobytes())
            p.stdin.close()
            if p.wait():
                raise RuntimeError("MP4 encode failed")
        subprocess.run(
            ["ffmpeg", "-xerror", "-v", "error", "-i", str(staging), "-f", "null", "NUL"], check=True
        )
        staging.replace(out)
    finally:
        staging.unlink(missing_ok=True)


def run(manifest, mode, steps, output, min_gain, budget, threshold):
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    base = manifest.parent
    keys = data["keys"]
    rate = data.get("fps", 24)
    if not 2 <= len(keys) <= 1000 or type(rate) is not int or not 1 <= rate <= 120:
        raise ValueError("Use 2..1000 evenly timed keys and an integer fps")
    if not 2 <= steps <= 16:
        raise ValueError("Use 2..16 subdivisions")
    if (len(keys) - 1) * steps > 4800:
        raise ValueError("Split long jobs into shots of no more than 4800 frames")
    matte = None
    foreground = None
    if "protect" in data:
        with Image.open(base / data["protect"]) as im:
            matte = np.array(im.convert("L"))
        foreground = rgb(base / data["foreground"]) if "foreground" in data else rgb(base / keys[0]["image"])
    from contextlib import nullcontext

    if mode in ("diffusion", "adaptive-diffusion"):
        graphpath = base / data["graph"]
        graph = json.loads(graphpath.read_text(encoding="utf-8-sig"))["effect_graph"]
        engine = Native(graph, graphpath.parent, matte, foreground)
    else:
        engine = nullcontext(None)
    evidence = []

    def render_stream(native):
        a = rgb(base / keys[0]["image"])
        for k, (key, nextkey) in enumerate(zip(keys[:-1], keys[1:])):
            b = rgb(base / nextkey["image"])
            g = {}
            for i, p in ((0, key), (steps, nextkey)):
                if "guide" in p:
                    g[i] = rgb(base / p["guide"])
            for sub, f in key.get("intermediate_guides", {}).items():
                p = Fraction(sub) * steps
                if p.denominator != 1 or not 0 < p < steps:
                    raise ValueError("Intermediate guide must land on the output sample grid")
                g[int(p)] = rgb(base / f)
            if any(v.shape != a.shape for v in g.values()):
                raise ValueError("Guide and frame dimensions differ")
            frames, reports = insert(
                a, b, steps, mode, key, nextkey, g, native, foreground, matte, min_gain, budget, threshold
            )
            if not np.array_equal(frames[0], a) or not np.array_equal(frames[-1], b):
                raise RuntimeError("Original endpoint modified")
            yield from frames[:-1]
            evidence.extend(dict(interval=k, **r) for r in reports)
            a = b
        yield a

    output.parent.mkdir(parents=True, exist_ok=True)
    with engine as native:
        movie(render_stream(native), rate * steps, output)
    count = (len(keys) - 1) * steps + 1
    output.with_suffix(".json").write_text(
        json.dumps({"mode": mode, "fps": rate * steps, "frames": count, "native_samples": evidence}, indent=2)
    )
    print(f"{count} frames at {rate * steps} fps; {len(evidence)} attempted native samples")


def selftest():
    y, x = np.indices((56, 80))
    a = np.zeros((56, 80, 3), np.uint8)
    b = a.copy()
    a[(x - 23) ** 2 + (y - 25) ** 2 < 9**2] = (250, 100, 18)
    b[(x - 50) ** 2 + (y - 25) ** 2 < 9**2] = (250, 100, 18)
    known = np.zeros_like(a)
    known[(x - 36) ** 2 + (y - 25) ** 2 < 9**2] = (250, 100, 18)
    m = np.zeros(a.shape[:2], np.uint8)
    m[35:49, 31:46] = 255
    fg = a.copy()
    fg[m == 255] = (25, 50, 210)
    for kind in ("linear", "flow", "guide-flow"):
        results, _ = insert(a, b, 4, kind, {}, {}, {0: a, 4: b}, foreground=fg, matte=m)
        assert len(results) == 5 and np.array_equal(results[0], a) and np.array_equal(results[-1], b)
        assert all(np.array_equal(c[m == 255], fg[m == 255]) for c in results[1:-1])
    g = project(a, b, 0.5)
    assert distance(g, known, np.ones(m.shape, bool)) < distance(
        interpolate(a, b, 0.5), known, np.ones(m.shape, bool)
    )
    left = np.zeros_like(a)
    r = np.full_like(a, 140)
    mid = np.full_like(a, 70)

    def fake(guide, controls):
        return mid

    result, report = insert(
        left,
        r,
        4,
        "adaptive-diffusion",
        {"ai_structure_seed": 1842},
        {"ai_structure_seed": 1842.24},
        {0: left, 4: r},
        fake,
        budget=1,
    )
    assert report[0]["accepted"] and np.array_equal(result[2], mid)
    _, report = insert(
        left, r, 4, "adaptive-diffusion", {}, {}, {0: left, 4: r}, lambda g, c: np.full_like(a, 220), budget=1
    )
    assert not report[0]["accepted"]
    assert parameters(
        {"ai_prompt_mix": 0, "ai_structure_seed": 1842},
        {"ai_prompt_mix": 1, "ai_structure_seed": 1842.24},
        Fraction(1, 2),
    ) == {"ai_prompt_mix": 0.5, "ai_structure_seed": 1842.12}
    print(
        "Motion midpoint, foreground lock, original endpoints, native accept/reject and seed precision verified"
    )


if __name__ == "__main__":
    cv2.setNumThreads(3)
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--self-test", action="store_true")
    arg.add_argument("--manifest", type=Path)
    arg.add_argument(
        "--mode",
        choices=["linear", "flow", "guide-flow", "diffusion", "adaptive-diffusion"],
        default="guide-flow",
    )
    arg.add_argument("--subdivisions", type=int, default=2)
    arg.add_argument(
        "--budget", type=int, default=3, help="Maximum native attempts per original interval (adaptive only)"
    )
    arg.add_argument(
        "--threshold",
        type=float,
        default=10.0,
        help="Minimum average RGB jump to try a native render (adaptive only)",
    )
    arg.add_argument(
        "--minimum-gain",
        type=float,
        default=0.05,
        help="Fractional peak reduction required to keep a generated sample",
    )
    arg.add_argument("--output", type=Path)
    args = arg.parse_args()
    if args.self_test:
        selftest()
    if args.manifest and args.output:
        run(
            args.manifest,
            args.mode,
            args.subdivisions,
            args.output,
            args.minimum_gain,
            args.budget,
            args.threshold,
        )
    elif not args.self_test:
        arg.error("Specify --manifest and --output, or --self-test")
