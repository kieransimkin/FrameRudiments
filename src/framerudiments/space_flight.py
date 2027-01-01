"""Deterministic local, survey-driven perspective camera. No archive I/O at render time."""

from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
from hashlib import sha256
from math import cos, exp, hypot, log, radians, sin, tan
from pathlib import Path

from PIL import Image, ImageColor

from .fractal_camera import CAMERA_CLOCKS, CAMERA_EASINGS, CAMERA_MODES, DEFAULT_CAMERA_EASING, CameraTimeline, _centered_track, _eased
from .io import fields, number, parse_json

SPACE_DEFAULTS = dict(
    space_x=0,
    space_y=0,
    space_z=0,
    space_yaw=0,
    space_pitch=0,
    space_roll=0,
    space_fov=1,
    space_plate=0,
    space_stars=1,
    space_galaxies=1,
)
SPACE_BOUNDS = dict(
    space_x=(-1e16, 1e16),
    space_y=(-1e16, 1e16),
    space_z=(-1e16, 1e16),
    space_yaw=(-360, 360),
    space_pitch=(-89.9, 89.9),
    space_roll=(-360, 360),
    space_fov=(0.001, 140),
    space_plate=(0, 1),
    space_stars=(0, 1),
    space_galaxies=(0, 1),
)
SPACE_FIELDS = frozenset(SPACE_DEFAULTS) | {"space_survey", "space_timeline", "space_photo_redshifts"}


def _check_ref(ref):
    fields(ref, {"path", "sha256"}, "survey asset")
    path, digest = ref.get("path"), ref.get("sha256")
    if not isinstance(path, str) or not path or "\0" in path or "://" in path:
        raise ValueError("survey asset requires a local path")
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("survey asset requires lowercase SHA-256")


def _asset(ref, base):
    _check_ref(ref)
    p = Path(ref["path"])
    if not p.is_absolute() and base is None:
        raise ValueError("relative survey asset requires the project asset directory")
    p = p if p.is_absolute() else base / p
    payload = p.read_bytes()
    if sha256(payload).hexdigest() != ref["sha256"]:
        raise ValueError(f"survey asset SHA-256 mismatch: {p.name}")
    return p, payload


def _value(key, value):
    return number(value, key, minimum=SPACE_BOUNDS[key][0], maximum=SPACE_BOUNDS[key][1])


def validate_space_flight(config, input_count=1):
    fields(config, SPACE_FIELDS | {"id", "type", "inputs", "opacity"}, "space_flight")
    if input_count != 1:
        raise ValueError("space_flight needs one canvas-size input")
    _check_ref(config.get("space_survey"))
    for key, default in SPACE_DEFAULTS.items():
        _value(key, config.get(key, default))
    number(config.get("opacity", 1), "space_flight opacity", minimum=0, maximum=1)
    if type(config.get("space_photo_redshifts", False)) is not bool:
        raise ValueError("space_photo_redshifts must be boolean")
    if "space_timeline" in config:
        SpaceTimeline(config)


def space_descriptors(config, *, input_count=1):
    validate_space_flight(config, input_count)
    rows = {
        key: dict(
            type="number",
            value=config.get(key, default),
            default=default,
            range=list(SPACE_BOUNDS[key]),
            animatable=True,
            active=True,
            units=(
                "degrees"
                if key in ("space_fov", "space_yaw", "space_pitch", "space_roll")
                else "render_units"
                if key in ("space_x", "space_y", "space_z")
                else "ratio"
            ),
            interpolation="geometric" if key == "space_fov" else "linear",
        )
        for key, default in SPACE_DEFAULTS.items()
    }
    rows["opacity"] = dict(
        type="number",
        value=config.get("opacity", 1),
        default=1,
        range=[0, 1],
        animatable=True,
        active=True,
        interpolation="linear",
        units="ratio",
    )
    return rows


class SpaceTimeline:
    """Sample sparse 3D poses by the host's beat/source/output clock."""

    def __init__(self, config):
        timeline = config["space_timeline"]
        fields(timeline, {"clock", "mode", "easing", "keyframes"}, "space timeline")
        self.clock = timeline.get("clock", "output_seconds")
        self.mode = timeline.get("mode", "hold")
        easing = timeline.get("easing", DEFAULT_CAMERA_EASING)
        self.independent=easing==DEFAULT_CAMERA_EASING
        if not isinstance(self.clock, str) or self.clock not in CAMERA_CLOCKS:
            raise ValueError("unknown space timeline clock")
        if self.mode not in CAMERA_MODES or easing not in CAMERA_EASINGS:
            raise ValueError("unknown space timeline mode or easing")
        keys = timeline.get("keyframes")
        if not isinstance(keys, list) or not 2 <= len(keys) <= 256:
            raise ValueError("space timeline needs 2..256 keyframes")
        self.times, self.keys, self.eases, self.channels = [], [], [], set()
        pose = {key: config.get(key, default) for key, default in SPACE_DEFAULTS.items()}
        initial_pose=pose.copy()
        sparse={k:[] for k in SPACE_DEFAULTS}
        for row in keys:
            fields(row, SPACE_DEFAULTS.keys() | {"at", "easing"}, "space keyframe")
            at = number(row.get("at"), "space keyframe time", minimum=-1e6, maximum=1e6)
            if self.times and at - self.times[-1] < 1e-6:
                raise ValueError("space keyframe times must strictly increase")
            ease = row.get("easing", easing)
            if ease not in CAMERA_EASINGS:
                raise ValueError("unknown space keyframe easing")
            for key in row.keys() & SPACE_DEFAULTS.keys():
                self.channels.add(key)
                pose[key] = _value(key, row[key])
                sparse[key].append((at,pose[key] if key=="space_fov" else (pose[key],),ease))
            self.times.append(at)
            self.keys.append(pose.copy())
            self.eases.append(ease)
        if not self.channels:
            raise ValueError("space timeline needs at least one camera or layer channel")
        if self.independent:
            self.tracks={}
            for key in self.channels:
                rows=sparse[key]
                if rows[0][0]>self.times[0]:
                    v=initial_pose[key]
                    rows.insert(0,(self.times[0],v if key=="space_fov" else (v,),self.eases[0]))
                self.tracks[key]=_centered_track(rows,logarithmic=key=="space_fov")

    def values(self, context):
        t = number(getattr(context, CAMERA_CLOCKS[self.clock], None), "space timeline time")
        start, end = self.times[0], self.times[-1]
        if t >= end and self.mode != "hold":
            cycles, part = divmod(t - start, end - start)
            t = start + (end - start - part if self.mode == "ping_pong" and cycles % 2 else part)
        if self.independent:
            result={}
            for key,track in self.tracks.items():
                v=CameraTimeline._track_at(track,t,False,logarithmic=key=="space_fov")
                result[key]=v if key=="space_fov" else v[0]
            return result
        if t <= start or t >= end:
            pose = self.keys[0 if t <= start else -1]
            return {key: pose[key] for key in self.channels}
        index = bisect_right(self.times, t) - 1
        fraction = _eased(
            (t - self.times[index]) / (self.times[index + 1] - self.times[index]), self.eases[index]
        )
        a, b = self.keys[index : index + 2]
        return {
            key: (
                a[key] * exp(fraction * log(b[key] / a[key]))
                if key == "space_fov"
                else a[key] + fraction * (b[key] - a[key])
            )
            for key in self.channels
        }


@lru_cache(maxsize=1)
def _quadrature():
    import numpy as np

    return np.polynomial.legendre.leggauss(32)


def comoving_pc(redshift, *, h0=67.4, omega_m=0.315):
    """Flat matter+Lambda FLRW line-of-sight comoving distance, not light travel time."""
    import numpy as np

    x, w = _quadrature()
    z = np.atleast_1d(np.asarray(redshift, dtype=np.float64))
    if np.any(~np.isfinite(z) | (z <= 0) | (z > 20)):
        raise ValueError("space redshift must be in (0,20]")
    if not 0 < h0 or not 0 < omega_m <= 1:
        raise ValueError("space cosmology requires H0 > 0 and 0 < omega_m <= 1")
    out = np.empty_like(z)
    for i in range(0, len(z), 8192):
        chunk = z[i : i + 8192]
        integ = (1 + chunk[:, None] * (x + 1) * 0.5) ** 3
        out[i : i + len(chunk)] = (
            (299792.458e6 / h0) * chunk * 0.5 * np.sum(w / np.sqrt(omega_m * integ + (1 - omega_m)), axis=1)
        )
    return out


def sky_directions(ra, dec, center):
    """ICRS spherical directions in the viewing basis: screen west, north, forward."""
    import numpy as np

    a, d = np.radians(np.asarray(ra) - center[0]), np.radians(dec)
    d0 = radians(center[1])
    return np.stack(
        (
            -np.cos(d) * np.sin(a),
            np.sin(d) * cos(d0) - np.cos(d) * np.cos(a) * sin(d0),
            np.sin(d) * sin(d0) + np.cos(d) * np.cos(a) * cos(d0),
        ),
        axis=-1,
    )


def _camera_basis(config):
    import numpy as np

    yaw, pitch, roll = (radians(config.get(f"space_{key}", 0)) for key in ("yaw", "pitch", "roll"))
    forward = np.array([sin(yaw) * cos(pitch), sin(pitch), cos(yaw) * cos(pitch)])
    right = np.array([cos(yaw), 0, -sin(yaw)])
    up = np.cross(forward, right)
    return right * cos(roll) + up * sin(roll), up * cos(roll) - right * sin(roll), forward


def perspective(points, size, config):
    """Camera-relative float64 projection with horizontal FOV and square pixels."""
    import numpy as np

    position = np.array([config.get(f"space_{key}", 0) for key in "xyz"], dtype=np.float64)
    right, up, forward = _camera_basis(config)
    offset = points - position
    depth = np.einsum("ij,j->i", offset, forward)
    focal = size[0] / (2 * tan(radians(config.get("space_fov", 1)) / 2))
    scale = focal / np.where(depth > 0, depth, 1)
    x = size[0] * 0.5 + np.einsum("ij,j->i", offset, right) * scale
    y = size[1] * 0.5 - np.einsum("ij,j->i", offset, up) * scale
    return x, y, depth, focal


def _read_image(ref, base):
    from io import BytesIO

    _, raw = _asset(ref, base)
    with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as im:
        return im.convert("RGBA")


class SpaceSurvey:
    """Pinned image assets and physical distances; display scaling is separate."""

    def __init__(self, ref, *, base=None):
        import numpy as np

        path, raw = _asset(ref, Path(base) if base is not None else None)
        data = parse_json(raw.decode("utf-8"))
        fields(
            data,
            {
                "schema",
                "center",
                "distance_mode",
                "scale_pc",
                "cosmology",
                "sources",
                "objects",
                "plate",
                "atlas",
            },
            "space survey",
        )
        if data.get("schema") != "framerudiments.space-survey.v1":
            raise ValueError("unknown space survey schema")
        center = data.get("center")
        if not isinstance(center, list) or len(center) != 2:
            raise ValueError("space survey needs an ICRS center [RA, Dec]")
        self.center = (
            number(center[0], "center RA", minimum=0, maximum=360),
            number(center[1], "center Dec", minimum=-90, maximum=90),
        )
        self.distance_mode = data.get("distance_mode", "compressed")
        if self.distance_mode not in ("compressed", "physical"):
            raise ValueError("space distance mode must be compressed or physical")
        self.scale_pc = number(data.get("scale_pc", 100), "space scale pc", minimum=1e-6, maximum=1e12)
        cosmo = data.get("cosmology", {})
        fields(cosmo, {"h0", "omega_m"}, "space cosmology")
        h0 = number(cosmo.get("h0", 67.4), "H0", minimum=10, maximum=200)
        omega = number(cosmo.get("omega_m", 0.315), "omega_m", minimum=0.01, maximum=1)
        self.sources = data.get("sources")
        if not isinstance(self.sources, dict) or not self.sources:
            raise ValueError("space survey needs named source provenance")
        self.atlas = _read_image(data["atlas"], path.parent) if "atlas" in data else None
        self.plate, self.plate_fov = None, None
        if "plate" in data:
            plate = data["plate"]
            fields(plate, {"asset", "fov"}, "registered sky plate")
            self.plate_fov = number(plate.get("fov"), "plate horizontal FOV", minimum=0.001, maximum=140)
            self.plate = _read_image(plate.get("asset"), path.parent)
        self.ids, modes, coords, radial, colours, diameters, alphas, self.sprites = (
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            {},
        )
        objects = data.get("objects")
        if not isinstance(objects, list) or not objects:
            raise ValueError("space survey requires objects")
        seen = set()
        redshift_indices = []
        for index, row in enumerate(objects):
            fields(
                row,
                {
                    "id",
                    "source",
                    "ra",
                    "dec",
                    "kind",
                    "distance_pc",
                    "redshift",
                    "uncertainty_pc",
                    "colour",
                    "diameter_arcsec",
                    "brightness",
                    "rect",
                },
                "survey object",
            )
            identity = row.get("id")
            typ = row.get("kind")
            if not isinstance(identity, str) or not identity or identity in seen:
                raise ValueError("space survey object IDs must be nonempty and unique")
            if not isinstance(row.get("source"), str) or row["source"] not in self.sources:
                raise ValueError("space object missing source provenance")
            seen.add(identity)
            self.ids.append(identity)
            if typ == "parallax" and "redshift" not in row:
                distance = number(row.get("distance_pc"), "stellar distance pc", minimum=0.00001, maximum=1e8)
                if "uncertainty_pc" in row:
                    number(row["uncertainty_pc"], "stellar distance uncertainty", minimum=0)
                mode = 0
            elif typ in ("specz", "photoz") and not {"distance_pc", "uncertainty_pc"} & row.keys():
                distance = number(row.get("redshift"), "cosmological redshift", minimum=1e-9, maximum=20)
                redshift_indices.append(index)
                mode = 1 if typ == "specz" else 2
            else:
                raise ValueError("space object requires either a stellar distance or a classified redshift")
            modes.append(mode)
            radial.append(distance)
            coords.append(
                (
                    number(row.get("ra"), "RA", minimum=0, maximum=360),
                    number(row.get("dec"), "Dec", minimum=-90, maximum=90),
                )
            )
            colours.append(ImageColor.getrgb(row.get("colour", "#f2eee9"))[:3])
            diameters.append(
                number(
                    row.get("diameter_arcsec", 2 if mode == 0 else 5),
                    "display angular diameter",
                    minimum=0.01,
                    maximum=3600,
                )
            )
            alphas.append(number(row.get("brightness", 1), "display brightness", minimum=0, maximum=1))
            if "rect" in row:
                rect = row["rect"]
                if (
                    self.atlas is None
                    or not isinstance(rect, list)
                    or len(rect) != 4
                    or any(type(v) is not int for v in rect)
                ):
                    raise ValueError("space texture needs an atlas and an integer pixel rectangle")
                x0, y0, x1, y1 = rect
                if not (0 <= x0 < x1 <= self.atlas.width and 0 <= y0 < y1 <= self.atlas.height):
                    raise ValueError("space texture rectangle is outside atlas")
                self.sprites[index] = tuple(rect)
        self.modes = np.array(modes)
        self.distances_pc = np.array(radial, dtype=np.float64)
        self.distances_pc[redshift_indices] = comoving_pc(
            self.distances_pc[redshift_indices], h0=h0, omega_m=omega
        )
        radial_render = self.distances_pc / self.scale_pc
        if self.distance_mode == "compressed":
            radial_render = np.arcsinh(radial_render)
        self.render_radii = radial_render
        ra, dec = np.asarray(coords).T
        self.points = sky_directions(ra, dec, self.center) * radial_render[:, None]
        self.colours = np.asarray(colours, dtype=np.uint8)
        self.has_sprite = np.array([i in self.sprites for i in range(len(colours))])
        self.widths = np.array(diameters) * np.pi / 648000
        self.alphas = np.array(alphas)

    def render(self, size, config):
        import numpy as np

        width, height = size
        result = Image.new("RGBA", size)
        plate = config.get("space_plate", 0)
        if plate and self.plate is not None:
            # Image is an observer-view dissolve, not a translated 3D wall.
            expected_fov = config.get("space_fov", 1)
            ratio = tan(radians(expected_fov) / 2) / tan(radians(self.plate_fov) / 2)
            sample = self.plate.width * ratio / width
            p = self.plate.transform(
                size,
                Image.Transform.AFFINE,
                (
                    sample,
                    0,
                    (self.plate.width - width * sample) / 2,
                    0,
                    sample,
                    (self.plate.height - height * sample) / 2,
                ),
                Image.Resampling.BICUBIC,
            )
            if plate < 1:
                p.putalpha(p.getchannel("A").point(lambda x: round(x * plate)))
            result.alpha_composite(p)
        if plate == 1 and self.plate is not None:
            return result
        x, y, z, focal = perspective(self.points, size, config)
        # Billboards retain observed angular size at the observer and grow in
        # perspective. Near fade prevents a slice from suddenly filling frame.
        depths = np.maximum(z, 1e-12)
        factor = self.render_radii / depths
        half_diagonal = hypot(width, height) * 0.5
        raw_radii = self.widths * focal * factor * 0.5
        radii = np.clip(raw_radii, 0.55, half_diagonal * 0.9)
        weights = self.alphas * np.clip((half_diagonal * 0.9 - raw_radii) / (half_diagonal * 0.35), 0, 1)
        weights *= np.where(self.modes == 0, config.get("space_stars", 1), config.get("space_galaxies", 1))
        weights *= 1 - plate if self.plate is not None else 1
        extents = np.where(self.modes == 0, np.minimum(64, radii * 2.6), radii)
        visible = (
            (z > 0)
            & (x + extents >= 0)
            & (x - extents < width)
            & (y + extents >= 0)
            & (y - extents < height)
            & (weights > 1 / 255)
            & ((self.modes != 2) | config.get("space_photo_redshifts", False))
        )
        # Photographed postage stamps are worthwhile only when the display
        # resolves them. Fade between raster and subpixel light instead of
        # resampling thousands of postage stamps smaller than the seeing disk.
        detail = np.where(
            self.has_sprite,
            np.clip((radii - 5) / 3, 0, 1),
            np.where(self.modes == 0, np.clip((radii - 1.2) / 1.2, 0, 1), 0),
        )
        tiny = np.flatnonzero(visible & (detail < 1))
        if tiny.size:
            glow = weights[tiny] * (1 - detail[tiny])
            _unresolved(result, x[tiny], y[tiny], self.colours[tiny], glow)
        indices = np.flatnonzero(visible & (detail > 0))
        for i in indices[np.argsort(-z[indices], kind="stable")]:
            px, py, r, a = x[i], y[i], radii[i], weights[i] * detail[i]
            if self.has_sprite[i]:
                sprite = self.atlas.crop(self.sprites[i])
                scale = 2 * r / max(sprite.size)
                sprite = sprite.resize(
                    tuple(max(1, round(n * scale)) for n in sprite.size), Image.Resampling.BICUBIC
                )
                if a < 0.999:
                    sprite.putalpha(sprite.getchannel("A").point(_alpha_lut(round(a * 255))))
                sx, sy = round(px - sprite.width / 2), round(py - sprite.height / 2)
                result.alpha_composite(sprite, (sx, sy))
            else:
                # Display PSF, not stellar physical diameter.
                _star(result, px, py, r, tuple(map(int, self.colours[i])), a)
        return result


def _unresolved(canvas, x, y, colours, weights):
    """Bilinear subpixel light splats, accumulated in premultiplied space."""
    import numpy as np

    width, height = canvas.size
    px, py = np.floor(x - 0.5).astype(np.int64), np.floor(y - 0.5).astype(np.int64)
    fx, fy = x - 0.5 - px, y - 0.5 - py
    pixels, rgba = [], []
    colour = colours.astype(np.float32)
    for dx, dy, w in (
        (0, 0, (1 - fx) * (1 - fy)),
        (1, 0, fx * (1 - fy)),
        (0, 1, (1 - fx) * fy),
        (1, 1, fx * fy),
    ):
        ix, iy = px + dx, py + dy
        good = (ix >= 0) & (ix < width) & (iy >= 0) & (iy < height)
        value = np.asarray(w[good] * weights[good], dtype=np.float32)
        pixels.append((iy[good] * width + ix[good]))
        rgba.append(np.column_stack((colour[good] * value[:, None], value * 255)))
    locations, inverse = np.unique(np.concatenate(pixels), return_inverse=True)
    if not len(locations):
        return
    light = np.zeros((len(locations), 4), dtype=np.float32)
    np.add.at(light, inverse, np.concatenate(rgba))
    alpha = np.clip(light[:, 3], 0, 255)
    output = np.zeros((width * height, 4), dtype=np.uint8)
    output[locations, :3] = np.rint(
        np.clip(light[:, :3] * 255 / np.maximum(alpha[:, None], 1e-8), 0, 255)
    ).astype(np.uint8)
    output[locations, 3] = np.rint(alpha).astype(np.uint8)
    canvas.alpha_composite(Image.fromarray(output.reshape(height, width, 4)))


@lru_cache(maxsize=256)
def _alpha_lut(alpha):
    return [round(k * alpha / 255) for k in range(256)]


@lru_cache(maxsize=128)
def _star_mask(width):
    import numpy as np

    pt = np.linspace(-2, 2, width, dtype=np.float32)
    radius = pt[:, None] ** 2 + pt[None, :] ** 2
    return Image.fromarray(np.uint8(np.minimum(1, np.exp(-4 * radius) + 0.27 * np.exp(-radius)) * 255))


def _star(canvas, x, y, radius, rgb, alpha):
    w = min(127, max(5, round(radius * 5))) | 1
    sprite = Image.new("RGBA", (w, w), rgb)
    sprite.putalpha(_star_mask(w).point(_alpha_lut(round(alpha * 255))))
    canvas.alpha_composite(sprite, (round(x - w / 2), round(y - w / 2)))


def register_space_assets(project, spec):
    """Include the survey and its textures in the normal render input ledger."""
    if not isinstance(spec, dict) or not isinstance(spec.get("nodes"), list):
        return  # The graph schema validator owns malformed graph envelopes.
    for node in spec["nodes"]:
        if not isinstance(node, dict) or node.get("type") != "space_flight":
            continue
        ref = node.get("space_survey")
        _check_ref(ref)
        pin = project.ref(ref)
        manifest = Path(pin["path"])
        data = parse_json(manifest.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("invalid space survey manifest")
        atlas = [data["atlas"]] if "atlas" in data else []
        plate = data.get("plate")
        if plate is not None:
            fields(plate, {"asset", "fov"}, "registered sky plate")
            atlas.append(plate.get("asset"))
        for child in atlas:
            _check_ref(child)
            project.ref(dict(path=str(manifest.parent / child["path"]), sha256=child["sha256"]))
