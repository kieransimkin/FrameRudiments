import numpy as np
import pytest

pytest.importorskip("scipy")

from framerudiments.raster_strand_detail import restore_strand_contrast, strand_residual


def pattern(period, side=192):
    x = np.arange(side, dtype=np.float32)
    return np.broadcast_to(np.sin(x * 2 * np.pi / period)[None, :, None], (side, side, 3)).copy()


def test_model_strand_delta_rejects_constant_offsets_and_grain():
    base = np.full((192, 192, 3), 128, np.float32)
    assert np.array_equal(strand_residual(base, base + 20), np.zeros_like(base))
    strand = strand_residual(base, base + 20 * pattern(20))
    grain = strand_residual(base, base + 20 * pattern(2.5))
    assert strand[:, 24:-24].std() > 4 * grain[:, 24:-24].std()
    assert abs(float(strand[:, 24:-24].mean())) < 1
    assert np.max(np.abs(strand_residual(base, base + 200 * pattern(20), limit=8))) <= 8


def test_bounded_restore_adds_contrast_not_noise():
    flat = np.full((192, 192, 3), 100, np.float32)
    assert np.array_equal(restore_strand_contrast(flat, 12), flat)
    soft = flat + 9 * pattern(20)
    enhanced = restore_strand_contrast(soft, 12, max_gain=1.4)
    assert enhanced.std() > soft.std()
    assert enhanced.std() < 1.4 * soft.std()
    assert abs(float(enhanced.mean() - soft.mean())) < 1


def test_rejects_mismatched_chips():
    with pytest.raises(ValueError, match="registered"):
        strand_residual(np.zeros((32, 32, 3)), np.zeros((16, 32, 3)))


def test_model_blur_cannot_cancel_existing_strands():
    base = 128 + 18 * pattern(20)
    blurred = 128 + 5 * pattern(20)
    naive = base + .8 * (blurred - base)
    guarded = base + strand_residual(base, blurred)
    assert guarded[:, 40:-40].std() > 1.3 * naive[:, 40:-40].std()
