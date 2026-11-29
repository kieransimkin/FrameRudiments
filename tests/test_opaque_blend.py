import numpy as np
import pytest
from PIL import Image

from framerudiments.effect_graph_blend import BLEND_MODES, blend_rgb, composite_blend


@pytest.mark.parametrize('mode', sorted(set(BLEND_MODES) - {'normal'}))
def test_opaque_composition_matches_general_float32_path(mode):
    rng = np.random.default_rng(23)
    b = rng.integers(0, 256, (129, 256, 4), dtype=np.uint8)
    s = rng.integers(0, 256, b.shape, dtype=np.uint8)
    b[..., 3] = 255
    s[..., 3] = np.arange(256, dtype=np.uint8)[None, :]
    backdrop, source = Image.fromarray(b), Image.fromarray(s)
    b, s = b.astype(np.float32)/255, s.astype(np.float32)/255
    ab, a_s = b[..., 3:4], s[..., 3:4]
    alpha = a_s + ab*(1-a_s)
    premul = s[..., :3]*a_s*(1-ab) + b[..., :3]*ab*(1-a_s)
    premul += blend_rgb(b[..., :3], s[..., :3], mode)*ab*a_s
    rgb = np.divide(premul, alpha, out=np.zeros_like(premul), where=alpha > 0)
    expected = np.uint8(np.rint(np.clip(np.concatenate((rgb, alpha), axis=-1), 0, 1)*255))
    assert np.array_equal(np.asarray(composite_blend(backdrop, source, mode)), expected)
