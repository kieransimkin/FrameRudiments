"""Material tiles are seekable and react independently to their music inputs."""
from itertools import combinations

from PIL import Image
import pytest

from framerudiments.sonic_pack_matter import MATTER_MODES, render_matter


PALETTE = ((122, 207, 255), (255, 157, 143), (172, 143, 255), (119, 255, 208))
BASE = dict(amount=.82, speed=.57, density=.63, phase=.14)


def _tile(mode, size=(216, 120), *, now=26.83, beat=57.25, bands=(.32, .48, .66), hits=(), seed=53, controls=None):
    return render_matter(mode, size, now, beat, bands, hits, PALETTE, seed,
                         BASE if controls is None else controls)


@pytest.mark.parametrize("mode", MATTER_MODES)
@pytest.mark.parametrize("size", [(216, 120), (120, 216)])
def test_material_tiles_draw_in_both_aspects(mode, size):
    tile = _tile(mode, size)
    assert tile.mode == "RGBA" and tile.size == size
    coverage = tile.getchannel("A").histogram()
    count = sum(coverage[1:])
    assert size[0] * size[1] * .07 < count < size[0] * size[1] * .95


@pytest.mark.parametrize("mode", MATTER_MODES)
def test_material_seek_hits_fft_and_controls(mode):
    a = _tile(mode).tobytes()
    wet = _tile(mode, hits=((.04, .92),)).tobytes()
    band = _tile(mode, bands=(.88, .13, .29)).tobytes()
    fast = _tile(mode, controls={**BASE, "speed": .85}).tobytes()
    assert len({a, wet, band, fast}) == 4
    assert _tile(mode, now=41.11, beat=89.1).tobytes() != a
    assert _tile(mode).tobytes() == a
    neutral = {**BASE, "amount": 0}
    assert _tile(mode, controls=neutral).tobytes() == _tile(
        mode, bands=(.99, .99, .99), hits=((0, 1),), controls=neutral
    ).tobytes()


def test_materials_are_distinct_and_keep_alpha_for_compositing():
    tiles = [_tile(mode) for mode in MATTER_MODES]
    for left, right in combinations(tiles, 2):
        assert left.getchannel("A").tobytes() != right.getchannel("A").tobytes()
    backdrop = Image.new("RGBA", tiles[0].size, "#070916")
    merged = Image.alpha_composite(backdrop, tiles[0])
    assert merged.getpixel((0, 0)) == backdrop.getpixel((0, 0))
    assert merged.tobytes() != backdrop.tobytes()
