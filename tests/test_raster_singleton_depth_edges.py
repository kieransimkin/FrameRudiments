from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, viewport


def tile(zoom, region, value, **kwargs):
    return RegisteredTile(region, zoom, Image.new("RGB", (64, 64), (value,) * 3), **kwargs)


def background():
    raise AssertionError("the cover should supply the background")


def draw(renderer, zoom, center=(.5, .5)):
    return renderer.draw(viewport(center, zoom), (256, 256), zoom, background)


def test_fixed_zoom_softens_four_edges_without_altering_the_tile_center():
    cover = tile(1, Rect(0, 0, 1, 1), 10, core=True)
    z = 32
    child = tile(z, viewport((.5, .5), z), 250, core=True)
    old = draw(AtlasCompositor([cover, child], continuous_sampling=True), .935 * z)
    new = draw(AtlasCompositor.fixed_zoom([cover, child]), .935 * z)
    center = slice(120, 136)
    assert np.abs(np.diff(old[:, 128, 0])).max() > 120
    assert np.abs(np.diff(new[:, 128, 0])).max() < 10
    assert np.abs(np.diff(new[128, :, 0])).max() < 10
    np.testing.assert_array_equal(new[center, center], old[center, center])
    for y, x in ((8, 128), (247, 128), (128, 8), (128, 247)):
        assert new[y, x, 0] < 11
    assert new[128, 128, 0] > 200


def test_fixed_zoom_keeps_the_same_edge_weight_at_a_world_point():
    cover = tile(1, Rect(0, 0, 1, 1), 0, core=True)
    child = tile(16, viewport((.5, .5), 16), 255)
    fixed = AtlasCompositor.fixed_zoom([cover, child])
    # Track points 10% inside the tile at exact pixel centres. Its nominal
    # opacity has saturated, so only movement of the feather could change them.
    weights = []
    for offset in range(102, 122):
        zoom = child.zoom * (offset + .5) / (256 * .4)
        frame = draw(fixed, zoom)
        lo, hi = 127 - offset, 128 + offset
        weights.extend(frame[y, x, 0] for y, x in ((lo, 128), (hi, 128), (128, lo), (128, hi)))
    assert 0 < min(weights) and max(weights) < 255
    assert np.ptp(weights) < 1e-3


def test_fixed_zoom_preserves_clean_cover_and_fully_covered_child_on_the_return():
    cover = tile(1, Rect(0, 0, 1, 1), 10, core=True)
    child = tile(2, viewport((.5, .5), 2), 250)
    fixed = AtlasCompositor.fixed_zoom([cover, child])
    forward = [draw(fixed, z) for z in (1, 1.1, 1.85, 2, 2.4, 4)]
    returning = [draw(fixed, z) for z in (4, 2.4, 2, 1.85, 1.1, 1)]
    assert np.all(forward[0] == 10)
    assert np.all(forward[-1] == 250)
    for a, b in zip(forward, reversed(returning), strict=True):
        np.testing.assert_array_equal(a, b)


def test_singleton_option_does_not_modify_stitched_or_expanded_pan_regions():
    cover = tile(1, Rect(0, 0, 1, 1), 10, core=True)
    children = [
        tile(8, Rect(.3, .3, .6, .6), 95),
        tile(8, Rect(.5, .3, .8, .6), 175, join_feather=.15),
    ]
    for layers in ([cover, *children], [cover, children[0]]):
        old = AtlasCompositor(layers)
        new = AtlasCompositor(layers, singleton_depth_edges=True)
        for z in (6, 8, 12):
            np.testing.assert_array_equal(draw(old, z, (.55, .45)), draw(new, z, (.55, .45)))


def test_no_atlas_example_uses_the_policy_for_a_single_depth_chain(monkeypatch):
    examples = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"
    monkeypatch.syspath_prepend(str(examples))
    from render_smooth import _fixed_zoom_compositor

    def layer(x, y, side, value):
        return SimpleNamespace(
            bounds=SimpleNamespace(x=x, y=y, side=side),
            texture=Image.new("RGB", (64, 64), (value,) * 3),
        )

    layers = [layer(0, 0, 1, 10), layer(.25, .25, .5, 250)]
    fixed = _fixed_zoom_compositor(layers)
    assert np.all(draw(fixed, 1) == 10)
    assert np.abs(np.diff(draw(fixed, 1.87)[128, :, 0])).max() < 10
    assert _fixed_zoom_compositor(layers + [layer(.4, .25, .5, 128)]) is None
    assert _fixed_zoom_compositor(layers[1:]) is None
