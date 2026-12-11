"""Fractional movement is visible after native rasterisation, not only in controls."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import pytest

from framerudiments.transforms import place_rgba, sample_rgba_tile, transform_rgba, translate_mask
from framerudiments.visual_style import VisualStyle
from framerudiments.layer_animation import LayerAnimations
from types import SimpleNamespace


def dot():
    image = Image.new('RGBA', (17, 17))
    ImageDraw.Draw(image).ellipse((5, 5, 11, 11), fill=(255, 200, 80, 255))
    return image.filter(ImageFilter.GaussianBlur(1))


def centre(image):
    alpha = np.asarray(image)[..., 3].astype(float)
    y, x = np.indices(alpha.shape)
    return np.array(((x*alpha).sum(), (y*alpha).sum()))/alpha.sum()


def test_fractional_translation_changes_every_sample_and_preserves_centroid_path():
    source = dot()
    frames = []
    for step in range(21):
        frame = Image.new('RGBA', (60, 40))
        place_rgba(frame, source, (20+step*.1, 20+step*.07), anchor=(8.5, 8.5))
        frames.append(frame)
    assert len({f.tobytes() for f in frames}) == len(frames)
    positions = np.array([centre(f) for f in frames])
    assert np.max(np.abs(positions-positions[0]-np.arange(21)[:, None]*[.1, .07])) < .045


def test_fractional_scale_is_not_an_integer_extent_cache_key():
    source = dot()
    frames = [transform_rgba(source, scale=1+n*.005, size=(41, 41)) for n in range(21)]
    assert len({f.tobytes() for f in frames}) == 21
    assert max(np.linalg.norm(centre(f)-[20, 20]) for f in frames) < .02


def test_integer_copy_fast_path_and_input_immutability():
    source = dot()
    original = source.tobytes()
    expected = Image.new('RGBA', (41, 35))
    expected.alpha_composite(source, (3, 5))
    actual = Image.new('RGBA', expected.size)
    assert place_rgba(actual, source, (3, 5)) == actual.getchannel('A').getbbox()
    assert actual.tobytes() == expected.tobytes()
    assert source.tobytes() == original


def test_sampling_does_not_leak_hidden_rgb_or_clip_at_fractional_negative_origin():
    source = Image.new('RGBA', (11, 9), (0, 255, 0, 0))
    ImageDraw.Draw(source).rectangle((1, 1, 8, 7), fill=(240, 20, 10, 255))
    canvas = Image.new('RGBA', (15, 15))
    bounds = place_rgba(canvas, source, (-2.25, -.75), scale=.93, rotation=12)
    pixels = np.asarray(canvas)
    assert bounds and bounds == canvas.getchannel('A').getbbox()
    assert np.all(pixels[..., 0][pixels[..., 3] > 8] > pixels[..., 1][pixels[..., 3] > 8])
    assert np.all(pixels[pixels[..., 3] == 0, :3] == 0)


def test_camera_subpixel_default_removes_whole_pixel_holds():
    source = Image.new('RGBA', (60, 40))
    place_rgba(source, dot(), (25, 20), anchor=(8.5, 8.5))
    smooth, legacy = [], []
    for step in range(21):
        settings = dict(offset_x=step*.1/60, offset_y=step*.07/40)
        smooth.append(VisualStyle(settings).apply(source.copy()))
        legacy.append(VisualStyle(dict(settings, transform_sampling='legacy')).apply(source.copy()))
    assert len({f.tobytes() for f in smooth}) == 21
    assert len({f.tobytes() for f in legacy}) < 7
    assert np.max(np.abs(centre(smooth[-1])-centre(smooth[0])-[2, 1.4])) < .045


def test_default_identity_and_rotation_match_pillow_orientation():
    source = Image.new('RGBA', (11, 11))
    source.putpixel((8, 5), (255, 255, 255, 255))
    assert VisualStyle({}).apply(source.copy()).tobytes() == source.tobytes()
    rotated = VisualStyle(dict(rotation=90)).apply(source.copy())
    assert np.linalg.norm(centre(rotated)-centre(source.rotate(90))) < .01


def test_layer_keyframes_and_scale_keep_fractional_values():
    source = Image.new('RGBA', (60, 40))
    place_rgba(source, dot(), (25, 20), anchor=(8.5, 8.5))
    animation = LayerAnimations({'layer:ink': {
        'x': {'keys': [{'time': 0, 'value': .5}, {'time': 1, 'value': .501}]},
        'scale': 1.002,
    }}, ['layer:ink'])
    frames = [animation.apply('layer:ink', source, SimpleNamespace(output_seconds=n/60)) for n in range(21)]
    assert len({frame.tobytes() for frame in frames}) == 21
    assert centre(frames[-1])[0] > centre(frames[0])[0]+.6


@pytest.mark.parametrize('settings', [dict(scale=0), dict(position=(float('nan'), 0)),
                                     dict(rotation=float('inf')), dict(anchor=(True, 0))])
def test_invalid_transforms_are_rejected(settings):
    with pytest.raises(ValueError):
        sample_rgba_tile(dot(), **{'position': (10, 10), **settings})


def test_huge_unclipped_transform_is_rejected_before_allocation():
    with pytest.raises(ValueError, match='budget'):
        sample_rgba_tile(dot(), (0, 0), scale=1e9)


def test_fractional_effect_mask_shift_has_coverage_and_no_opposite_edge_wrap():
    mask = Image.new('L', (20, 10))
    ImageDraw.Draw(mask).rectangle((0, 2, 3, 7), fill=255)
    a = np.asarray(translate_mask(mask, (.25, .1)))
    b = np.asarray(translate_mask(mask, (.5, .1)))
    assert not np.array_equal(a, b)
    assert 0 < a[4, 4] < b[4, 4] < 255
    assert np.all(a[:, -2:] == 0)


def test_lyric_art_entrance_preserves_authored_fractional_centre():
    from framerudiments.choreography import lyric_placements

    events = [{'frame': 60, 'end_frame': 120}]
    _, x, phase = next(lyric_placements(events, 60, fps=60, bpm=120,
                                      centre=120.125, programme_frames=180))
    assert phase == 'hold' and x == 120.125
    entering = [next(lyric_placements(events, f, fps=60, bpm=120,
                    centre=120.125, programme_frames=180))[1] for f in range(48, 60)]
    assert any(v != round(v) for v in entering)


def test_native_footage_fire_height_control_retains_fractional_scale():
    from framerudiments.fire_renderer import FireRenderer

    class Atlas:
        cell_size = (17, 17)

        def frame_at(self, seconds, repeat):
            return dot()

    renderer = object.__new__(FireRenderer)
    renderer.size, renderer.seed, renderer.repeat, renderer.atlas = (120, 80), 9, True, Atlas()
    renderer.sprite_loop = None
    frames = []
    for n in range(12):
        renderer.flame_height = .45+n*.0005
        frames.append(renderer._footage(1, beat=None).tobytes())
    assert len(set(frames)) == len(frames)


def test_rigid_tear_half_does_not_round_its_native_trajectory():
    from framerudiments.layer_transitions import _composite_rigid

    frames = []
    for n in range(16):
        frame = Image.new('RGBA', (60, 40))
        _composite_rigid(frame, dot(), (25, 20), (n*.1, n*.07, 0))
        frames.append(frame)
    assert len({f.tobytes() for f in frames}) == len(frames)
    assert np.max(np.abs(centre(frames[-1])-centre(frames[0])-[1.5, 1.05])) < .045
