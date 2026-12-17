"""Conservative swept viewport coverage for the complete authored camera shot."""

from dataclasses import dataclass
from math import ceil, floor

from .raster_lod_fade import depth_for_zoom


@dataclass(frozen=True)
class TimelineDepthPlan:
    # Bounding rectangles are in native source pixel-edge coordinates. The
    # per-visit rectangles are kept separate, so disjoint visits and diagonal
    # pans need not fill the whole bounding rectangle around the flight.
    native_zoom: float
    depth_step: float
    source_size: tuple
    boxes_by_depth: tuple

    def report(self):
        width, height = self.source_size
        out = {}
        for depth, boxes in self.boxes_by_depth:
            out[depth] = dict(
                source_bounds=[
                    round(min(b[0] for b in boxes) / width, 9),
                    round(min(b[1] for b in boxes) / height, 9),
                    round(max(b[2] for b in boxes) / width, 9),
                    round(max(b[3] for b in boxes) / height, 9),
                ],
                regions=len(boxes),
                available_zoom=self.native_zoom * self.depth_step**depth,
            )
        return out

    def pixel_regions(self, depth, level_size, filter_halo=2):
        scale = self.depth_step**depth
        w, h = level_size
        for level, boxes in self.boxes_by_depth:
            if level != depth:
                continue
            for x0, y0, x1, y1 in boxes:
                yield (
                    max(0, floor(x0 * scale) - filter_halo),
                    max(0, floor(y0 * scale) - filter_halo),
                    min(w, ceil(x1 * scale) + filter_halo),
                    min(h, ceil(y1 * scale) + filter_halo),
                )


def _depth_cuts(timeline, t0, t1, z0, z1, native, step, factor):
    """Intersect a monotone continuous zoom segment with real depth boundaries."""
    if z0 == z1:
        return ()
    lo, hi = sorted((z0, z1))
    rising = z1 > z0
    max_depth = depth_for_zoom(hi, native, step)
    cuts = []
    for i in range(max_depth):
        threshold = native * step**i
        if not lo < threshold < hi:
            continue
        left, right = t0, t1
        for _ in range(55):
            mid = (left + right) / 2
            if mid == left or mid == right:
                break
            z = timeline.zoom_with_motion(timeline.path_at(mid)[1], factor)
            if (z < threshold) == rising:
                left = mid
            else:
                right = mid
        t = (left + right) / 2
        if t0 < t < t1:
            cuts.append(t)
    return tuple(sorted(set(cuts)))


def compile_timeline_depth_plan(
    timeline, source_size, viewport_size, native_zoom, depth_step, *, all_coarser=False
):
    """Find every generated depth's required view footprint before model inference.

    Centre/pan and zoom are monotone within their own key spans. Split at every
    authored key and depth crossing; an interval bound is therefore conservative
    for position + reciprocal zoom even when the easing tracks differ. Actual
    cuts use both endpoints, never the space between them.
    """
    W, H = source_size
    sw, sh = viewport_size
    guard = max(W, H) * 2e-14
    output = {}

    low_factor, high_factor = timeline.zoom_motion_factors

    def depth(zoom, factor):
        return depth_for_zoom(timeline.zoom_with_motion(zoom, factor), native_zoom, depth_step)

    def record(a, b, min_depth, max_depth):
        if max_depth == 0:
            return
        (p0, z0), (p1, z1) = a, b
        inv0, inv1 = sorted((1 / z0, 1 / z1))
        a0 = (min(p0[0], p1[0]), min(p0[1], p1[1]))
        a1 = (max(p0[0], p1[0]), max(p0[1], p1[1]))
        # Bounds of the moving centre in original source units. Legacy
        # relative pan includes the separate anchor and drift terms.
        mid_lo, mid_hi = [], []
        for axis, dim in enumerate((W, H)):
            lo, hi = a0[axis], a1[axis]
            if not timeline.centered:
                origin = 0.5 + timeline.anchor[axis]
                delta = timeline.drift[axis] - timeline.anchor[axis]
                lo += origin + min(inv0 * delta, inv1 * delta)
                hi += origin + max(inv0 * delta, inv1 * delta)
            motion_margin = timeline.pan_motion_bounds[axis] * inv1
            mid_lo.append((lo - motion_margin) * dim)
            mid_hi.append((hi + motion_margin) * dim)
        view_inv = 1 / timeline.zoom_with_motion(min(z0, z1), low_factor)
        pad_x, pad_y = sw * native_zoom * view_inv / 2, sh * native_zoom * view_inv / 2
        rect = (
            max(0.0, mid_lo[0] - pad_x - guard),
            max(0.0, mid_lo[1] - pad_y - guard),
            min(float(W), mid_hi[0] + pad_x + guard),
            min(float(H), mid_hi[1] + pad_y + guard),
        )
        if rect[0] >= rect[2] or rect[1] >= rect[3]:
            return
        for i in range(1 if all_coarser else max(1, min_depth - 1), max_depth + 1):
            output.setdefault(i, set()).add(rect)

    def covering_span(t0, t1, a, b, min_depth, max_depth):
        # Tighten diagonal bounds without enumerating video frames or distant
        # tiles. At most 32 subregions per continuous visit/depth; the last
        # interval is still covered conservatively even for extreme zooms.
        todo = [(t0, t1, a, b, 0)]
        while todo:
            left, right, p, q, n = todo.pop()
            dx, dy = (abs(u - v) * s for u, v, s in zip(p[0], q[0], source_size))
            iw = sw * native_zoom / max(p[1], q[1])
            ih = sh * native_zoom / max(p[1], q[1])
            m = (left + right) / 2
            if n < 5 and left < m < right and dx > iw / 2 and dy > ih / 2:
                mid = timeline.path_at(m)
                todo.extend(((m, right, mid, q, n + 1), (left, m, p, mid, n + 1)))
            else:
                record(p, q, min_depth, max_depth)

    for instant in timeline.times:
        pose = timeline.path_at(instant)
        record(pose, pose, depth(pose[1], low_factor), depth(pose[1], high_factor))
    for first, last in zip(timeline.times, timeline.times[1:]):
        z0 = timeline.path_at(first)[1]
        z1 = timeline.path_at(last, left=True)[1]
        cuts = {
            cut
            for factor in {low_factor, high_factor}
            for cut in _depth_cuts(timeline, first, last,
                                   timeline.zoom_with_motion(z0, factor),
                                   timeline.zoom_with_motion(z1, factor),
                                   native_zoom, depth_step, factor)
        }
        stops = (first, *sorted(cuts), last)
        for a, b in zip(stops, stops[1:]):
            mid = timeline.path_at((a + b) / 2)
            covering_span(a, b, timeline.path_at(a), timeline.path_at(b, left=b == last),
                          depth(mid[1], low_factor), depth(mid[1], high_factor))
    return TimelineDepthPlan(
        native_zoom,
        depth_step,
        source_size,
        tuple((depth, tuple(sorted(boxes))) for depth, boxes in sorted(output.items())),
    )
