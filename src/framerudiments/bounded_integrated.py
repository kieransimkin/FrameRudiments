"""Bounded registered integrated display math and exact source-bound raw workspace.

Forward/backwards stripe math is the proven historic registered taper, not a
timed opacity paste. Full field output is immutable RGB8 on disk. Native
generation and artistic admission remain separate.
"""

from __future__ import annotations
from pathlib import Path
import hashlib
import json
import math
import os
import shutil
import numpy as np
import cv2
from PIL import Image
from .integrated_full_field import (
    IntegratedFieldPlan,
    _anchor,
    _declared_box,
    _field_target_anchor,
    _registered_parent_box,
    _uses_registered_targets,
)
from .raster_overscan_zoom import _covers, _same_rect, _size, prove_coverage
from .eased_fast_zoom import EASED_TWO_BEAT
from .smooth_fast_pan import PROFILE as SMOOTH_FAST_PAN

STRIPE = 32


def req(v, m):
    if not v:
        raise ValueError(m)


def sha(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def smooth(t):
    q = np.clip(t, 0.0, 1.0)
    return q**3 * (10 + q * (-15 + 6 * q))


def smooth_scalar(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (10 + t * (-15 + 6 * t))


def axis(a, c):
    return (a - c) / np.where(a < c, np.float32(c), np.float32(1 - c))


def radius(size, anchor, y0, y1):
    w, h = size
    x = axis((np.arange(w, dtype=np.float32) + 0.5) / w, anchor[0])
    y = axis((np.arange(y0, y1, dtype=np.float32) + 0.5) / h, anchor[1])
    return np.sqrt(x[None, :] ** 2 + y[:, None] ** 2)


def radius_full(size, anchor):
    return radius(size, anchor, 0, size[1])


def shape(src):
    return src.size if isinstance(src, Image.Image) else (src.shape[1], src.shape[0])


def patch(src, box):
    x0, y0, x1, y1 = box
    if isinstance(src, Image.Image):
        return np.asarray(src.crop(box).convert("RGB"))
    return np.asarray(src[y0:y1, x0:x1])


def resize_strip(src, box, out_size, y0, y1):
    """Same full world LANCZOS mapping with sufficient support halo; no independent stripe crop."""
    sw, sh = shape(src)
    w, h = out_size
    x0, b0, x1, b1 = map(float, box)
    sx = (x1 - x0) / w
    sy = (b1 - b0) / h
    by0 = b0 + y0 * sy
    by1 = b0 + y1 * sy
    # A valid full box gets natural PIL edge handling, not extra padded pixels.
    inside = 0 <= x0 < x1 <= sw and 0 <= b0 < b1 <= sh
    left = math.floor(x0 - 3 * max(1, sx))
    r = math.ceil(x1 + 3 * max(1, sx))
    t = math.floor(by0 - 3 * max(1, sy))
    b = math.ceil(by1 + 3 * max(1, sy))
    cl, ct, cr, cb = max(0, left), max(0, t), min(sw, r), min(sh, b)
    data = patch(src, (cl, ct, cr, cb))
    if inside:
        left, t = cl, ct
    else:
        data = np.pad(data, ((ct - t, b - cb), (cl - left, r - cr), (0, 0)), mode="edge")
    local = (x0 - left, by0 - t, x1 - left, by1 - t)
    result = np.asarray(
        Image.fromarray(np.ascontiguousarray(data)).resize((w, y1 - y0), Image.Resampling.LANCZOS, box=local)
    )
    req(result.shape == (y1 - y0, w, 3), "strip shape")
    return result


def delta_strip(parent, child, box, size, y0, y1):
    ref = resize_strip(parent, box, size, y0, y1)
    c = patch(child, (0, y0, size[0], y1))
    return ref, cv2.subtract(c, ref, dtype=cv2.CV_32F)


def area_reduce(parent, child, box, size, small, stripe, guard=lambda: None):
    """Global INTER_AREA separable footprint. Each source row enters exact fractional destination weights."""
    w, h = size
    dw, dh = small
    scale = h / dh
    result = np.zeros((dh, dw, 3), np.float32)
    # Build vertical weights on the GLOBAL row grid. OpenCV float32 area coefficients.
    rows = [[] for _ in range(h)]
    for dy in range(dh):
        a = dy * scale
        b = min(h, a + scale)
        for sy in range(max(0, math.floor(a)), min(h, math.ceil(b))):
            weight = (min(b, sy + 1) - max(a, sy)) / min(scale, h - a)
            if weight > 1e-12:
                rows[sy].append((dy, np.float32(weight)))
    for y0 in range(0, h, stripe):
        if y0 % (stripe * 16) == 0:
            guard()
        y1 = min(h, y0 + stripe)
        _, d = delta_strip(parent, child, box, size, y0, y1)
        horizontal = cv2.resize(d, (dw, y1 - y0), interpolation=cv2.INTER_AREA)
        for local, row in enumerate(horizontal):
            for dy, weight in rows[y0 + local]:
                result[dy] += row * weight
    return result


def cubic_rows(horizontal, h, y0, y1):
    """OpenCV Keys cubic A=-.75, explicit global sample coordinate and replicate source boundary."""
    sh = horizontal.shape[0]
    pos = ((np.arange(y0, y1, dtype=np.float64) + 0.5) * (sh / h) - 0.5).astype(np.float32)
    base = np.floor(pos).astype(np.int64)
    x = pos - base.astype(np.float32)
    A = np.float32(-0.75)
    one = np.float32(1)
    a = x + one
    b = one - x
    c0 = ((A * a - 5 * A) * a + 8 * A) * a - 4 * A
    c1 = ((A + 2) * x - (A + 3)) * x * x + one
    c2 = ((A + 2) * b - (A + 3)) * b * b + one
    c3 = one - c0 - c1 - c2
    result = horizontal[np.clip(base - 1, 0, sh - 1)] * c0[:, None, None]
    result += horizontal[np.clip(base, 0, sh - 1)] * c1[:, None, None]
    result += horizontal[np.clip(base + 1, 0, sh - 1)] * c2[:, None, None]
    result += horizontal[np.clip(base + 2, 0, sh - 1)] * c3[:, None, None]
    return result


def forward(parent, child, parent_crop, own_crop, out, stripe=STRIPE, guard=lambda: None, field_anchor=None):
    w, h = size = shape(child)
    req(shape(parent)[0] >= parent_crop[2] and shape(parent)[1] >= parent_crop[3], "actual parent crop")
    req(
        (parent_crop[2] - parent_crop[0], parent_crop[3] - parent_crop[1]) == (w // 2, h // 2),
        "exact nested 2x parent crop",
    )
    x0, y0, x1, y1 = own_crop
    anchor = ((x0 + x1) / (2 * w), (y0 + y1) / (2 * h)) if field_anchor is None else field_anchor
    small = tuple(min(s, max(32, s // 28)) for s in size)
    low = area_reduce(parent, child, parent_crop, size, small, stripe, guard)
    # Only reduced-height intermediate, no full-sized float array.
    horizontal = cv2.resize(low, (w, small[1]), interpolation=cv2.INTER_CUBIC)
    for a in range(0, h, stripe):
        if a % (stripe * 16) == 0:
            guard()
        b = min(h, a + stripe)
        ref, d = delta_strip(parent, child, parent_crop, size, a, b)
        rad = radius(size, anchor, a, b)
        fine = 1 - smooth((rad - 0.48) / (0.995 - 0.48))
        broad = 1 - smooth((rad - 0.22) / (0.93 - 0.22))
        low_rows = cubic_rows(horizontal, h, a, b)
        combined = d * fine[..., None] + low_rows * (broad - fine)[..., None]
        out[a:b] = np.uint8(np.rint(np.clip(ref + combined, 0, 255)))
    return {
        "anchor": anchor,
        "lowpass_size": small,
        "stripe_rows": stripe,
        "horizontal_bytes": horizontal.nbytes,
    }


def backward(parent, child, parent_crop, out, stripe=STRIPE, guard=lambda: None):
    pw, ph = shape(parent)
    cw, ch = size = shape(child)
    x0, y0, x1, y1 = parent_crop
    nw, nh = x1 - x0, y1 - y0
    req((cw, ch) == (2 * nw, 2 * nh) and 0 <= x0 < x1 <= pw and 0 <= y0 < y1 <= ph, "exact backward crop")
    for a in range(0, ph, stripe):
        out[a : min(ph, a + stripe)] = patch(parent, (0, a, pw, min(ph, a + stripe)))
    for a in range(0, nh, stripe):
        if a % (stripe * 16) == 0:
            guard()
        b = min(nh, a + stripe)
        # Gaussian radius3 + inverse cubic radius2; preserve physical source edge and global coordinate.
        lo = max(0, 2 * a - 6)
        hi = min(ch, 2 * b + 6)
        _, d = delta_strip(parent, child, parent_crop, size, lo, hi)
        d = cv2.GaussianBlur(d, (7, 7), 0.78)
        m = np.array([[2.0, 0.0, 0.5], [0.0, 2.0, 0.5 + 2 * a - lo]], np.float64)
        down = cv2.warpAffine(
            d, m, (nw, b - a), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT
        )
        old = patch(parent, (x0, y0 + a, x1, y0 + b))
        out[y0 + a : y0 + b, x0:x1] = np.uint8(np.rint(np.clip(old + down, 0, 255)))
    return {"stripe_rows": stripe, "gaussian_kernel": [7, 7], "sigma": 0.78, "crop": parent_crop}


def durable(path, d):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, sort_keys=True, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def rawmap(p, size, mode="r"):
    return np.memmap(p, dtype=np.uint8, mode=mode, shape=(size[1], size[0], 3))


def publish(work, name, size, inputs, compute):
    """Immutable one-stage artifact, exactly-once receipt. An unmatched intent/partial fails closed."""
    p = work / (name + ".rgb")
    pending = work / (name + ".partial.rgb")
    intent = work / (name + ".intent.json")
    receipt = work / (name + ".receipt.json")
    req(not any(x.is_symlink() for x in (p, pending, intent, receipt)), "Unsafe display stage symlink")
    spec = {
        "schema": "bounded-coral-display-stage/1",
        "algorithm_sha256": sha(__file__),
        "name": name,
        "size": list(size),
        "inputs": inputs,
    }
    if receipt.exists():
        r = j(receipt)
        req(
            r["intent_sha256"] == sha(intent)
            and j(intent) == spec
            and r["output_sha256"] == sha(p)
            and p.stat().st_size == size[0] * size[1] * 3,
            "resume stage mismatch",
        )
        req(not pending.exists(), "unmatched pending")
        return p, r
    req(not any(x.exists() for x in (p, pending, intent)), "unmatched display stage; no overwrite/replay")
    durable(intent, spec)
    out = rawmap(pending, size, "w+")
    try:
        metrics = compute(out)
        out.flush()
    finally:
        del out
    with pending.open("r+b") as f:
        os.fsync(f.fileno())
    req(pending.stat().st_size == size[0] * size[1] * 3, "raw display size")
    digest = sha(pending)
    pending.rename(p)
    r = {
        "schema": "bounded-coral-display-receipt/1",
        "intent_sha256": sha(intent),
        "output_sha256": digest,
        "bytes": p.stat().st_size,
        "metrics": metrics,
    }
    durable(receipt, r)
    return p, r


def _sha64(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _verify_dyadic(plan):
    from .detail_following_zoom import SweptPannedOverscanPlan
    swept = isinstance(plan, SweptPannedOverscanPlan)
    if swept:
        req(_sha64(plan.sweep_receipt_sha256), "Exact camera-first sweep receipt required")
    root = plan.depths[0]
    w, h = root.output_size
    req(
        root.nominal_crop == (0, 0, w, h) and _same_rect(root.nominal_bounds, root.full_bounds),
        "Exact native nominal root required",
    )
    for i, d in enumerate(plan.depths[1:], 1):
        p = plan.depths[i - 1]
        req(
            d.ordinal == i
            and d.zoom == p.zoom * 2
            and (swept or (d.output_size == (2 * w, 2 * h)
                          and _same_rect(d.full_bounds, p.nominal_bounds))),
            "Require actual registered dyadic full field",
        )
        req(
            all(type(v) is int for v in d.nominal_crop)
            and d.nominal_crop[2] - d.nominal_crop[0] == w
            and d.nominal_crop[3] - d.nominal_crop[1] == h,
            "Exact actual integer nominal crop required",
        )
        _declared_box(d.full_bounds, d.nominal_bounds, d.output_size, d.nominal_crop)
        _declared_box(p.full_bounds, d.full_bounds, p.output_size, _registered_parent_box(plan, i))
    return w, h


def bounded_display_budget(plan, *, stripe=STRIPE):
    """Conservative display-only disk/array estimate, not total host residency."""
    _verify_dyadic(plan)
    req(type(stripe) is int and 1 <= stripe <= 128, "Bound striped row count")
    sizes = [d.output_size for d in plan.depths]
    pixels = [w * h for w, h in sizes]
    # Root + forward + separate backwards intermediates, one atomic pending.
    disk = 3 * (sum(pixels) + sum(pixels[1:-1]) + max(pixels))
    # PIL's single source decode may use 4-byte storage; float arrays held in
    # strips and reduced-height horizontal intermediate only.
    working = max(
        4 * w * h + 12 * w * min(h, max(32, h // 28)) + 128 * w * (2 * stripe + 12) for w, h in sizes
    )
    return {
        "required_disk_bytes": disk,
        "required_working_bytes": working + 6 * pixels[0],
        "stripe_rows": stripe,
        "full_float_field": False,
    }


def prepare_bounded_integrated_display(
    plan,
    sources,
    source_sha256s,
    workspace,
    *,
    guard,
    max_display_bytes,
    max_working_bytes,
    stripe=STRIPE,
    anchor=None,
    handoff_zoom=1.25,
    declared_final_zoom=None,
):
    """Compile exact known actual field sources to immutable RGB8 derivatives.

    Caller must verify native provenance/review independently and provide its
    actual live admission guard. No full field float array, no inference, and
    no approval or fallback. Old workspaces remain intact on changed identity.
    """
    req(callable(guard), "Explicit live guard required")
    ip = IntegratedFieldPlan(
        plan, handoff_zoom, declared_final_zoom, tuple(anchor) if anchor is not None else None
    )
    budget = bounded_display_budget(plan, stripe=stripe)
    req(
        type(max_display_bytes) is int
        and max_display_bytes >= budget["required_disk_bytes"]
        and type(max_working_bytes) is int
        and max_working_bytes >= budget["required_working_bytes"],
        "Explicit bounded display resource budget insufficient",
    )
    paths = tuple(Path(p).absolute() for p in sources)
    pins = tuple(source_sha256s)
    work = Path(workspace).absolute()
    req(
        len(paths) == len(pins) == len(plan.depths) and all(_sha64(p) for p in pins),
        "Actual source hashes required",
    )
    req(
        not work.is_symlink()
        and all(
            p.is_file() and not p.is_symlink() and not p.resolve().is_relative_to(work.resolve())
            for p in paths
        ),
        "Unsafe source/display workspace",
    )
    req(
        shutil.disk_usage(work.parent).free >= budget["required_disk_bytes"],
        "Insufficient live display scratch disk",
    )
    work.mkdir(exist_ok=True)
    registered = _uses_registered_targets(plan, anchor)
    a = tuple(getattr(plan, "anchor", (0.5, 0.5)) if anchor is None else anchor)
    req(len(a) == 2 and all(math.isfinite(v) and 0 <= v <= 1 for v in a), "Invalid explicit display anchor")
    root = plan.depths[0].nominal_bounds
    world = (root.x0 + a[0] * root.width, root.y0 + a[1] * root.height)
    forward_paths = []
    forward_hashes = []
    for i, (source, pin, d) in enumerate(zip(paths, pins, plan.depths, strict=True)):
        guard()
        req(sha(source) == pin, "Actual source identity changed")
        size = d.output_size
        inputs = {
            "source_sha256": pin,
            "field": d.manifest(),
            "plan_sha256": ip.sha256,
            "parent_forward_sha256": forward_hashes[-1] if i else None,
            "stripe_rows": stripe,
        }

        def compute(out):
            with Image.open(source) as im:
                req(im.size == size and im.mode == "RGB", "Actual source RGB raster geometry")
                if i == 0:
                    for y in range(0, size[1], stripe):
                        out[y : min(size[1], y + stripe)] = patch(
                            im, (0, y, size[0], min(size[1], y + stripe))
                        )
                    return {"immutable_root": True}
                previous = plan.depths[i - 1]
                parent = rawmap(forward_paths[-1], previous.output_size)
                own_anchor = _field_target_anchor(d) if registered else _anchor(d.full_bounds, world)
                try:
                    return forward(
                        parent, im, _registered_parent_box(plan, i), d.nominal_crop, out, stripe, guard, own_anchor
                    )
                finally:
                    del parent

        q, rec = publish(work, f"forward-{i:02}", size, inputs, compute)
        forward_paths.append(q)
        forward_hashes.append(rec["output_sha256"])
    final_paths = list(forward_paths)
    final_hashes = list(forward_hashes)
    for i in range(len(paths) - 2, 0, -1):
        guard()
        d = plan.depths[i]
        size = d.output_size
        inputs = {
            "parent_forward_sha256": forward_hashes[i],
            "child_final_sha256": final_hashes[i + 1],
            "field": d.manifest(),
            "plan_sha256": ip.sha256,
            "stripe_rows": stripe,
        }

        def compute(out):
            parent = rawmap(forward_paths[i], size)
            child = rawmap(final_paths[i + 1], plan.depths[i + 1].output_size)
            try:
                return backward(parent, child, _registered_parent_box(plan, i+1), out, stripe, guard)
            finally:
                del parent, child

        q, rec = publish(work, f"final-{i:02}", size, inputs, compute)
        final_paths[i] = q
        final_hashes[i] = rec["output_sha256"]
    req(all(sha(p) == h for p, h in zip(paths, pins, strict=True)), "Actual source changed during compile")
    index = work / "display-index.json"
    doc = {
        "schema": "framerudiments.bounded-integrated-display/1",
        "algorithm_sha256": sha(__file__),
        "plan_sha256": ip.sha256,
        "source_sha256s": list(pins),
        "budget": budget,
        "display": [
            {"depth": i, "file": p.name, "sha256": h, "size": list(d.output_size)}
            for i, (p, h, d) in enumerate(zip(final_paths, final_hashes, plan.depths, strict=True))
        ],
        "accepted": False,
        "requires_actual_visual_geometry_review": True,
    }
    if index.exists():
        req(j(index) == doc, "Display index stale")
    else:
        durable(index, doc)
    return BoundedIntegratedDisplay(ip, index, guard)


def _source_box(bounds, view, output, source):
    # Preserve historical projected() then sample_continuous() floating order.
    W, H = output
    iw, ih = source
    sx, sy = W / view.width, H / view.height
    x = (bounds.x0 - view.x0) * sx
    y = (bounds.y0 - view.y0) * sy
    w = bounds.width * sx
    h = bounds.height * sy
    if abs(x) < 1e-9:
        x = 0.0
    if abs(y) < 1e-9:
        y = 0.0
    q, r = iw / w, ih / h
    return ((0 - x) * q, (0 - y) * r, (W - x) * q, (H - y) * r)


class BoundedIntegratedDisplay:
    """Actual raw-field strip renderer; requires independent full visual approval."""

    def __init__(self, plan, index, guard):
        req(callable(guard), "Explicit live guard required")
        self.plan = plan
        self.index = Path(index)
        self.guard = guard
        d = j(self.index)
        req(
            d["schema"] == "framerudiments.bounded-integrated-display/1"
            and d["algorithm_sha256"] == sha(__file__)
            and d["plan_sha256"] == plan.sha256,
            "Derived display identity stale, no fallback",
        )
        self.stripe = d["budget"]["stripe_rows"]
        self.display = []
        for item, field in zip(d["display"], plan.depths, strict=True):
            guard()
            p = self.index.parent / item["file"]
            req(
                p.parent == self.index.parent
                and not p.is_symlink()
                and p.is_file()
                and item["depth"] == field.ordinal
                and item["size"] == list(field.output_size)
                and p.stat().st_size == 3 * math.prod(field.output_size)
                and sha(p) == item["sha256"],
                "Actual raw display identity/size changed",
            )
            st = p.stat()
            self.display.append((p, item["sha256"], st.st_size, st.st_mtime_ns))

    def prepare_fast_camera(self, output_size, **options):
        from .integrated_full_field import _prepare_integrated_camera

        return _prepare_integrated_camera(self, output_size, **options)

    def frame(self, proof, frame_index, internal_size):
        """One actual RGB8 frame using proven fractional poses; never full float image."""
        w, h = _size(internal_size)
        self.guard()
        req(
            proof.geometry_sha256 == self.plan.sha256 and 0 <= frame_index < len(proof.frames),
            "Stale actual coverage proof",
        )
        frame = proof.frames[frame_index]
        req(
            prove_coverage(self.plan, (frame,)).weights[0] == proof.weights[frame_index],
            "Stale contribution weights",
        )
        poses = []
        for sm in frame.samples:
            view, z = sm.pose.view, sm.pose.zoom
            alphas = self.plan.alphas(z)
            # Check all positive physical alpha supports even if later fully opaque.
            active = [(i, a) for i, a in enumerate(alphas) if a > 0]
            req(
                all(_covers(self.plan.depths[i].full_bounds, view) for i, _ in active),
                "Actual full field lacks complete positive viewport",
            )
            start = max(i for i, (_, a) in enumerate(active) if a == 1.0)
            poses.append((sm.weight, view, active[start:]))
        needed = {i for _, _, ws in poses for i, _ in ws}
        # Real registered overlaps use bounded raw map handles. Hold abnormal fanout.
        req(len(needed) <= 5, "Excessive active raw field fanout")
        for i in needed:
            p, raw_digest, size, modified = self.display[i]
            st = p.stat()
            req(
                not p.is_symlink() and st.st_size == size and st.st_mtime_ns == modified,
                "Actual display raw field changed after initial verification",
            )
        maps = {i: rawmap(self.display[i][0], self.plan.depths[i].output_size) for i in needed}
        out = np.empty((h, w, 3), np.uint8)
        linear = getattr(proof, "recipe_profile", None) in (EASED_TWO_BEAT, SMOOTH_FAST_PAN)
        try:
            for y0 in range(0, h, self.stripe):
                if y0 % (self.stripe * 16) == 0:
                    self.guard()
                y1 = min(h, y0 + self.stripe)
                acc = np.zeros((y1 - y0, w, 3), np.float32)
                for weight, view, ws in poses:
                    result = None
                    for i, a in ws:
                        d = self.plan.depths[i]
                        box = _source_box(d.full_bounds, view, (w, h), d.output_size)
                        pixels = resize_strip(maps[i], box, (w, h), y0, y1).astype(np.float32)
                        result = pixels if result is None else result * (1 - a) + pixels * a
                    acc += weight * (result if linear else np.square(result))
                out[y0:y1] = np.uint8(np.rint(np.clip(acc if linear else np.sqrt(acc), 0, 255)))
        finally:
            maps.clear()
        return Image.fromarray(out)

    def render_output(self, proof, frame_index, output_size, *, supersample=2):
        w, h = _size(output_size)
        req(type(supersample) is int and 1 <= supersample <= 4, "Explicit supersample bound")
        with self.frame(proof, frame_index, (w * supersample, h * supersample)) as internal:
            return internal.resize((w, h), Image.Resampling.LANCZOS)
