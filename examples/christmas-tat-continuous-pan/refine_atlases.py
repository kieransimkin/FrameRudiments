"""Refine registered pan extensions with the local crossing pass or a legacy recipe."""

import argparse
from contextlib import ExitStack
from functools import lru_cache
import json
from math import ceil, floor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect
from framerudiments.raster_moves_monitor import emit_output, image_node, monitored_zoom, region_id

from generate_atlases import load_atlases, normal_tiles
from generate_depths import ModelRecipe, SIDE, atomic_write, digest, pixels, save_json, writable_probe
from render_smooth import SmoothFlight

# Match the existing anchor recipe. A single world-aligned grid is shared
# by every atlas rectangle at the same depth, including disjoint visits.
CHIP, OVERLAP = 800, 64
STRIDE = CHIP - OVERLAP
STRENGTH = 0.50
VERSION = "anchor-detail-world-grid-v1"
STRAND_VERSION = "anchor-detail-world-grid-strands-guarded-v2"
CROSSING_VERSION = "anchor-detail-world-grid-crossing-v1"
CROSSING_CHIP, CROSSING_OVERLAP = 1536, 416


def integer_bounds(bounds, density):
    return (
        floor(bounds.x0 * density),
        floor(bounds.y0 * density),
        ceil(bounds.x1 * density),
        ceil(bounds.y1 * density),
    )


def intersecting_cells(bounds, chip=CHIP, overlap=OVERLAP):
    left, top, right, bottom = bounds

    stride = chip - overlap

    def ranges(start, stop):
        return range((start - chip) // stride + 1, (stop - 1) // stride + 1)

    return [(x, y) for y in ranges(top, bottom) for x in ranges(left, right)]


def seed_for(depth, x, y):
    # Stable across different viewport queries and ordering; independent
    # of atlas ID. Use the anchor seed as the depth-specific offset.
    return (2028 + round(np.log2(depth)) + 10000 * (x + 193 * y)) % (2**32 - 1)


def band_residual(before, edited):
    """Same transfer band as the anchor's 768→1536 fine-detail stage."""
    rgb = np.asarray(before, np.float32)
    delta = np.asarray(edited, np.float32) - rgb
    pad = 64
    extended = np.pad(delta, ((pad, pad), (pad, pad), (0, 0)), mode="reflect")
    h, w = extended.shape[:2]
    q = np.maximum(np.abs(np.fft.fftfreq(h))[:, None], np.fft.rfftfreq(w)[None, :])

    def ramp(v):
        v = np.clip(v, 0, 1)
        return v * v * (3 - 2 * v)

    # A 2× parent has its Nyquist limit at 0.25 output cycles/pixel.
    # Keep only the real fine-detail residual above that limit.
    cutoff = 0.25
    band = ramp((q - cutoff) / (0.10 * cutoff)) * ramp((0.40 - q) / (0.22 * cutoff))
    field = np.fft.irfft2(np.fft.rfft2(extended, axes=(0, 1)) * band[..., None], s=(h, w), axes=(0, 1))
    return (1.35 * field[pad:-pad, pad:-pad]).astype(np.float32)


def stitch(bounds, tile_at, *, chip=CHIP, overlap=OVERLAP):
    """Normalize overlapping *residuals*, then apply one pass to the draft."""
    left, top, right, bottom = bounds
    out = np.zeros((bottom - top, right - left, 3), np.float32)
    total = np.zeros(out.shape[:2], np.float32)
    stride = chip - overlap
    feather = np.arange(overlap, dtype=np.float32) / overlap
    feather = feather * feather * (3 - 2 * feather)
    edge = np.ones(chip, np.float32)
    edge[:overlap] = feather
    edge[-overlap:] = 1 - feather
    for x, y in intersecting_cells(bounds, chip, overlap):
        gx, gy = x * stride, y * stride
        u, v = max(gx, left), max(gy, top)
        r, b = min(gx + chip, right), min(gy + chip, bottom)
        px, py = slice(u - gx, r - gx), slice(v - gy, b - gy)
        wx, wy = edge[px], edge[py]
        weights = wy[:, None] * wx[None, :]
        ds = np.s_[v - top : b - top, u - left : r - left]
        out[ds] += tile_at(x, y)[py, px] * weights[..., None]
        total[ds] += weights
    if np.any(total <= 0):
        raise ValueError("World detail grid left an uncovered output pixel.")
    return out / total[..., None]


class AlignedDetail:
    def __init__(self, model, anchors, draft, prompt, cache, *, strand_detail=False, fine_detail_only=False):
        if strand_detail and fine_detail_only:
            raise ValueError("Choose at most one legacy detail mode.")
        self.model = model
        self.prompt = prompt
        self.cache = cache
        self.strand_detail = strand_detail
        self.crossing = not (strand_detail or fine_detail_only)
        self.version = STRAND_VERSION if strand_detail else VERSION if fine_detail_only else CROSSING_VERSION
        self.chip, self.overlap = (CROSSING_CHIP, CROSSING_OVERLAP) if self.crossing else (CHIP, OVERLAP)
        self.anchors = tuple(anchors)
        self.sources = {}
        self.root = next(layer.image for layer in anchors if layer.zoom == 1)
        for level in {a.zoom for a in draft}:
            self.sources[level] = AtlasCompositor(
                [layer for layer in [*draft, *anchors] if layer.zoom <= level]
            )

    def base(self, depth, bounds):
        left, top, right, bottom = bounds
        density = SIDE * depth
        world = Rect(left / density, top / density, right / density, bottom / density)

        def fallback():
            w, h = self.root.size
            return self.root.transform(
                (right - left, bottom - top),
                Image.Transform.AFFINE,
                (w / density, 0, left * w / density, 0, h / density, top * h / density),
                Image.Resampling.BICUBIC,
                fillcolor=self.root.getpixel(
                    (min(w - 1, max(0, left * w // density)), min(h - 1, max(0, top * h // density)))
                ),
            )

        a = self.sources[depth].draw(world, (right - left, bottom - top), depth, fallback)
        return Image.fromarray(np.uint8(np.clip(np.rint(a), 0, 255)))

    @lru_cache(maxsize=12)
    def residual(self, depth, x, y):
        # The input, seed and edit are associated with global tile coordinates,
        # so both sides of an atlas seam get exactly the same model detail.
        stride = self.chip - self.overlap
        u, v = x * stride, y * stride
        image = self.base(depth, (u, v, u + self.chip, v + self.chip))
        fingerprint = pixels(image)
        origin = dict(
            version=self.version,
            depth=depth,
            x=x,
            y=y,
            seed=seed_for(depth, x, y),
            prompt=self.prompt,
            base_rgb_sha256=fingerprint,
            engine=self.model.identity,
        )
        prefix = "crossing-v1-" if self.crossing else "strands-guarded-v2-" if self.strand_detail else ""
        if self.crossing:
            origin["recipe"] = {
                "native_chip": self.chip,
                "native_overlap": self.overlap,
                "model_cut": 768,
                "steps": 6,
                "strength": 0.67,
                "upscale": 2,
                "coarse_sigma": 22,
                "luma_only": True,
            }
        p = self.cache / f"{prefix}{depth}x-{x}-{y}-{fingerprint[:16]}.npy"
        note = p.with_suffix(".json")
        if p.is_file() and note.is_file():
            info = json.loads(note.read_text(encoding="utf-8"))
            if info["origin"] != origin or info["sha256"] != digest(p):
                raise ValueError(f"Fine-detail checkpoint changed: {p}")
            return np.load(p, allow_pickle=False)
        if self.crossing:
            from framerudiments.raster_crossing_detail import crossing_residual

            cut = image.resize((768, 768), Image.Resampling.LANCZOS)
            edited = self.model.edit(cut, origin["seed"], 6, 0.67, prompt=self.prompt)
            shaped = self.model.upscale(edited, 2)
            residual = crossing_residual(image, shaped)
        else:
            emb = self.model.embedding("").lerp(self.model.embedding(self.prompt), STRENGTH)
            edited = self.model.edit(image, origin["seed"], 2, STRENGTH, prompt_embeds=emb)
            residual = band_residual(image, edited)
            if self.strand_detail:
                from framerudiments.raster_strand_detail import strand_residual

                strand_emb = self.model.embedding("").lerp(self.model.embedding(self.prompt), 0.75)
                strand_edit = self.model.edit(image, origin["seed"], 4, 0.5, prompt_embeds=strand_emb)
                residual += strand_residual(image, strand_edit)
        # Float16 checkpoint storage preserves the residual until final PNG
        # quantization. Both fresh and reused chips go through the same cast.
        item = residual.astype(np.float16)
        atomic_write(p, lambda f: np.save(f, item, allow_pickle=False))
        save_json(note, dict(origin=origin, sha256=digest(p), rms=float(np.sqrt(np.mean(residual**2)))))
        print(
            f"{depth}× matched detail chip ({x},{y}); residual RMS {np.sqrt(np.mean(residual**2)):.2f}",
            flush=True,
        )
        return item

    def region(self, depth, bounds):
        original = self.base(depth, bounds)
        detail = stitch(
            bounds, lambda x, y: self.residual(depth, x, y).astype(np.float32),
            chip=self.chip, overlap=self.overlap,
        )
        if self.crossing:
            from framerudiments.raster_crossing_detail import apply_crossing_luma, extension_weight

            density = SIDE * depth
            cores = [tuple(v * density for v in (a.bounds.x0, a.bounds.y0, a.bounds.x1, a.bounds.y1))
                     for a in self.anchors if a.zoom == depth]
            weight = extension_weight(bounds, cores)
            image = Image.fromarray(apply_crossing_luma(original, detail[..., 0] * weight))
        else:
            image = Image.fromarray(np.uint8(np.clip(np.rint(np.asarray(original, np.float32) + detail), 0, 255)))
        return original, image


@monitored_zoom
def refine_all(engine, draft, out):
    rows = []
    for i, base in enumerate(draft, 1):
        d = base.zoom
        p = out / f"matched-atlas-{d:02d}x-{i:02d}.png"
        bounds = integer_bounds(base.bounds, SIDE * d)
        rect = [
            bounds[0] / (SIDE * d),
            bounds[1] / (SIDE * d),
            (bounds[2] - bounds[0]) / (SIDE * d),
            (bounds[3] - bounds[1]) / (SIDE * d),
        ]
        node = region_id("matched", d, rect)
        parent = region_id(getattr(engine, "monitor_parent_prefix", "swept"), d, base.bounds.xywh())
        with image_node(node, f"{d}× refined atlas {i}", "atlas", d, rect, (parent,)):
            _, image = engine.region(d, bounds)
            atomic_write(p, lambda f: image.save(f, format="PNG", compress_level=3))
            emit_output(image)
        rows.append(dict(zoom=d, file=p.name, world_xywh=rect, sha256=digest(p)))
    save_json(
        out / "atlases.json",
        {
            "prompt": engine.prompt,
            "pixels_per_normal_tile": SIDE,
            "detail_strength": 0.67 if engine.crossing else STRENGTH,
            "detail_pass": engine.version,
            "atlases": rows,
        },
    )


def preview_joins(engine, project, anchors, out):
    flight = SmoothFlight(project)
    # One full 800px model context on each real approach seam. The published
    # sample lives in the chip's inner core, so it doesn't approximate or
    # omit any straddling overlap work from the production grid.
    samples = [("left", flight.start, flight.middle), ("right", flight.middle, flight.end)]
    board = Image.new("RGB", (864, 914), "#171421")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
    names = []
    for j, (branch, t0, t1) in enumerate(samples):
        t, center, _ = min(
            ((i / 60, *flight.at(i / 60)[:2]) for i in range(round(t0 * 60), round(t1 * 60) + 1)),
            key=lambda a: abs(a[2] - 24),
        )
        core = [x for x in anchors if x.zoom == 32][j]
        density = SIDE * 32
        seam = round((core.bounds.x1 if branch == "left" else core.bounds.x0) * density)
        ix = seam // STRIDE
        first_y = ceil((core.bounds.y0 * density - 184) / STRIDE)
        last_y = floor((core.bounds.y1 * density - 184 - 432) / STRIDE)
        if first_y > last_y:
            raise ValueError("The join preview does not fit inside the original tile's vertical bounds.")
        iy = max(first_y, min(last_y, round((center[1] * density - 400) / STRIDE)))
        # Allow up to 432 detail pixels around the anchor, while staying out
        # of the work-chip feather zones. Coordinates are on the same lattice.
        start = max(ix * STRIDE + OVERLAP, min(seam - 216, ix * STRIDE + STRIDE - 432))
        top = iy * STRIDE + 184
        bounds = start, top, start + 432, top + 432
        first, second = engine.region(32, bounds)
        x = np.arange(start, start + 432)
        is_extension = x >= seam if branch == "left" else x < seam
        if not np.any(is_extension) or np.all(is_extension):
            raise ValueError("The comparison crop must straddle the tile join.")
        old = np.asarray(first)
        matched = np.where(is_extension[None, :, None], np.asarray(second), old)
        row = j * 457
        board.paste(first, (0, row + 25))
        board.paste(Image.fromarray(matched), (432, row + 25))
        side = "right" if branch == "left" else "left"
        draw = ImageDraw.Draw(board)
        draw.text((9, row + 3), f"{branch.title()} approach · original extension", fill="white", font=font)
        draw.text((443, row + 3), f"Native 32× detail · extension to {side}", fill="white", font=font)
        offset = seam - start
        for panel in (0, 432):
            draw.line((panel + offset, row + 25, panel + offset, row + 35), fill="#ffdb92", width=2)
            draw.line((panel + offset, row + 447, panel + offset, row + 456), fill="#ffdb92", width=2)
        delta = (matched.astype(np.float32) - old.astype(np.float32))[:, is_extension, :]
        rms = float(np.sqrt(np.mean(delta**2)))
        if rms <= 0 or not np.array_equal(matched[:, ~is_extension], old[:, ~is_extension]):
            raise ValueError(
                "Expected real fine detail in the extension and an untouched original tile sample."
            )
        names.append(
            dict(
                approach=branch,
                frame=round(t * 60),
                depth=32,
                world_pixels=list(bounds),
                extension_residual_rms=rms,
                original_pixels_unchanged=True,
            )
        )
        print(branch, "sample residual RMS", round(rms, 3), flush=True)
    board.save(out / "Knot-32x-detail-matched-joins.jpg", quality=94)
    save_json(out / "join-proof.json", names)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path, required=True)
    cli.add_argument("--draft-atlases", type=Path, required=True)
    cli.add_argument("--project", type=Path, default=Path(__file__).with_name("timeline.json"))
    cli.add_argument("--span-file", type=Path)
    cli.add_argument("--sd-dir", type=Path)
    cli.add_argument("--output-dir", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--preview-joins", action="store_true")
    mode.add_argument("--plan-only", action="store_true")
    detail_mode = cli.add_mutually_exclusive_group()
    detail_mode.add_argument("--strand-detail", action="store_true", help="Use the earlier guarded strand pass.")
    detail_mode.add_argument("--fine-detail-only", action="store_true", help="Use only the legacy fine-detail pass.")
    args = cli.parse_args()
    project = json.loads(args.project.read_text(encoding="utf-8"))
    data = json.loads(args.draft_atlases.read_text(encoding="utf-8"))
    if args.plan_only:
        work = set()
        chip, overlap = (CHIP, OVERLAP) if args.strand_detail or args.fine_detail_only else (CROSSING_CHIP, CROSSING_OVERLAP)
        for a in data["atlases"]:
            x, y, w, h = a["world_xywh"]
            z = a["zoom"]
            work.update(
                (z, i, j) for i, j in intersecting_cells(integer_bounds(Rect(x, y, x + w, y + h), SIDE * z), chip, overlap)
            )
        print(f"{len(work)} distinct model chips at {SIDE} pixels per normal tile.")
        return
    if not all((args.span_file, args.sd_dir, args.output_dir)):
        cli.error("refinement requires --span-file, --sd-dir and --output-dir")
    if args.output_dir.resolve() == args.draft_atlases.parent.resolve():
        cli.error("use a new output folder; do not replace the structure draft")
    writable_probe(args.output_dir)
    anchors = normal_tiles(project, args.assets)
    draft = load_atlases(args.draft_atlases)
    with ExitStack() as stack:
        recipe = ModelRecipe(stack, args.span_file, args.sd_dir, 6)
        engine = AlignedDetail(
            recipe, anchors, draft, data["prompt"], args.output_dir / "detail-cache",
            strand_detail=args.strand_detail, fine_detail_only=args.fine_detail_only,
        )
        engine.monitor_parent_prefix = "swept" if "atlas_plan" in data else "atlas"
        if args.preview_joins:
            preview_joins(engine, project, anchors, args.output_dir)
        else:
            refine_all(engine, draft, args.output_dir)


if __name__ == "__main__":
    main()
