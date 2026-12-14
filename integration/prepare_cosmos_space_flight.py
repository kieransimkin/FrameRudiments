"""Prepare one registered JWST/Gaia/COSMOS flight from pinned public inputs.

See docs/space-flythrough.md for the exact releases and cutout query. This
adapter is optional (numpy/astropy); rendering does not require Astropy.
"""

import argparse
import csv
from hashlib import sha256
from math import radians, tan
from pathlib import Path

import numpy as np
from astropy.io import fits
from PIL import Image

from framerudiments.io import write_json
from framerudiments.space_flight import SpaceSurvey, sky_directions

CENTER = (150.10, 2.22)
FOV = 0.35
PATCH = 24
SOURCES = {
    "gaia": "ESA/Gaia/DPAC, Gaia DR4 gaia_source (ESA TAP)",
    "cosmos": "Khostovan et al., COSMOS Spectroscopic Redshift Compilation DR1.1",
    "image": "COSMOS-Web/JWST NIRCam DR1 colour HiPS, resampled by the CDS HiPS2FITS service",
}


def ref(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def coordinates(ra, dec, size):
    vector = sky_directions(ra, dec, CENTER)
    focal = size[0] / (2 * tan(radians(FOV) * 0.5))
    return (
        size[0] * 0.5 + focal * vector[..., 0] / vector[..., 2],
        size[1] * 0.5 - focal * vector[..., 1] / vector[..., 2],
    )


def soft_cutout(source, position):
    x, y = (round(c) for c in position)
    r = PATCH // 2
    data = np.array(source.crop((x - r, y - r, x + r, y + r)).convert("RGB"), dtype="float32")
    # Smoothly peel away the local sky background. Colour and geometry come
    # from the photographed pixels; the cutout is not a galaxy volume model.
    yy, xx = np.mgrid[:PATCH, :PATCH] + 0.5 - r
    radius = np.hypot(xx, yy)
    sky = np.percentile(data[radius >= r - 2], 45, axis=0)
    signal = np.maximum(0, data - sky)
    alpha = np.clip((r - radius) / 4, 0, 1) * np.clip(np.max(signal, axis=2) / 30, 0, 1)
    rgba = np.dstack((np.minimum(255, signal * 1.1), alpha * 255)).astype("uint8")
    return Image.fromarray(rgba), float(np.percentile(signal[radius < 3], 90))


def prepare(gaia, spec, image, output):
    output.mkdir(parents=True, exist_ok=True)
    with Image.open(image) as im:
        plate = im.convert("RGB")
    w, h = plate.size
    # Store high-quality plate bytes separately from the pixel cutout atlas.
    preview = output / "cosmos-plate.jpg"
    plate.save(preview, quality=94, subsampling=0)
    stars = []
    with gaia.open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            ra, dec, p, e, ruwe, mag = [
                float(row[k]) for k in ("ra", "dec", "parallax", "parallax_error", "ruwe", "phot_g_mean_mag")
            ]
            if (
                not np.isfinite([ra, dec, p, e, ruwe, mag]).all()
                or p <= 0
                or e <= 0
                or p / e < 10
                or ruwe > 1.4
            ):
                continue
            x, y = coordinates(ra, dec, plate.size)
            if not (-0.45 * w < x < 1.45 * w and -0.45 * h < y < 1.45 * h):
                continue
            bp_rp = float(row["bp_rp"]) if row["bp_rp"] else 0.8
            warm = np.clip((bp_rp + 0.3) / 3, 0, 1) if np.isfinite(bp_rp) else 0.3
            rgb = tuple(int(k) for k in (165 + 90 * warm, 202 - 23 * warm, 255 - 113 * warm))
            stars.append(
                dict(
                    id="Gaia DR4 " + row["source_id"],
                    source="gaia",
                    ra=ra,
                    dec=dec,
                    kind="parallax",
                    distance_pc=1e3 / p,
                    uncertainty_pc=1e3 * e / p**2,
                    colour="#%02x%02x%02x" % rgb,
                    brightness=float(np.clip((23 - mag) / 8, 0.22, 1)),
                    diameter_arcsec=float(np.clip(1.3 + (20 - mag) * 0.43, 1.3, 8)),
                )
            )
    d = fits.getdata(spec, 1)
    # The compilation supplies the published COSMOS-Web IDs and plate
    # coordinates. Do not blindly match a NIRCam pixel to a neighbour.
    m = (
        (d["Id_COSMOS25"] > 0)
        & (d["Priority"] == 1)
        & (d["Confidence_level"] >= 95)
        & np.isin(d["flag"], (3, 4))
        & (d["specz"] >= 0.02)
        & (d["specz"] <= 20)
    )
    subset = d[m]
    xs, ys = coordinates(subset["ra_COSMOS25"], subset["dec_COSMOS25"], plate.size)
    keep = (xs >= PATCH) & (xs < w - PATCH) & (ys >= PATCH) & (ys < h - PATCH)
    rows = sorted(
        zip(subset[keep], xs[keep], ys[keep]),
        key=lambda t: (-t[0]["Confidence_level"], int(t[0]["Id_specz"])),
    )
    stars_ra = np.array([s["ra"] for s in stars])
    stars_dec = np.array([s["dec"] for s in stars])
    galaxies, seen, stamps, focus = [], set(), [], []
    for row, x, y in rows:
        identity = int(row["Id_COSMOS25"])
        ra, dec = float(row["ra_COSMOS25"]), float(row["dec_COSMOS25"])
        if identity in seen or np.any((stars_ra - ra) ** 2 + (stars_dec - dec) ** 2 < (1 / 3600) ** 2):
            continue
        seen.add(identity)
        stamp, signal = soft_cutout(plate, (x, y))
        rgba = np.asarray(stamp)
        if signal < 7 or not np.any(rgba[..., 3] > 30):
            continue
        idx = len(stamps)
        stamps.append(stamp)
        ox, oy = PATCH * (idx % 64), PATCH * (idx // 64)
        colour = tuple(
            np.minimum(255, np.maximum(35, np.max(rgba[9:15, 9:15, :3], axis=(0, 1)) * 1.0)).astype(int)
        )
        redshift = float(row["specz"])
        galaxies.append(
            dict(
                id=f"COSMOS25 {identity}",
                source="cosmos",
                kind="specz",
                ra=ra,
                dec=dec,
                redshift=redshift,
                colour="#%02x%02x%02x" % colour,
                brightness=float(np.clip(signal / 120, 0.22, 1)),
                diameter_arcsec=PATCH * FOV * 3600 / w,
                rect=[ox, oy, ox + PATCH, oy + PATCH],
            )
        )
        if abs(x / w - 0.5) < 0.10 and abs(y / h - 0.5) < 0.10 and 0.25 < redshift < 1.8:
            focus.append((signal, idx))
    if not stars or not galaxies or not focus:
        raise ValueError("input field did not yield measured stars and registered galaxies")
    atlas = Image.new("RGBA", (PATCH * 64, PATCH * ((len(stamps) + 63) // 64)))
    for i, stamp in enumerate(stamps):
        atlas.paste(stamp, (PATCH * (i % 64), PATCH * (i // 64)))
    atlas_path = output / "cosmos-galaxy-stamps.png"
    atlas.save(atlas_path)
    manifest = output / "cosmos-survey.json"
    write_json(
        manifest,
        dict(
            schema="framerudiments.space-survey.v1",
            center=list(CENTER),
            distance_mode="compressed",
            scale_pc=100,
            cosmology=dict(h0=67.4, omega_m=0.315),
            sources=SOURCES,
            plate=dict(asset=ref(preview), fov=FOV),
            atlas=ref(atlas_path),
            objects=stars + galaxies,
        ),
    )
    pin = ref(manifest)
    # End on an actual textured galaxy, but do not claim the cutout is a
    # resolved three-dimensional reconstruction of that galaxy's structure.
    brightest = len(stars) + max(focus)[1]
    loaded = SpaceSurvey(pin, base=output)
    tx, ty, tz = map(float, loaded.points[brightest])

    def key(at, **k):
        return dict(at=at, **{"space_" + name: value for name, value in k.items()})

    node = dict(
        id="flight",
        type="space_flight",
        inputs=["frame"],
        space_survey=pin,
        space_fov=FOV,
        space_plate=1,
        space_timeline=dict(
            clock="output_seconds",
            keyframes=[
                key(0),
                key(1.5),
                key(3.5, plate=0),
                key(6.8, x=0.005, y=0.002, z=1.0, roll=1.8, fov=0.40),
                key(9.2, x=-0.010, y=-0.001, z=4.6, roll=-2.0, fov=0.49, stars=0.28),
                key(11.8, x=-0.014, y=0.004, z=12.3, roll=-3.0, fov=0.68, stars=0),
                key(14.1, x=tx * 0.5, y=ty * 0.5, z=tz - 1.3, roll=1.0, fov=0.98),
                key(17.3, x=tx, y=ty, z=tz - 0.115, roll=0, fov=1.8),
                key(18.5),
            ],
        ),
    )
    graph = dict(nodes=[dict(id="frame", type="source"), node], output="flight")
    write_json(output / "cosmos-flight-graph.json", graph)
    write_json(
        output / "cosmos-flight-evidence.json",
        dict(
            input_sha256={p.name: ref(p)["sha256"] for p in (gaia, spec, image)},
            stars=len(stars),
            specz_galaxies=len(galaxies),
            photoz_galaxies=0,
            hero=galaxies[brightest - len(stars)],
            physical_distance_pc=float(loaded.distances_pc[brightest]),
        ),
    )
    print(
        f"{len(stars)} Gaia DR4 stars, {len(galaxies)} spectroscopic galaxy cutouts; landing on {loaded.ids[brightest]}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("gaia", "spec", "image", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    prepare(args.gaia, args.spec, args.image, args.output)


if __name__ == "__main__":
    main()
