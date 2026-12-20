# Prompted cover zoom and pan

For prompted camera flights, use the native FrameRudiments viewport camera with a RasterMoves depth tree. Do not render independent prompted crops and fade them over the cover. The timeline plans the moving viewport in source coordinates, each model branch builds on unblended parent pixels, and blending uses calculated camera scale rather than the area of a tile visible on screen.

```powershell
python examples/prompted-cover-flight/render.py --source cover.png --recipe examples/prompted-cover-flight/flight.json --output flight.mp4
```

Install FrameRudiments with its raster detail dependencies and install FFmpeg on PATH. Point the recipe at your provisioned RasterMoves model cache. The supplied recipe assumes an opaque square cover, a CUDA device, Real-ESRGAN and SD 1.5 Tile. Use an empty output filename; the script does not overwrite a prior export. This example uses an estimated 140 BPM and does not add a soundtrack. Author keyframe times in seconds, or derive them from the song's verified beat grid before creating the recipe.

Use absolute centre positions in the range 0–1 and a single camera timeline. Prompt switches at 1× leave the original cover unchanged and apply to descendants only. Keep any moving viewport inside the image. Use adjacent full-view depth blending over one scale octave; no in-frame regional fade and no unrelated patch overlays. At each return, check the decoded video for coverage and visible joins. Inspect the JSON receipt for the chosen strategy, per-depth coverage, and real tile generation.

Before starting the encoder, the script checks the native dependencies, the requested CUDA device and the FFmpeg encoder. Follow `<output stem>.status.json` for preflight, generation, encoding and verification. A rejected tile stops the export; it is never replaced with an unrefined tile or passed to an encoder as a finished render. Dependent steps can use `wait_for_render(output, timeout=...)` from the example to get a verified file, a terminal error, or a bounded timeout. Do not poll the working MP4. Use a new output name after failure so the previous receipt remains available.

## Choose and pin the depth generator before rendering

A smooth camera blend does not define how detail is generated. This example uses timeline tiles and denoising strength. Its recipe declares that contract and the tile-core dimensions, and the renderer checks it before the backend or encoder starts. Do not label it as the 1,536px registered-layer SPAN/SD-Turbo workflow: that workflow conditions the detail prompt with denoising held fixed and has a separate structure denoise ramp. A 768px depth image, a smaller timeline tile, a larger video export, and a 1,536px registered depth layer are not interchangeable.

For a matched deep-zoom rerender, preserve the original upscaler, model revision, output layer dimensions, crop/seed lineage, the meaning and values of both strength controls, and separate display settings. Compare a shared-parent child and at least two deeper children in both the raw outputs and integrated camera view before funding a full render. If a required generator cannot run, stop and report the mismatch rather than substituting another pipeline.
