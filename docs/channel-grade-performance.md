# Faster channel grading with unchanged pixels

Brightness, contrast, gamma and posterization over a transparent background use
Pillow's native lookup tables. The table evaluates the existing scalar colour
formula for every possible channel byte, then maps the raster in native code.
No new dependency, project setting or GPU context is needed.

The optimization preserves Python's rounding, the RGB bytes of fully transparent
pixels, alpha scaling and the existing transform/blur/glow/post-effect order.
Gradients, hue/saturation changes, thresholds and solid-background exclusion
continue through the established scalar route. This is colour grading only:
sprite placement, text, masks, temporal samples, source clocks and encoding are
unchanged.

## Reproduce the comparison

From an installed package or a checkout with `src` on `PYTHONPATH`, run:

```sh
python scripts/benchmark_channel_grade.py --output local/channel-grade-uhd
```

The default comparison processes a synthetic 3840 x 2160 RGBA image three times
per route. It requires equal whole-raster SHA-256 values and retains all measured
times, the median operation speedup and two actual output images. Use a new output
directory for each run. Timing depends on the host and concurrent work; it does
not predict the speedup of a complete film.

![Actual synthetic brightness-graded RGBA output](media/channel-grade-output.png)

*Actual output of the benchmark's native LUT route, reduced for documentation.
The scalar route produces identical pixel bytes at the benchmark resolution.
Transparency is part of the fixture. The adjacent [measurement receipt](media/channel-grade-benchmark.json)
records the source dimensions, each operation time and both hashes. A motion
video adds no evidence for this stateless, byte-preserving implementation.*

## Find the next bottleneck

Measure a representative frame with `cProfile` in a separate process and retain
the exact project, runtime, dimensions, sample count and pixel hash. Keep profiled
wall time distinct from an ordinary rendering measurement. Inspect the active
worker's native progress and the exact encoder's CPU/I/O before blaming encoding.

GPU effect graphs accelerate supported graph operations, and standalone WebGPU
and Vulkan adapters have their own bounded transition contracts. Selecting a GPU
graph backend does not move an arbitrary Pillow layer/caption pipeline onto the
GPU. Hardware video encoding is a separate stage and requires its own quality
qualification. Profile first; removing scalar per-pixel work may avoid a much
larger backend rewrite.

## Potential problems

- A simple darkening pass consumes most of a high-resolution frame: check whether
  the project uses a scalar colour grade inside every temporal sample. Eligible
  channel-only grades use the native LUT route in this version. Compare exact
  raster bytes, including invisible RGB and partially transparent edges.
- A grade stays scalar: gradients, hue/saturation changes, thresholds and solid
  backgrounds intentionally retain the general route. Do not drop these controls
  or change transparency semantics to make a benchmark faster.
- A render is already running: keep its frozen runtime and inputs. Qualify the
  new package in a separate checkout/environment and adopt it for a new run.
