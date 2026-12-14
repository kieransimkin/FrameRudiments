"""Restore strand-scale model detail without replacing the shared atlas guide."""
import numpy as np
from scipy.ndimage import gaussian_filter


def strand_band(rgb):
    """Return signed texture between fine grain and the low-frequency guide."""
    a = np.asarray(rgb, dtype=np.float32)
    if a.ndim != 3 or a.shape[-1] != 3:
        raise ValueError("Expected an HxWx3 RGB array.")
    return gaussian_filter(a, (1.3, 1.3, 0), mode="reflect") - gaussian_filter(
        a, (13.0, 13.0, 0), mode="reflect"
    )


def strand_residual(before, edited, strength=0.8, limit=28.0):
    """Transfer only the model's signed mid-band delta at native resolution."""
    before = np.asarray(before, dtype=np.float32)
    edited = np.asarray(edited, dtype=np.float32)
    if before.shape != edited.shape:
        raise ValueError("The edited chip must be registered to its guide chip.")
    if not np.isfinite(strength) or not 0 <= strength <= 1 or not np.isfinite(limit) or limit <= 0:
        raise ValueError("Invalid strength or amplitude limit.")
    delta = np.clip(strand_band(edited - before) * strength, -limit, limit)
    original = strand_band(before)
    luma = np.array([.2126, .7152, .0722], dtype=np.float32)
    b, c = original @ luma, strand_band(delta) @ luma
    cross = gaussian_filter(b * c, 24, mode="reflect")
    energy = gaussian_filter(b * b, 24, mode="reflect")
    # A smoother model prediction can cancel real strands when transferred.
    # Reject the part of the delta that locally opposes the existing strands.
    # Spatial averaging prevents the guard from responding to individual grains.
    cancelled = np.clip(-cross / (energy + 1e-2), 0, 1.5)
    return np.clip(delta + original * cancelled[..., None], -limit, limit)


def restore_strand_contrast(rgb, reference_rms, max_gain=1.6):
    """Gently bring native-scale strands toward an approved anchor's contrast.

    Flat regions are not filled with noise. The gain is bounded, spatially smooth,
    affects only the same frequency band and does not alter the shared guide.
    """
    a = np.asarray(rgb, dtype=np.float32)
    if not np.isfinite(reference_rms) or reference_rms < 0 or not np.isfinite(max_gain) or max_gain < 1:
        raise ValueError("Invalid contrast reference or maximum gain.")
    band = strand_band(a)
    lum = band @ np.asarray([.2126, .7152, .0722], dtype=np.float32)
    energy = np.sqrt(np.maximum(0, gaussian_filter(lum**2, 48, mode="reflect")))
    gain = np.clip(reference_rms / np.maximum(energy, 1.0) - 1, 0, max_gain - 1)
    # Leave truly flat areas alone, and avoid boosting weak speckle into strands.
    confidence = np.clip((energy - 1.5) / 3.5, 0, 1)
    return a + band * (gain * confidence)[..., None]
