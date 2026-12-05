from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
import pytest

from framerudiments import render_layer_transition
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_gpu import GPUUnsupported
from framerudiments.layer_transitions import _composite_rigid, _tear_partition, tear_transform


def plate():
    image = Image.new('RGBA', (192, 128))
    ImageDraw.Draw(image).rectangle((24, 35, 168, 78), fill=(0, 200, 240, 255))
    return image


def config(**values):
    return dict(transition_style='tear', **values)


def test_tear_endpoints_immutable_inputs_and_empty_layer():
    source = plate()
    before = source.tobytes()
    settings = config(progress=.45)
    original = deepcopy(settings)
    render_layer_transition(source, settings)
    assert settings == original and source.tobytes() == before
    assert render_layer_transition(source, config(progress=0)).tobytes() == before
    assert render_layer_transition(source, config(progress=1)).getbbox() is None
    assert render_layer_transition(Image.new('RGBA', source.size), settings).getbbox() is None


@pytest.mark.parametrize('axis', ['vertical', 'horizontal'])
def test_two_complementary_halves_own_each_texel_once(axis):
    masks, seam = _tear_partition(145, 44, axis, .5, .035, 32, 41)
    assert len(masks) == 2
    assert np.all(np.asarray(masks[0], dtype='uint16')+np.asarray(masks[1], dtype='uint16') == 255)
    assert all(mask.getbbox() for mask in masks)
    assert len(set(seam)) > 1
    other, _ = _tear_partition(145, 44, axis, .5, .035, 32, 42)
    assert masks[0].tobytes() != other[0].tobytes()


def test_crack_grows_before_the_halves_accelerate_away():
    source = plate()
    a = np.asarray(render_layer_transition(source, config(progress=.03)).getchannel('A'))
    b = np.asarray(render_layer_transition(source, config(progress=.15)).getchannel('A'))
    assert b.sum() < a.sum() < np.asarray(source.getchannel('A')).sum()
    assert np.all(b <= a)
    assert tear_transform(config(), 0, source.size, .15) == (0., 0., 0.)


def test_split_renders_two_separate_pieces_instead_of_a_shard_grid():
    image = render_layer_transition(plate(), config(progress=.5, tear_gravity=0, tear_spin=0, tear_separation=.7))
    row = np.asarray(image.getchannel('A'))[55] > 0
    runs = np.diff(np.r_[False, row, False].astype(int))
    assert (runs == 1).sum() == 2
    assert row[40] and row[152] and not row[96]


def test_open_seam_does_not_heal_when_the_fall_begins():
    settings = config(tear_gravity=0, tear_separation=0, tear_spin=0)
    before = render_layer_transition(plate(), {**settings, 'progress': .17999})
    after = render_layer_transition(plate(), {**settings, 'progress': .18001})
    assert before.tobytes() == after.tobytes()


def test_gravity_accelerates_on_the_absolute_clock_and_scales_with_canvas():
    settings = config(tear_duration=1, tear_gravity=4, tear_separation=0, tear_spin=0)
    dy = [tear_transform(settings, 0, (192, 128), p)[1] for p in (.3, .4, .5)]
    assert dy[2]-dy[1] > dy[1]-dy[0] > 0
    assert tear_transform(settings, 0, (768, 512), .4)[1] == pytest.approx(4*dy[1])
    centres = []
    for progress in (.3, .4, .5):
        alpha = np.asarray(render_layer_transition(plate(), {**settings, 'progress': progress}).getchannel('A'), dtype=float)
        centres.append(float((alpha*np.arange(128)[:, None]).sum()/alpha.sum()))
    assert centres[2]-centres[1] > centres[1]-centres[0] > 0


def test_horizontal_seam_separates_along_its_normal():
    a = tear_transform(config(tear_axis='horizontal', tear_gravity=0), 0, (192, 128), .5)
    b = tear_transform(config(tear_axis='horizontal', tear_gravity=0), 1, (192, 128), .5)
    assert a[0] == b[0] == 0 and a[1] < 0 < b[1]


def test_seeded_seek_and_replay_are_identical_and_hidden_rgb_stays_hidden():
    source = Image.new('RGBA', (192, 128), (255, 0, 0, 0))
    ImageDraw.Draw(source).rectangle((24, 35, 168, 78), fill=(0, 200, 240, 255))
    settings = config(progress=.45, tear_seed=97)
    first = render_layer_transition(source, settings)
    render_layer_transition(source, config(progress=.9, tear_seed=97))
    assert render_layer_transition(source, settings).tobytes() == first.tobytes()
    pixels = np.asarray(first)
    assert pixels[..., 0][pixels[..., 3] > 8].max() == 0


def test_native_graph_timing_progress_and_explicit_cpu_fallback():
    graph = EffectGraph(dict(nodes=[dict(id='plate', type='source'),
        dict(id='exit', type='layer_transition', inputs=['plate'], **config(),
             timing={'start_beat': 4, 'duration_beats': 2})], output='exit'))
    source = plate()
    assert graph.render({'plate': source}, context=SimpleNamespace(beat=4)).tobytes() == source.tobytes()
    assert graph.render({'plate': source}, context=SimpleNamespace(beat=6)).getbbox() is None
    gpu = SimpleNamespace(last_dispatch={})
    actual = graph.render({'plate': source}, parameter_values={('exit', 'progress'): .45}, gpu_backend=gpu)
    assert actual.tobytes() == render_layer_transition(source, config(progress=.45)).tobytes()
    assert gpu.last_dispatch['cpu_fallbacks'] == 1
    with pytest.raises(GPUUnsupported):
        graph.render({'plate': source}, gpu_backend=gpu, gpu_strict=True)


@pytest.mark.parametrize('settings', [
    {'tear_axis': 'diagonal'}, {'tear_axis': []}, {'tear_position': 0}, {'tear_jaggedness': float('nan')},
    {'tear_segments': 0}, {'tear_seed': True}, {'tear_duration': 0},
    {'tear_gravity': float('inf')}, {'tear_separation': -1}, {'tear_spin': -1},
    {'tear_open_fraction': .75}, {'shard_columns': 8},
])
def test_invalid_tear_settings_fail(settings):
    with pytest.raises(ValueError):
        render_layer_transition(plate(), config(progress=.4, **settings))


def test_tear_fields_cannot_silently_attach_to_other_graph_nodes():
    with pytest.raises(ValueError):
        EffectGraph(dict(nodes=[dict(id='x', type='source', tear_gravity=2)], output='x'))


def test_extreme_dimensions_and_rotated_half_are_bounded_before_allocation():
    with pytest.raises(ValueError):
        render_layer_transition(Image.new('RGBA', (16385, 2)), config(progress=.5))
    image = Image.new('RGBA', (16384, 128))
    with pytest.raises(ValueError, match='rotated half'):
        _composite_rigid(image, image, (8192, 64), (0, 0, 45))
