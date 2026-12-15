"""Re-time the Snails flight by apparent screen speed, with a short render shutter."""

import argparse
from dataclasses import dataclass, field
from functools import lru_cache
import json
from math import ceil, floor, pi
from pathlib import Path
from subprocess import PIPE, Popen
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from framerudiments.fractal_camera import CameraTimeline
from framerudiments.asset_ipc import asset_job, frame_output
from framerudiments.video_adapters import finalize_staged_mp4
from framerudiments.raster_coverage import coverage_opacity, pixel_coverage

from render import project, registered_layers, smooth


def travel_fraction(u, ramp=0.18):
    """Integrated smootherstep ends, with constant speed between them."""
    if u < ramp:
        q = u / ramp
        return ramp * q**4 * (2.5 - 3 * q + q * q) / (1 - ramp)
    if u > 1 - ramp:
        return 1 - travel_fraction(1 - u, ramp)
    return (u - ramp / 2) / (1 - ramp)


class SmoothFlight:
    def __init__(self, config):
        self.before = CameraTimeline(config)
        self.start, self.middle, self.end = (config[k] for k in ("pan_start", "pan_midpoint", "pan_end"))
        self.first = np.array(self.before.path_at(self.start)[0])
        self.last = np.array(self.before.path_at(self.end)[0])
        self.samples = np.linspace(0.0, 1.0, 16385)
        s = self.samples
        z = 32 / 4 ** np.sin(pi * s) ** 2
        center_rate = 6 * s * (1 - s) * np.linalg.norm(self.last - self.first)
        ln_zoom_rate = np.log(4.0) * pi * np.sin(2 * pi * s)
        speed = np.hypot(z * center_rate, 0.32 * ln_zoom_rate)
        length = np.r_[0.0, np.cumsum(speed[1:] + speed[:-1])]
        self.distance = length / length[-1]
        self.anchor = np.array(config["left_anchor"])

    def at(self, t):
        if t <= self.start:
            # Exact form of the sampled opening camera keys. Smooth acceleration
            # in log zoom, cruise, then brake at 32x with no framing change.
            frame = max(0.0, (t - 0.6) * 60)
            if frame < 16:
                u = frame / 16
                levels = 16 * (u**3 - 0.5 * u**4) / 48
            elif frame <= 236:
                levels = (frame - 8) / 48
            elif frame < 260:
                u = (frame - 236) / 24
                levels = (236 - 8 + 24 * (u - u**3 + 0.5 * u**4)) / 48
            else:
                levels = 5.0
            z = 2**levels
            p = self.anchor + (0.5 - self.anchor) / z
            return p, z, t
        if t >= self.end:
            return self.last, 32.0, t
        q = (t - self.start) / (self.end - self.start)
        s = (
            0.5
            if abs(t - self.middle) < 1e-12
            else float(np.interp(travel_fraction(q), self.distance, self.samples))
        )
        z = 32 / 4 ** np.sin(pi * s) ** 2
        u = s * s * (3 - 2 * s)
        p = (1 - u) * self.first + u * self.last
        return p, float(z), self.start + s * (self.end - self.start)


@dataclass
class StableTexture:
    tile: Image.Image
    levels: dict = field(default_factory=dict)

    def sample(self, rect, roi):
        x, y, w, _ = rect
        a, b, c, d = roi
        if min(w, self.tile.width) < 1:
            return np.asarray(self.mip(1).getpixel((4, 4)), dtype=np.float32)[None, None, :]
        if x == 0 and y == 0 and w == c and w == d and not a and not b:
            return np.asarray(self.tile.resize((c, d), Image.Resampling.LANCZOS))
        width = self.tile.width
        while width // 2 >= max(w, 8):
            width //= 2
        tex = self.mip(width)
        q = width / w
        # Keep the exact fractional transform when ROI edges round to pixel
        # boundaries. Padding, rather than clipping the source box, avoids a
        # one-pixel change in apparent scale every time a tile edge moves.
        box = ((a - x) * q + 4, (b - y) * q + 4, (c - x) * q + 4, (d - y) * q + 4)
        return np.asarray(tex.resize((c - a, d - b), Image.Resampling.LANCZOS, box=box))

    def mip(self, width):
        if width not in self.levels:
            image = (
                self.tile
                if width == self.tile.width
                else self.tile.resize((width, width), Image.Resampling.BOX)
            )
            a = np.pad(np.asarray(image), ((4, 4), (4, 4), (0, 0)), mode="edge")
            self.levels[width] = Image.fromarray(a)
        return self.levels[width]


def compose(layers, textures, side, center, zoom, bg):
    rects = [project(layer.bounds, center, zoom, side) for layer in layers]
    opacities = [coverage_opacity(rect, (side, side)) for rect in rects]
    base = max((i for i, alpha in enumerate(opacities) if alpha >= 1 - 1e-12), default=-1)
    if base < 0:
        out = bg().astype(np.float32)
    else:
        out = textures[base].sample(rects[base], (0, 0, side, side)).astype(np.float32)
    for i in range(base + 1, len(rects)):
        x, y, w, h = rects[i]
        a, b, c, d = max(0, floor(x)), max(0, floor(y)), min(side, ceil(x + w)), min(side, ceil(y + h))
        alpha = opacities[i]
        if not alpha or a >= c or b >= d:
            continue
        wx, wy = pixel_coverage(a, c, x, w), pixel_coverage(b, d, y, h)
        px = np.arange(a, c, dtype=np.float32) + 0.5 - x
        py = np.arange(b, d, dtype=np.float32) + 0.5 - y
        ex = smooth(np.minimum(px, w - px) / max(1, w * 0.1))
        ey = smooth(np.minimum(py, h - py) / max(1, h * 0.1))
        feather = 1 - smooth((alpha - 0.84) / 0.16)
        weight = np.float32(smooth(alpha)) * wy[:, None] * wx[None, :]
        weight *= 1 - feather * (1 - ey[:, None] * ex[None, :])
        patch = out[b:d, a:c]
        patch += weight[..., None] * (textures[i].sample(rects[i], (a, b, c, d)) - patch)
    return out


def _fixed_zoom_compositor(layers):
    """Use the standalone renderer only for a cover plus a single depth chain."""
    from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile

    depths = [round(1 / layer.bounds.side) for layer in layers]
    if not depths or 1 not in depths or len(depths) != len(set(depths)):
        return None
    return AtlasCompositor.fixed_zoom(
        RegisteredTile(Rect(b.x, b.y, b.x + b.side, b.y + b.side), depth, layer.texture, core=True)
        for layer, b, depth in zip(layers, (layer.bounds for layer in layers), depths, strict=True)
    )


@asset_job("zoom-flight-render")
def render(args, config, flight, layers):
    side, fps, frames = (config[k] for k in ("width", "fps", "frame_count"))
    path = args.output.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if args.underlay:
        layers = [tile for tile in layers if tile.bounds.side < 1]
    tex = [StableTexture(tile.texture) for tile in layers]
    atlas = None
    fixed = None
    if not args.atlas_manifest and not args.underlay:
        from framerudiments.raster_pan_atlas import viewport

        fixed = _fixed_zoom_compositor(layers)
    intro_atlas = None
    native_sweep = persistent = False
    extensions_from = getattr(args, "extensions_from", None)
    join_manifest = getattr(args, "join_manifest", None)
    if join_manifest and not args.atlas_manifest:
        raise ValueError("Shared joins require the swept pan atlas.")
    if join_manifest and extensions_from is None:
        extensions_from = flight.start
    if args.atlas_manifest:
        from generate_atlases import load_atlases

        from framerudiments.raster_pan_atlas import (
            AtlasCompositor,
            Rect,
            RegisteredTile,
            swept_pan_tile_opacity,
            viewport,
        )

        registered = [
            RegisteredTile(
                Rect(
                    layer.bounds.x,
                    layer.bounds.y,
                    layer.bounds.x + layer.bounds.side,
                    layer.bounds.y + layer.bounds.side,
                ),
                round(1 / layer.bounds.side),
                layer.texture,
                core=True,
            )
            for layer in layers
        ]
        extension = load_atlases(args.atlas_manifest, require_matched_detail=not args.allow_structure_draft)
        from native_pan_sweep import (
            NATIVE_PASS, PREVIOUS_NATIVE_PASS, detail_zoom_at, persistent_plan, reveal_opacity,
        )

        manifest = json.loads(args.atlas_manifest.read_text(encoding="utf8"))
        persistent = manifest.get("detail_pass") == NATIVE_PASS
        native_sweep = persistent or manifest.get("detail_pass") == PREVIOUS_NATIVE_PASS
        if native_sweep:
            if join_manifest:
                raise ValueError("A full native sweep cannot be combined with local join patches.")
            extensions_from = flight.start if extensions_from is None else extensions_from
        if join_manifest:
            from shared_pan_joins import load_shared_joins

            extension.extend(load_shared_joins(join_manifest))
        if extensions_from is not None and not persistent:
            intro_atlas = AtlasCompositor(registered)
        if persistent:
            from framerudiments.raster_pan_atlas import projected_tile_opacity

            covered = {tile.zoom for tile in extension}
            xywh = manifest["atlas_plan"]["source_xywh"]
            bounds = Rect(xywh[0], xywh[1], xywh[0] + xywh[2], xywh[1] + xywh[3])
            needed, poses = persistent_plan(config, flight, [(tile.zoom, tile.bounds) for tile in registered])
            if covered != set(needed.output_depths) or any(not bounds.contains(viewport(p, z)) for p, z in poses):
                raise ValueError("Persistent atlas does not cover this camera timeline. Regenerate the atlas.")
            floor = min(covered)

            def opacity(detail_zoom, depth):
                if depth in covered:
                    return reveal_opacity(detail_zoom, depth, floor)
                return projected_tile_opacity(detail_zoom, depth)

            atlas = AtlasCompositor(
                [*extension, *(tile for tile in registered if tile.zoom not in covered)],
                opacity=opacity, soft_core_edges=True, continuous_sampling=True,
            )
        elif native_sweep:
            covered = {tile.zoom for tile in extension}
            # Do not reinsert independently-generated anchors into a shared
            # depth. They remain available for the intro and endpoint holds.
            fallback = [tile for tile in registered if tile.zoom not in covered]
            atlas = AtlasCompositor([*extension, *fallback], opacity=swept_pan_tile_opacity)
        elif intro_atlas is not None and extension:
            atlas = AtlasCompositor([*extension, *registered], opacity=swept_pan_tile_opacity)
        else:
            atlas = AtlasCompositor([*extension, *registered])

    def centred_transform(source, old, new):
        pc, z0 = old
        p, z1 = new
        ratio = z0 / z1
        left, top = side * (0.5 + (p - pc) * z0 - 0.5 * ratio)
        pad = int(ceil(max(0.0, -left, -top, left + side * ratio - side, top + side * ratio - side))) + 3
        if np.isclose(ratio, 1, atol=1e-10, rtol=0) and abs(left) < 1e-7 and abs(top) < 1e-7:
            return source
        image = Image.fromarray(np.pad(source, ((pad, pad), (pad, pad), (0, 0)), mode="edge"))
        return np.asarray(
            image.transform(
                (side, side),
                Image.Transform.AFFINE,
                (ratio, 0, left + pad, 0, ratio, top + pad),
                Image.Resampling.BICUBIC,
            )
        )

    deccmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(args.underlay),
        "-vf",
        "scale=in_color_matrix=bt709:in_range=tv:out_range=full",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-threads",
        "2",
        "pipe:1",
    ]
    enccmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{side}x{side}",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-maxrate",
        "9M",
        "-bufsize",
        "9M",
        "-vf",
        "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-movflags",
        "+faststart",
    ]
    with TemporaryDirectory(prefix=".smooth-flight-", dir=path.parent) as workdir:
        tmp = Path(workdir)
        probe = tmp / "probe"
        probe.write_text("ready")
        if probe.read_text() != "ready":
            raise OSError("Output folder is not writable.")
        probe.replace(tmp / "probe-ok")
        (tmp / "probe-ok").unlink()
        movie = tmp / "smooth.mp4"
        with Popen([*enccmd, str(movie)], stdin=PIPE) as enc:
            dec = Popen(deccmd, stdout=PIPE) if args.underlay else None
            source_index = -1

            @lru_cache(maxsize=4)
            def input_frame(i):
                nonlocal source_index
                if not dec or i < source_index:
                    raise ValueError("Underlay must match the original 799-frame timeline.")
                raw = None
                while source_index < i:
                    raw = dec.stdout.read(side * side * 3)
                    if len(raw) != side * side * 3:
                        raise ValueError("Underlay ended early or has an incorrect size.")
                    source_index += 1
                return np.frombuffer(raw, dtype=np.uint8).reshape(side, side, 3)

            @lru_cache(maxsize=3)
            def draw(t):
                p, z, old_t = flight.at(t)

                def background():
                    if dec is None:
                        raise ValueError("Camera left the generated cover; no underlay was supplied.")
                    i = min(frames - 1, max(0, round(old_t * fps)))
                    return centred_transform(input_frame(i), flight.before.path_at(i / fps), (p, z))

                if atlas is not None:
                    if persistent:
                        return atlas.draw(
                            viewport(p, z), (side, side), z, background,
                            detail_zoom=detail_zoom_at(flight, t, z),
                        )
                    compositor = intro_atlas if intro_atlas is not None and t < extensions_from else atlas
                    # At each exact 32x endpoint keep the original anchor.
                    # The shared window takes over during motion, across both
                    # sides of the previous join, in either direction.
                    weight = smooth(32 - z) if join_manifest or native_sweep else 1.0
                    view = viewport(p, z)
                    if native_sweep and compositor is atlas and weight < 1:
                        # Blend the entire image at the anchors, never a
                        # rectangle or a clipping-derived weight within it.
                        old = intro_atlas.draw(view, (side, side), z, background)
                        if weight <= 0:
                            return old
                        new = atlas.draw(view, (side, side), z, background)
                        return old + weight * (new - old)
                    return compositor.draw(view, (side, side), z, background, join_strength=weight)
                if fixed is not None:
                    return fixed.draw(viewport(p, z), (side, side), z, background)
                return compose(layers, tex, side, p, z, background)

            marks = getattr(flight, "sharp_frames", {0, round(flight.start * fps), round(flight.end * fps)})
            try:
                for i in range(frames):
                    t = i / fps
                    if i in marks:
                        frame = draw(t)
                    else:
                        # Three genuine camera poses across a 216Â° shutter;
                        # no optical flow, repeated frames or global blur.
                        a, b, c = (
                            draw(min((frames - 1) / fps, max(0.0, (i + off) / fps)))
                            for off in (-0.30, 0.0, 0.30)
                        )
                        frame = 0.25 * a + 0.5 * b + 0.25 * c
                    pixels = np.uint8(np.clip(np.rint(frame), 0, 255))
                    frame_output(pixels, i)
                    enc.stdin.write(pixels.tobytes())
                    if i % 120 == 0:
                        print(f"Frame {i} / {frames}", flush=True)
            finally:
                enc.stdin.close()
                if dec:
                    if dec.poll() is None:
                        dec.terminate()
                    dec.stdout.close()
                    dec.wait()
            if enc.wait():
                raise RuntimeError("FFmpeg did not encode the flight.")
        finalize_staged_mp4(movie, path, width=side, height=side, fps=fps, frames=frames)


def verify(config, flight):
    side = config["width"]
    times = np.linspace(flight.start, flight.end, 403)
    for label, fn in (("original", flight.before.path_at), ("smoothed", lambda t: flight.at(t)[:2])):
        poses = [fn(t) for t in times]
        xy = np.array([p for p, _ in poses])
        zz = np.array([z for _, z in poses])
        speeds = (
            np.hypot(np.linalg.norm(np.diff(xy, axis=0), axis=1) * zz[:-1], 0.32 * np.diff(np.log(zz))) * side
        )
        assert (
            np.all(np.diff(xy[:, 0]) > 0) and np.all(np.diff(zz[:202]) < 0) and np.all(np.diff(zz[201:]) > 0)
        )
        print(
            label,
            "central speed variation",
            round(float(np.std(speeds[85:-85]) / np.mean(speeds[85:-85])), 4),
            flush=True,
        )
    assert all(flight.at(t)[1] == z for t, z in [(flight.start, 32), (flight.middle, 8), (flight.end, 32)])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path, default=Path(__file__).with_name("timeline.json"))
    cli.add_argument("--assets", type=Path)
    cli.add_argument("--join-manifest", type=Path, help="Use independently generated shared 32x join regions.")
    cli.add_argument("--underlay", type=Path)
    cli.add_argument(
        "--atlas-manifest", type=Path, help="Extended depth coverage; opacity uses projected normal tile size"
    )
    cli.add_argument(
        "--allow-structure-draft", action="store_true", help="Explicitly allow a lower-detail preview"
    )
    cli.add_argument("--output", type=Path)
    cli.add_argument("--verify-timeline", action="store_true")
    args = cli.parse_args()
    config = json.loads(args.project.read_text(encoding="utf-8"))
    flight = SmoothFlight(config)
    verify(config, flight)
    if not args.verify_timeline:
        if not args.assets or not args.output:
            cli.error("rendering requires --assets and --output")
        render(args, config, flight, registered_layers(config, args.assets))


if __name__ == "__main__":
    main()
