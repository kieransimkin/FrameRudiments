# Survey flythroughs: from a real sky image to depth

## What successful visualisations do

| Prior work | What FrameRudiments adopts |
| --- | --- |
| [STScI GOODS IMAX case study](https://science.nasa.gov/asset/hubble/hubbleminute-on-imax-film-and-the-making-of-the-goods-zoom/) | Cross-match a mosaic and a redshift catalogue, then extract photographed galaxy stamps. Do not infer their depth from image brightness or colour. |
| [Hubble eXtreme Deep Field](https://science.nasa.gov/asset/hubble/flight-through-the-hubble-extreme-deep-field-2d-zoom-and-3d-fly-through-sequence/) and [Webb CEERS](https://science.nasa.gov/asset/webb/ceers-flight-to-maisies-galaxy/) | Establish the observer's view first. Move in perspective between the layers, and land on a specific real object. |
| [Webb JADES GOODS-S](https://science.nasa.gov/asset/webb/jades-goods-south-fly-through-visualization/) | Use the path and an explicit distance compression to show depth ordering. A far galaxy as seen now is also seen earlier in cosmic history. |
| [Gaia Sky](https://vcg.iwr.uni-heidelberg.de/static/publications/Sagrista2019gaiaSky.pdf) and [OpenSpace research](https://www.openspaceproject.com/about/research.html) | Keep camera-relative coordinates precise across scales, preserve named source layers, and cull what is outside the view. This host effect renders one prepared field, not an all-sky streaming octree. |
| [DESI3D](https://dkirkby.github.io/desi3d/) and [Powers-of-ten architecture](https://www.cse.cuhk.edu.hk/~cwfu/papers/powersof10/) | Keep measured redshift, inferred distance and display scale separate. Subtract the camera origin before perspective projection rather than squeezing astronomical distances into an image depth buffer. |

## Real COSMOS demo

The demo uses a **0.35°-wide** TAN cutout around ICRS **150.10°, +2.22°**.
It opens on the published JWST NIRCam colour image, dissolves to the
distance-tagged sources, moves sideways past Gaia stars, then accelerates
across the scale jump into the galaxy field. It finishes on
**COSMOS25 665749**, spectroscopic redshift **0.7325**. The video is silent.

| Input | Used for |
| --- | --- |
| [COSMOS-Web DR1 NIRCam](https://cosmos2025.iap.fr/nircam.html), via [CDS HiPS2FITS](https://alasky.cds.unistra.fr/hips-image-services/hips2fits) | Opening plate and cutouts from `CDS/P/COSMOS-Web/DR1/NIRCam/color`, TAN, 3600×2700. This is a resampled subset, not the whole survey at native resolution. |
| [Gaia DR4](https://gea.esac.esa.int/archive/documentation/GDR4/) | 295 foreground objects in or around the view with positive parallax, parallax S/N ≥ 10 and RUWE ≤ 1.4. Distances are inverse-parallax estimates with first-order statistical errors. The example does not apply a parallax zero-point correction, proper-motion propagation to the JWST epoch, or a distance prior. |
| [COSMOS Spec-z DR1.1](https://github.com/cosmosastro/speczcompilation/releases/tag/DR1.1) ([paper](https://doi.org/10.3847%2F1538-4365%2Fae1cb9)) | 4,451 galaxy cutouts using the published COSMOS-Web IDs and sky coordinates. Use unique priority rows, flags 3/4, confidence ≥95, redshift ≥0.02 and detected on-image signal. Exclude likely Gaia duplicates. No photometric redshifts in the demo. |

To use the prepared asset bundle, run from the repository after installing
`.[effect_graph]`, with FFmpeg and a local font:

```sh
python integration/render_space_flight.py --prepared ./cosmos-bundle \
  --output cosmos.mp4 --font /path/to/font.ttf
```

`--clean` omits the labels. The script writes a minimal silent project and a
video-only MP4. Rebuild the bundle from a 3600×2700 PNG made with the cutout
settings above, the release file `specz_compilation_COSMOS_DR1.1_unique.fits`
(not its Git LFS pointer), and a Gaia DR4 CSV of `source_id,ra,dec,parallax,
parallax_error,ruwe,phot_g_mean_mag,bp_rp` from a 0.5° cone at the same
centre (positive parallax, S/N > 5, RUWE < 1.4):

```sh
python -m pip install astropy
python integration/prepare_cosmos_space_flight.py --gaia gaia4.csv \
  --spec specz_compilation_COSMOS_DR1.1_unique.fits --image cosmos-hi.png --output cosmos-bundle
```

The preparer records raw file hashes and preserves catalogue IDs. It
suppresses the local sky background around a photographed object; it
doesn't reconstruct the galaxy's physical shape or invent texture.

## Effect graph

Add a `space_flight` node with one canvas-size input and a local
`space_survey: {"path":"survey.json","sha256":"…"}` reference. The output is a
fresh RGBA layer, so existing lyric, compositing and viewport effects can
use it. The project ledger pins the survey and its optional textures.
The renderer never queries a public server.

The `framerudiments.space-survey.v1` JSON accepts:
- `center`: ICRS `[RA_deg, Dec_deg]`. `sources`: named provenance records.
- `objects`: each has unique `id`, `source`, `ra`, `dec` and `kind`.
  `parallax` objects have `distance_pc` and optional `uncertainty_pc`;
  `specz` and `photoz` objects have `redshift`. Enable photometric
  estimates explicitly with `space_photo_redshifts: true`.
- Optional `colour`, `diameter_arcsec` and `brightness` describe the marker,
  not physical luminosity. A pinned RGBA `atlas` provides any real cutouts;
  object `rect: [x0,y0,x1,y1]` identifies its pixel rectangle.
- Optional `plate: {"asset": {…}, "fov": 0.35}` is a square-pixel TAN image
  with north up and east left at the observer. Dissolve it before moving
  the camera. It is not a wall with a guessed depth.
- `distance_mode` is `compressed` (default) or `physical`; `scale_pc`
  defaults to 100. Compressed radius is `asinh(distance_pc / scale_pc)`;
  physical radius is `distance_pc / scale_pc`. Physical distances are
  kept unchanged in both modes. Use compression for storytelling, not
  measuring separations.
- `cosmology`: flat matter+Λ defaults to H₀ 67.4 km/s/Mpc and Ωₘ 0.315
  (radiation omitted). Configure `h0` and `omega_m`. Radial comoving
  distance is not lookback time or a peculiar-velocity-corrected distance.

### Choreography

Control `space_x/y/z` (west, north, forward in render units), `space_yaw/pitch/roll`
(degrees), `space_fov` (horizontal degrees) and `space_plate/stars/galaxies` (0–1).
The universal node `opacity` remains available. Example node excerpt:

```json
{
  "space_fov": 0.35,
  "space_plate": 1,
  "space_timeline": {
    "clock": "output_seconds",
    "easing": "smoothstep",
    "keyframes": [
      {"at": 0},
      {"at": 2.5, "space_plate": 0},
      {"at": 7, "space_x": 0.006, "space_z": 1.3, "space_fov": 0.5},
      {"at": 16, "space_z": 17, "space_fov": 2}
    ]
  }
}
```

The timeline also accepts `source_seconds`, `beat` and `source_beat`, plus
hold, loop and ping-pong. Sparse keys inherit earlier channels. Named
DanceRudiments motions and recorded-peak inputs can drive the same
properties. Add and multiply bindings layer over the authored pose. The
source clock and source audio aren't altered.

### What this is not

This visualises the observed light cone, not what a spacecraft would
literally see after moving billions of light-years. Galaxy cutouts face
the camera; their hidden sides are unknown. Objects without measured or
explicit estimated depth disappear with the original photo. The stellar
and galaxy populations have different selection functions. This effect
uses CPU NumPy/Pillow in `cpu` and `auto`; strict GPU mode rejects it.
Prepare a specific region rather than loading an entire survey. The CI
gallery uses a synthetic field and does not download survey assets.
