"""Regression coverage for rapid, registered branch changes at display time."""

import numpy as np
from PIL import Image
import pytest

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, viewport


ANCHOR = (.68, .31)
SIZE = 128


def stack():
    # Odd width and an asymmetric anchor force fractional pixel origins.
    x, y = np.indices((127, 127))
    checks = ((x // 2 + y // 2) % 2)[..., None]
    return [Image.new("RGB", (127, 127), "#213443")] + [
        Image.fromarray((checks * [220, 210, 142] + [i * 4, 18, i * 7]).astype(np.uint8))
        for i in range(1, 7)
    ]


def missing():
    raise AssertionError("The view must be covered by the original root")


def draw(atlas, z, anchor=ANCHOR, center=None):
    if center is None:
        center = tuple(a + (.5 - a) / z for a in anchor)
    return atlas.draw(viewport(center, z), (SIZE, SIZE), z, missing)


def test_input_contract():
    images = stack()
    for bad in (images[:1], [*images, images[1].convert("RGBA")],
                [*images, images[1].resize((100, 100))], [Image.new("RGB", (0, 10))] * 2):
        with pytest.raises(ValueError):
            AtlasCompositor.integrated_zoom(bad, ANCHOR)
    for bad in (None, (1.1, 0), (-1, 0), (0,), (float("nan"), .5)):
        with pytest.raises(ValueError, match="anchor"):
            AtlasCompositor.integrated_zoom(images, bad)
    for bad in (.99, 2, True, float("nan")):
        with pytest.raises(ValueError, match="handoff"):
            AtlasCompositor.integrated_zoom(images, ANCHOR, handoff_zoom=bad)
    for bad in (-1, 1.5, True, len(images) - 1):
        with pytest.raises(ValueError, match="shared_depth"):
            AtlasCompositor.integrated_zoom(images, ANCHOR, shared_depth=bad)


def test_alternating_locations_and_prompt_changes_share_only_the_wide_view():
    pytest.importorskip("cv2")
    branches = []
    original = stack()
    # Two different prompt results at the first location, with another in between.
    for anchor, colour in ((ANCHOR, "#ff6200"), ((.32, .82), "#fffa96"), (ANCHOR, "#0098ff")):
        images = original[:3] + [Image.new("RGB", original[0].size, colour) for _ in range(4)]
        before = [im.tobytes() for im in images]
        atlas = AtlasCompositor.integrated_zoom(images, anchor)
        assert before == [im.tobytes() for im in images]
        assert atlas.levels[1][0].image.tobytes() == before[0]
        assert atlas.levels[4][0].image.tobytes() != before[2]
        for depth, (tile,) in atlas.levels.items():
            origin = tuple(c * (1 - 1 / depth) for c in anchor)
            assert tile.bounds == Rect(*origin, *(c + 1 / depth for c in origin))
        branches.append((atlas, anchor))

    for center in ((.43, .55), (.55, .48)):
        expected = draw(AtlasCompositor.fixed_zoom([RegisteredTile(Rect(0, 0, 1, 1), 1, original[0])]),
                        1.25, center=center)
        for atlas, _ in branches:
            np.testing.assert_array_equal(draw(atlas, 1.25, center=center), expected)
            np.testing.assert_allclose(draw(atlas, 1.250001, center=center), expected, atol=.001)
    left, _, revisit = branches
    a = draw(left[0], 64, left[1])
    b = draw(revisit[0], 64, revisit[1])
    assert np.mean(np.abs(a - b)) > 60
    np.testing.assert_array_equal(a, draw(left[0], 64, left[1]))


def test_off_center_tile_edges_match_the_parent_while_the_center_gets_full_detail():
    pytest.importorskip("cv2")
    anchor = (.19, .81)
    images = [Image.new("RGB", (128, 128), (level,) * 3) for level in (15, 245)]
    atlas = AtlasCompositor.integrated_zoom(images, anchor)
    rendered = draw(atlas, 2, anchor)
    assert rendered[104, 24, 0] == 245
    for edge in (rendered[0], rendered[-1], rendered[:, 0], rendered[:, -1]):
        np.testing.assert_allclose(edge, 15, atol=1)
    # The visible boundary of the incoming tile must fade to the parent.
    entering = draw(atlas, 1.87, anchor)[:, :, 0]
    # The steepest broad-colour ramp is on the short (19%) side of the tile.
    # Its quintic derivative peaks at 1.875. Allow two RGB levels for filtering.
    ramp_pixels = (.93 - .22) * .19 * SIZE * 1.87 / 2
    max_step = (245 - 15) * 1.875 / ramp_pixels + 2
    assert np.max(np.abs(np.diff(entering, axis=0))) < max_step
    assert np.max(np.abs(np.diff(entering, axis=1))) < max_step


def test_no_single_frame_replacement_at_doublings_or_last_tile():
    pytest.importorskip("cv2")
    atlas = AtlasCompositor.integrated_zoom(stack(), ANCHOR)
    for z in (1.25, 2, 4, 8, 16, 32, 64):
        middle = draw(atlas, z)
        for adjacent in (z * (1 - 1e-6), z * (1 + 1e-6)):
            difference = np.abs(draw(atlas, adjacent) - middle)
            # Allow quantisation of the two Lanczos samples.
            assert difference.max() <= 4
            assert difference.mean() < .12


def test_eighteenth_doubling_stays_registered_and_reaches_the_final_image():
    pytest.importorskip("cv2")
    anchor = (.29, .81)
    black = Image.new("RGB", (128, 128), "black")
    white = Image.new("RGB", black.size, "white")
    atlas = AtlasCompositor.integrated_zoom([black] * 18 + [white], anchor)
    peak = 2**18
    tile = atlas.levels[peak][0]
    view = viewport(tuple(a + (.5 - a) / peak for a in anchor), peak)
    assert tile.bounds.contains(view) and view.contains(tile.bounds)
    output = draw(atlas, peak, anchor)
    np.testing.assert_allclose(output, np.asarray(tile.image), atol=2)
    assert output[103, 37, 0] == 255
    assert np.abs(draw(atlas, peak * .999999, anchor) - output).max() <= 3


def test_supplied_64x_prefix_stays_exact_on_both_branches():
    pytest.importorskip("cv2")
    prefix = stack()
    a, b = (AtlasCompositor.integrated_zoom(
        [*prefix, *[Image.new("RGB", prefix[0].size, colour)] * 2], ANCHOR, shared_depth=6,
    ) for colour in ("red", "blue"))
    for depth, source in enumerate(prefix):
        assert a.levels[2**depth][0].image.tobytes() == source.tobytes()
    for zoom in (1, 1.25, 2, 16, 48, 63.99, 64):
        np.testing.assert_array_equal(draw(a, zoom), draw(b, zoom))
    assert a.depth_opacities(64)[64] == 1
    assert a.depth_opacities(64)[128] == 0
    assert np.abs(draw(a, 64.00001) - draw(b, 64.00001)).max() < .01
    assert np.mean(np.abs(draw(a, 256) - draw(b, 256))) > 20


def test_rapid_push_and_pullback_bound_camera_compensated_detail_changes():
    cv2 = pytest.importorskip("cv2")
    atlas = AtlasCompositor.integrated_zoom(stack(), ANCHOR)
    zooms = np.geomspace(1.25, 64, 37)  # Less than seven frames per doubling.
    frames = [draw(atlas, z) for z in zooms]
    axis = np.arange(SIZE) + .5
    residuals = []
    for i in range(len(frames) - 1):
        # Predict the next frame from the previous image using only camera
        # movement. The remaining error measures the appearance of new detail.
        ratio = zooms[i] / zooms[i + 1]
        coords = [((axis - SIZE * c) * ratio + SIZE * c - .5).astype(np.float32) for c in ANCHOR]
        predicted = cv2.remap(frames[i], *np.meshgrid(*coords), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        residuals.append(np.abs(predicted - frames[i + 1]).mean())
    assert max(residuals) < 14  # RGB levels per channel out of 255.
    assert max(residuals) < 1.65 * np.median(residuals)
    for z, expected in zip(reversed(zooms), reversed(frames), strict=True):
        np.testing.assert_array_equal(draw(atlas, z), expected)


def test_one_frame_opacity_changes_at_identical_camera_coordinates():
    pytest.importorskip("cv2")
    images = stack()
    integrated = AtlasCompositor.integrated_zoom(images, ANCHOR, handoff_zoom=1)
    fixed = AtlasCompositor.fixed_zoom([
        RegisteredTile(viewport(tuple(a + (.5 - a) / 2**i for a in ANCHOR), 2**i), 2**i, image)
        for i, image in enumerate(images)
    ])

    def change(atlas, previous, current):
        # Identical world view, filter and sample positions. Vary only the
        # depth opacity clock, even on the first frame after the reversal.
        center = tuple(a + (.5 - a) / current for a in ANCHOR)
        args = viewport(center, current), (SIZE, SIZE), current, missing
        return np.abs(atlas.draw(*args, detail_zoom=previous) - atlas.draw(*args, detail_zoom=current))

    for level in (1, 2, 4, 8, 16, 32, 64):
        assert change(integrated, level * .999999, level * 1.000001).max() < .01

    # 0.8 s in and 0.8 s out at 60 fps. A synthetic two-pixel checkerboard
    # exaggerates abrupt changes at a doubling and at maximum magnification.
    zooms = 2 ** (6 * np.sin(np.linspace(0, np.pi, 97)) ** 2)

    def worst(atlas):
        pairs = (change(atlas, a, b) for a, b in zip(zooms, zooms[1:]))
        return np.max([(d.mean(), np.mean(d > 8)) for d in pairs], axis=0)

    baseline, candidate = worst(fixed), worst(integrated)
    assert candidate[0] < 8.5
    assert candidate[0] < .8 * baseline[0]
    assert candidate[1] < .9 * baseline[1]
