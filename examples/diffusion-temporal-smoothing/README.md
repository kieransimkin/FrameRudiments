# Temporal smoothing for AI Fill / diffusion frames

This is an **offline, opt-in example**. It consumes already rendered frames and does not change AI Fill defaults or invoke diffusion. The sampled setting can be a seed, prompt blend, guide, or a combination: the implementation only looks at rendered pixels and optional guides.

## Use with any fixed-camera clip

Requirements: Python 3, NumPy, Pillow, OpenCV, FFmpeg and FFprobe. Baseline and test frames use the same sample clock. The example's video cards use Arial; replace the font filename on systems that lack it. Run on one continuous shot at a time, not across editorial cuts. This implementation takes a fixed screen-space protection matte; for a moving subject/camera, first isolate or stabilize the generated background and composite the live foreground back after smoothing.

```sh
python examples/diffusion-temporal-smoothing/compare.py --frames rendered-pngs --guides guide-pngs --protect squirrel-matte.png --output comparisons
python examples/diffusion-temporal-smoothing/compare.py --frames fractional-seed-pngs --guides fixed-guide.png --protect squirrel-matte.png --sample-mode seed --output seed-comparisons
```

Each output sequence preserves the original first and last samples and the protected foreground pixel-for-pixel **before** lossy MP4 encoding. Order input PNGs with zero-padded names and supply matching sizes and times. Use one static guide for seed-only edits; supply the animated guide sequence for timed shape changes. Seed mode displays each sparse input sample for five frames in every panel; it does not imply extra diffusion samples.

## Options compared

- **Adaptive dissolve:** symmetric weighted temporal average in linear light. Uses stronger smoothing on frames with larger RGB discontinuities. Simple but softens or doubles edges.
- **Motion-aligned:** aligns adjacent frames using bidirectional optical flow and downweights color mismatches, inconsistent displacement, and occlusion boundaries. Helps if appearance tracks a moving object reliably; uncertainty rises when the model replaces that object.
- **Guide-aware multiband:** splits images by spatial scale, damps low-frequency fluctuations against the intended guide change using a per-pixel temporal least-squares solve, and preserves most of the current frame’s finest frequencies. Strongest of these candidates on this particular two-clip trial, for peak reduction and sharpness together.

Benchmark: 48 native prompt+guide samples, 9 native structure-seed samples (1842.000 to 1842.240). Reported jump is the mean absolute 8-bit RGB difference across unprotected background pixels, evaluated between adjacent content samples, before video encoding. Sharpness is an edge-energy proxy (mean absolute Laplacian relative to raw), not a count of preserved details. The four-panel clips have the same timing and foreground in every panel.

| Input | Method | Peak jump | P95 jump | Relative edge energy |
| --- | --- | ---: | ---: | ---: |
| Prompt + guide | Raw | 27.03 | 24.05 | 100% |
| Prompt + guide | Adaptive dissolve | 13.65 | 6.86 | 76% |
| Prompt + guide | Motion-aligned | 15.75 | 9.49 | 66% |
| Prompt + guide | Guide-aware multiband | 12.14 | 9.55 | 86% |
| Structure seed | Raw | 15.58 | 15.33 | 100% |
| Structure seed | Adaptive dissolve | 8.50 | 8.00 | 82% |
| Structure seed | Motion-aligned | 9.59 | 8.98 | 72% |
| Structure seed | Guide-aware multiband | 8.31 | 8.12 | 89% |

Design references: [Burt and Adelson, multiresolution spline](https://persci.mit.edu/pub_abstracts/spline83_abs.html); [Ruder et al., temporal consistency with flow/occlusion](https://arxiv.org/abs/1604.08610); [Bonneel et al., Blind Video Temporal Consistency](https://perso.liris.cnrs.fr/nbonneel/consistency/). These options are lightweight adaptations, not reproductions of the papers.

For an end-to-end shot (morphed guides, 2x diffusion, native intermediates, and detail-preserving finishing), see [WORKFLOW.md](WORKFLOW.md).
