# Prompted cover zoom and pan

For prompted camera flights, use the native FrameRudiments viewport camera with a RasterMoves depth tree. Do not render independent prompted crops and fade them over the cover. The timeline plans the moving viewport in source coordinates, each model branch builds on unblended parent pixels, and blending uses calculated camera scale rather than the area of a tile visible on screen.

```powershell
python examples/prompted-cover-flight/render.py --source cover.png --recipe examples/prompted-cover-flight/flight.json --output flight.mp4
```

Install FrameRudiments with its raster detail dependencies and install FFmpeg on PATH. Point the recipe at your provisioned RasterMoves model cache. The supplied recipe assumes an opaque square cover, a CUDA device, Real-ESRGAN and SD 1.5 Tile. Use an empty output filename; the script does not overwrite a prior export. This example uses an estimated 140 BPM and does not add a soundtrack. Author keyframe times in seconds, or derive them from the song's verified beat grid before creating the recipe.

Use absolute centre positions in the range 0–1 and a single camera timeline. Prompt switches at 1× leave the original cover unchanged and apply to descendants only. Keep any moving viewport inside the image. Use adjacent full-view depth blending over one scale octave; no in-frame regional fade and no unrelated patch overlays. At each return, check the decoded video for coverage and visible joins. Inspect the JSON receipt for the chosen strategy, per-depth coverage, and real tile generation.
