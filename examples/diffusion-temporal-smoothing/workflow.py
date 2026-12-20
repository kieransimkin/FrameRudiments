"""Guide animation, native AI Fill, supersampling, and detail-safe finishing."""

from bisect import bisect_right
from fractions import Fraction
import argparse
from functools import lru_cache
import hashlib
import json
import shutil
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw
from compare import blur, solve_temporal
from interpolate import Native, distance, interpolate, movie, parameters, project, restore, rgb


def resize(a, size, method=Image.Resampling.LANCZOS):
    return np.array(Image.fromarray(a).resize(size, method))


def ycc(x):
    y = x[..., 0] * 0.2126 + x[..., 1] * 0.7152 + x[..., 2] * 0.0722
    return np.stack([y, x[..., 2] - y, x[..., 0] - y], axis=-1)


def rgb_from_ycc(x):
    y, cb, cr = (x[..., k] for k in range(3))
    return np.stack([y + cr, y - (0.0722 * cb + 0.2126 * cr) / 0.7152, y + cb], axis=-1)


def spatial(x, sigma):
    return np.stack([blur(y, sigma) for y in x])


def deflicker(frames, guides, matte=None):
    """Correct only a band-limited color/lighting signal; leave endpoints intact."""
    if frames.shape != guides.shape or frames.ndim != 4 or frames.shape[-1] != 3:
        raise ValueError("Guide and RGB sample shapes must match")
    if len(frames) < 3:
        return frames.copy()
    v = frames.astype(np.float32) / 255
    x = spatial(ycc(v), 2.55)
    g = spatial(ycc(guides.astype(np.float32) / 255), 2.6)
    gd = np.diff(g, axis=0)
    movement = spatial(np.mean(np.abs(gd), axis=-1), 1.6)
    weights = (0.28 + 0.72 * np.exp(-10 * movement))[..., None]
    lum = solve_temporal(x[..., :1], 25 * weights, np.clip(0.44 * gd[..., :1], -0.055, 0.055))
    chroma = solve_temporal(x[..., 1:], 38 * weights, np.clip(0.32 * gd[..., 1:], -0.04, 0.04))
    correction = spatial(rgb_from_ycc(np.concatenate((lum, chroma), axis=-1) - x), 1.05)
    if matte is not None:
        cover = matte.astype(np.float32) / 255
        correction *= 1 - np.maximum(cover, blur(cover, 1.4))[None, ..., None]
    headroom = np.where(correction >= 0, 1 - v, v)
    factor = np.clip(np.min(headroom / np.maximum(np.abs(correction), 1e-7), axis=-1), 0, 1)
    result = np.uint8(np.rint(255 * np.clip(v + correction * factor[..., None], 0, 1)))
    result[[0, -1]] = frames[[0, -1]]
    return result


def polygon_data(key):
    shapes = key.get("shapes", {})
    if not isinstance(shapes, dict):
        raise ValueError("shapes must be an object keyed by stable shape names")
    result = {}
    for name, obj in shapes.items():
        xy = np.asarray(obj["points"], np.float32)
        fill = np.asarray(obj["fill"], np.float32)
        if (
            xy.ndim != 2
            or xy.shape[1] != 2
            or not 3 <= len(xy) <= 256
            or fill.shape != (3,)
            or not np.isfinite(xy).all()
            or not np.isfinite(fill).all()
            or np.any((xy < 0) | (xy > 1))
            or np.any((fill < 0) | (fill > 255))
        ):
            raise ValueError(f"Invalid polygon {name!r}; use normalized points and RGB fill")
        result[name] = (xy, fill)
    return result


def draw_geometry(a, b, t, size, back):
    if set(a) != set(b) or any(a[k][0].shape != b[k][0].shape for k in a):
        raise ValueError("Shape names and vertex counts must match between adjacent keys")
    if not a:
        return back
    im = Image.fromarray(back)
    draw = ImageDraw.Draw(im)
    w, h = size
    for k in a:
        A, C = a[k]
        B, D = b[k]
        xy = A + (B - A) * t
        fill = C + (D - C) * t
        draw.polygon(
            [(round(float(x) * (w - 1)), round(float(y) * (h - 1))) for x, y in xy],
            fill=tuple(int(x) for x in np.rint(fill)),
        )
    return np.asarray(im)


def eased(t, kind):
    if kind == "linear":
        return t
    if kind == "smoothstep":
        return t * t * (3 - 2 * t)
    raise ValueError("Ease must be linear or smoothstep")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic_json(path, doc):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(path)


class Sequence:
    def __init__(self, path):
        self.path = path
        self.base = path.parent
        self.data = json.loads(path.read_text(encoding="utf-8-sig"))
        d = self.data
        self.size = tuple(d["output_size"])
        self.scale = d.get("scale", 2)
        self.sub = d.get("subdivisions", 2)
        self.fps = d.get("fps", 24)
        self.mode = d.get("intermediates", "adaptive")
        self.threshold = d.get("jump_threshold", 10.0)
        self.gain = d.get("minimum_gain", 0.05)
        self.budget = d.get("native_budget_per_interval", 1)
        self.hold = tuple(d.get(k, 0) for k in ("hold_start", "hold_end"))
        self.filter = d.get("deflicker", True)
        if (
            len(self.size) != 2
            or any(type(x) is not int or x < 16 or x % 2 for x in self.size)
            or type(self.scale) is not int
            or self.scale not in (1, 2)
            or type(self.sub) is not int
            or not 1 <= self.sub <= 8
            or type(self.fps) is not int
            or not 1 <= self.fps <= 60
            or self.fps * self.sub > 240
            or self.mode not in ("native", "adaptive", "guide-flow", "linear")
            or not 0 <= self.threshold <= 255
            or not 0 <= self.gain <= 1
            or type(self.budget) is not int
            or not 1 <= self.budget <= 7
            or any(type(n) is not int or not 0 <= n <= 600 for n in self.hold)
            or type(self.filter) is not bool
        ):
            raise ValueError("Invalid image size, timing, interpolation or deflicker settings")
        self.work = tuple(x * self.scale for x in self.size)
        if max(self.work) > 16384 or self.work[0] * self.work[1] > 33177600:
            raise ValueError("Requested canvas exceeds the 8K internal budget; use 1x or a smaller output")
        self.keys = d["keys"]
        self.times = [key["frame"] for key in self.keys]
        if (
            len(self.times) < 2
            or self.times[0] != 0
            or any(type(n) is not int for n in self.times)
            or any(a >= b for a, b in zip(self.times, self.times[1:]))
        ):
            raise ValueError("Use increasing integer key frames starting at zero")
        self.last = self.times[-1] * self.sub
        if self.last > 4800:
            raise ValueError("Split sequences longer than 4800 output samples into separate shots")
        self.graphpath = self.base / d["graph"]
        self.graph = json.loads(self.graphpath.read_text(encoding="utf-8-sig"))["effect_graph"]
        fill = [x for x in self.graph["nodes"] if x["id"] == "fill" and x["type"] == "ai_redetail"]
        if len(fill) != 1:
            raise ValueError("Expected one native AI Fill node named fill")
        # Physical guide and plate are already work-size. Never supersample twice.
        fill[0]["ai_supersample"] = 1
        self.plates = [resize(rgb(self.base / k["guide"]), self.work) for k in self.keys]
        self.shapes = [polygon_data(k) for k in self.keys]
        self.fg = self.mask = self.hi_mask = None
        if "protect" in d:
            if "foreground" not in d:
                raise ValueError("A protected matte must have a fixed foreground image")
            self.fg = resize(rgb(self.base / d["foreground"]), self.size)
            with Image.open(self.base / d["protect"]) as m:
                self.mask = resize(np.array(m.convert("L")), self.size, Image.Resampling.NEAREST)
            self.hi_mask = resize(self.mask, self.work, Image.Resampling.NEAREST)
        self.roi = (
            np.ones(self.size[::-1], bool)
            if self.mask is None
            else cv2.dilate(self.mask, np.ones((9, 9), np.uint8)) < 32
        )
        if not np.any(self.roi):
            raise ValueError("There is no editable background")
        self.overrides = {}
        for where, name in d.get("guides_at", {}).items():
            exact = Fraction(where) * self.sub
            if not 0 <= exact <= self.last or exact.denominator != 1:
                raise ValueError("Exact guide must land on the output timeline")
            self.overrides[int(exact)] = self.base / name
        hashes = [sha(x.tobytes()) for x in self.plates]
        hashes.extend(sha(x.tobytes()) for x in (self.fg, self.mask) if x is not None)
        hashes.extend(sha(v.read_bytes()) for _, v in sorted(self.overrides.items()))
        self.fingerprint = sha(
            json.dumps([d, self.graph, hashes, sha(Path(__file__).read_bytes())], sort_keys=True).encode()
        )

    def control_at(self, n):
        pos = Fraction(n, self.sub)
        i = min(len(self.times) - 2, bisect_right(self.times, pos) - 1)
        a, b = self.keys[i : i + 2]
        raw = (pos - self.times[i]) / (self.times[i + 1] - self.times[i])
        t = eased(raw, a.get("ease", "smoothstep"))
        return i, t, parameters(a, b, t)

    @lru_cache(maxsize=5)
    def guide(self, n):
        if n in self.overrides:
            return resize(rgb(self.overrides[n]), self.work)
        i, t, _ = self.control_at(n)
        a, b = self.plates[i : i + 2]
        # If authored shape layers are supplied, smooth explicit geometry
        # instead of inferring a crossfade from raster masks.
        backdrop = a if np.array_equal(a, b) else interpolate(a, b, float(t))
        return draw_geometry(self.shapes[i], self.shapes[i + 1], float(t), self.work, backdrop)

    def output_guide(self, n):
        return resize(self.guide(n), self.size)

    def guard(self, x):
        return restore(x, self.fg, self.mask)


def run(seq, output, native_factory=Native):
    output.mkdir(parents=True, exist_ok=True)
    cache = output / "native-samples"
    cache.mkdir(exist_ok=True)
    receipt = cache / "recipe.json"
    prior = json.loads(receipt.read_text()) if receipt.exists() else None
    if prior is not None and prior.get("fingerprint") != seq.fingerprint:
        raise ValueError("This output directory holds a different recipe; choose a fresh output directory")
    atomic_json(receipt, {"fingerprint": seq.fingerprint})
    ev = []
    fps = seq.fps * seq.sub
    samples = output / "output-samples"
    samples.mkdir(exist_ok=True)
    # Account for separate native and composite checkpoints before starting.
    outstanding = (seq.last + 1) + max(0, seq.last + 1 - len(list(cache.glob("*.png"))))
    if shutil.disk_usage(output).free < 250_000_000 + outstanding * 3 * seq.size[0] * seq.size[1]:
        raise ValueError("Not enough free space for checkpointed frames in the output directory")

    def sample_path(n):
        return samples / f"{n:06}.png"

    def save(n, im):
        if seq.mask is not None and not np.array_equal(im[seq.mask == 255], seq.fg[seq.mask == 255]):
            raise RuntimeError("Protected foreground RGB changed")
        Image.fromarray(im).save(sample_path(n))

    with native_factory(seq.graph, seq.graphpath.parent, seq.hi_mask, None) as native:

        def render(n):
            f = cache / f"{n:06}.png"
            if f.is_file():
                result = rgb(f)
                if result.shape != (*seq.size[::-1], 3):
                    raise ValueError(f"Invalid checkpoint {f.name}")
                return result
            v = native(seq.guide(n), seq.control_at(n)[2])
            if v.shape != (*seq.work[::-1], 3):
                raise RuntimeError("Unexpected native render size")
            result = seq.guard(resize(v, seq.size))
            temp = f.with_suffix(".tmp")
            Image.fromarray(result).save(temp, format="PNG")
            temp.replace(f)
            print(f"Native frame {n}/{seq.last} at {seq.work[0]}×{seq.work[1]}", flush=True)
            return result

        first = render(0)
        for left in range(0, seq.last, seq.sub):
            right = left + seq.sub
            anchors = {left: first, right: render(right)}
            first = anchors[right]

            def trial(n, lo, hi):
                base = distance(anchors[lo], anchors[hi], seq.roi)
                try:
                    v = render(n)
                except Exception as exc:
                    if seq.mode != "adaptive" or "safety checker flagged" not in str(exc):
                        raise
                    ev.append(dict(frame=n, accepted=False, reason="model-rejected"))
                    return False
                peak = max(distance(anchors[lo], v, seq.roi), distance(v, anchors[hi], seq.roi))
                good = seq.mode == "native" or (base > 0 and peak <= base * (1 - seq.gain))
                ev.append(dict(frame=n, accepted=good, direct_jump=base, split_peak=peak))
                if good:
                    anchors[n] = v
                return good

            if seq.mode == "native":
                for n in range(left + 1, right):
                    trial(n, left, right)
            elif seq.mode == "adaptive":
                pending = [(left, right)]
                for _ in range(seq.budget):
                    open_spans = [
                        (distance(anchors[a], anchors[b], seq.roi), a, b) for a, b in pending if b - a >= 2
                    ]
                    if not open_spans:
                        break
                    score, a, b = max(open_spans)
                    if score < seq.threshold:
                        break
                    pending.remove((a, b))
                    n = (a + b) // 2
                    if trial(n, a, b):
                        pending.extend(((a, n), (n, b)))
            for n in range(left, right):
                if n in anchors:
                    save(n, anchors[n])
                    continue
                a = max(x for x in anchors if x < n)
                b = min(x for x in anchors if x > n)
                t = (n - a) / (b - a)
                if seq.mode == "linear":
                    v = interpolate(anchors[a], anchors[b], t)
                else:
                    v = project(anchors[a], anchors[b], t, seq.output_guide(a), seq.output_guide(b))
                save(n, seq.guard(v))
        save(seq.last, first)

    def finished():
        if not seq.filter:
            for n in range(seq.last + 1):
                yield rgb(sample_path(n))
            return
        # Keep memory bounded and provide overlap so the temporal smoother
        # sees neighboring samples instead of resetting at each output block.
        cap = max(3, min(64, 30_000_000 // (seq.size[0] * seq.size[1])))
        margin = min(9, (cap - 1) // 3)
        stride = max(1, cap - 2 * margin)
        for start in range(0, seq.last + 1, stride):
            stop = min(seq.last + 1, start + stride)
            lo = max(0, start - margin)
            hi = min(seq.last + 1, stop + margin)
            raw = np.stack([rgb(sample_path(n)) for n in range(lo, hi)])
            guides = np.stack([seq.output_guide(n) for n in range(lo, hi)])
            filtered = deflicker(raw, guides, seq.mask)
            yield from filtered[start - lo : stop - lo]

    from itertools import chain, repeat

    movie(
        chain(
            repeat(rgb(sample_path(0)), seq.hold[0] * seq.sub),
            finished(),
            repeat(rgb(sample_path(seq.last)), seq.hold[1] * seq.sub),
        ),
        fps,
        output / "ai-fill-sequence.mp4",
    )
    atomic_json(
        output / "sequence-evidence.json",
        {
            "diffusion_size": seq.work,
            "output_size": seq.size,
            "fps": fps,
            "native_checkpoints": len(list(cache.glob("*.png"))),
            "subdivisions": seq.sub,
            "deflicker": seq.filter,
            "samples": seq.last + 1,
            "frames": seq.last + 1 + sum(seq.hold) * seq.sub,
            "intermediates": ev,
        },
    )


def selftest():
    bg = np.zeros((40, 64, 3), np.uint8)
    a = polygon_data(
        {"shapes": {"mark": {"points": [[0.1, 0.15], [0.3, 0.15], [0.25, 0.55]], "fill": [200, 40, 15]}}}
    )
    b = polygon_data(
        {"shapes": {"mark": {"points": [[0.5, 0.23], [0.76, 0.15], [0.58, 0.71]], "fill": [15, 40, 200]}}}
    )
    q = draw_geometry(a, b, 0.5, (64, 40), bg)
    assert q[11, 24].any()
    assert eased(Fraction(1, 4), "smoothstep") == Fraction(5, 32)
    rng = np.random.default_rng(9)
    arr = np.repeat(q[None, ...], 9, axis=0)
    arr[1:-1] = np.clip(arr[1:-1].astype(int) + rng.integers(-30, 31, (7, 1, 1, 3)), 0, 255)
    mask = np.zeros((40, 64), np.uint8)
    mask[7:14, 3:12] = 255
    done = deflicker(arr, np.repeat(q[None, ...], 9, axis=0), mask)
    assert np.array_equal(done[[0, -1]], arr[[0, -1]])
    assert np.array_equal(done[:, mask == 255], arr[:, mask == 255])

    def flicker(x):
        a = x.astype(float)
        return np.mean(abs(a[1:-1] - 0.5 * (a[:-2] + a[2:])))

    assert flicker(done) < 0.6 * flicker(arr)
    print("Matched polygon morph, temporal deflicker, endpoints and protected pixels verified.")


if __name__ == "__main__":
    cv2.setNumThreads(3)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--self-test", action="store_true")
    o = p.parse_args()
    if o.self_test:
        selftest()
    if o.manifest and o.output:
        run(Sequence(o.manifest), o.output)
    elif not o.self_test:
        p.error("Provide --manifest and --output, or --self-test")
