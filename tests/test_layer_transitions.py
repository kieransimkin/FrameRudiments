from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
import pytest

from framerudiments import render_layer_transition
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_gpu import GPUUnsupported
from framerudiments.layer_transitions import _partition, shard_transform


def layer():
    image = Image.new('RGBA', (192, 128))
    draw = ImageDraw.Draw(image)
    draw.rectangle((40, 18, 145, 48), fill=(220, 180, 130, 255))
    draw.rectangle((63, 25, 83, 39), fill=(0, 0, 0, 0))
    return image


def graph(**settings):
    return EffectGraph({'nodes': [{'id': 'ink', 'type': 'source'},
        {'id': 'exit', 'type': 'layer_transition', 'inputs': ['ink'], **settings}], 'output': 'exit'})


def test_endpoints_source_immutability_and_transparent_layer():
    source = layer()
    before = source.tobytes()
    assert render_layer_transition(source, {'progress': 0}).tobytes() == before
    assert render_layer_transition(source, {'progress': 1}).getbbox() is None
    render_layer_transition(source, {'progress': .25})
    assert source.tobytes() == before
    assert render_layer_transition(Image.new('RGBA', source.size), {'progress': .3}).getbbox() is None


def test_every_texel_has_one_owner_even_on_shared_triangle_edges():
    parts = _partition(107, 29, 16, 3, 17)
    total = np.zeros((29, 107), dtype=np.uint16)
    for bounds, mask, ordinal in parts:
        x0, y0, x1, y1 = bounds
        total[y0:y1, x0:x1] += np.asarray(mask) > 0
    assert np.all(total == 1)
    assert len(parts) > 40


def test_zero_motion_preserves_glyph_counters_and_source_alpha():
    source = layer()
    output = render_layer_transition(source, dict(progress=.3, shard_gravity=0, shard_scatter=0, shard_spin=0))
    assert output.tobytes() == source.tobytes()
    assert output.getpixel((72, 32))[3] == 0


def test_seeded_seek_and_replay_do_not_need_history():
    source = layer()
    config = dict(progress=.25, shard_seed=93)
    original = deepcopy(config)
    first = render_layer_transition(source, config).tobytes()
    render_layer_transition(source, {**config, 'progress': .8})
    assert render_layer_transition(source, config).tobytes() == first
    assert render_layer_transition(source, {**config, 'shard_seed': 94}).tobytes() != first
    assert config == original


def test_analytic_gravity_accelerates_and_scales_with_the_canvas():
    config = dict(shard_duration=1, shard_gravity=4, shard_scatter=0, shard_spin=0)
    positions = [shard_transform(config, 1, (50, 30), (100, 100), p)[1] for p in (.1, .2, .3)]
    assert positions[2] - positions[1] > positions[1] - positions[0] > 0
    a = shard_transform(config, 1, (50, 30), (100, 100), .3)
    b = shard_transform(config, 1, (200, 120), (400, 400), .3)
    assert b[1] == pytest.approx(4*a[1])
    source = layer()
    y = []
    for progress in (.1, .2, .3):
        raster = render_layer_transition(source, {**config, 'progress': progress})
        alpha = np.asarray(raster.getchannel('A'), dtype=float)
        y.append(float((alpha*np.arange(128)[:, None]).sum()/alpha.sum()))
    assert y[2]-y[1] > y[1]-y[0] > 0


@pytest.mark.parametrize('settings', [
    {'progress': -1}, {'progress': float('nan')}, {'shard_seed': True},
    {'shard_columns': 1}, {'shard_rows': 65}, {'shard_columns': 64, 'shard_rows': 64},
    {'shard_duration': 0}, {'shard_gravity': float('inf')}, {'shard_scatter': -1},
    {'transition_style': 'unknown'}, {'unrecognised': 1},
])
def test_invalid_configuration_is_rejected(settings):
    with pytest.raises(ValueError):
        render_layer_transition(layer(), settings)


def test_graph_controls_timing_and_alpha_composition():
    source = layer()
    g = graph(progress=.2, timing={'start_beat': 4, 'duration_beats': 2})
    assert g.render({'ink': source}, context=SimpleNamespace(beat=4)).tobytes() == source.tobytes()
    assert g.render({'ink': source}, context=SimpleNamespace(beat=6)).getbbox() is None
    output = g.render({'ink': source}, parameter_values={('exit', 'progress'): .25})
    assert output.tobytes() == render_layer_transition(source, {'progress': .25}).tobytes()
    background = Image.new('RGBA', source.size, '#06233a')
    final = Image.alpha_composite(background, output)
    assert final.getpixel((0, 0)) == background.getpixel((0, 0))


def test_wrong_arity_and_misplaced_shard_fields_fail():
    with pytest.raises(ValueError):
        graph(inputs=[])
    with pytest.raises(ValueError):
        EffectGraph({'nodes': [{'id': 'x', 'type': 'source', 'shard_gravity': 2}], 'output': 'x'})


def test_gpu_auto_reports_cpu_reference_and_strict_gpu_rejects():
    gpu = SimpleNamespace(last_dispatch={})
    g = graph(progress=.25)
    source = layer()
    assert g.render({'ink': source}, gpu_backend=gpu).tobytes() == g.render({'ink': source}).tobytes()
    assert gpu.last_dispatch['cpu_fallbacks'] == 1
    with pytest.raises(GPUUnsupported):
        g.render({'ink': source}, gpu_backend=gpu, gpu_strict=True)


def test_rotation_cannot_expose_hidden_red_rgb():
    source = Image.new('RGBA', (192, 128), (255, 0, 0, 0))
    ImageDraw.Draw(source).rectangle((40, 18, 145, 48), fill=(0, 200, 240, 255))
    pixels = np.asarray(render_layer_transition(source, {'progress': .25}))
    assert np.any(pixels[..., 3] > 0)
    assert pixels[..., 0][pixels[..., 3] > 8].max() == 0


@pytest.mark.parametrize('style', ['shatter', 'tear'])
def test_native_compositor_runs_layer_transition_on_the_source_clock(tmp_path, style):
    import hashlib
    import wave
    from framerudiments import Project, Compositor

    audio = tmp_path / 'silence.wav'
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0'*8000)
    image = tmp_path / 'cutout.png'
    layer().save(image)
    def pinned(path):
        return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    data = dict(schema='framerudiments.project.v1', width=192, height=128, fps=60,
        purpose='visualiser', render_quality={'enabled': False},
        audio=dict(source=pinned(audio), sample_rate=8000, start_sample=0, end_sample=8000),
        clock=dict(bpm=120, authority='synthetic test', status='synthetic'),
        background={'colour': '#06233a'},
        layers=[dict(id='cutout', type='sprite', asset=pinned(image), center=[96, 64], width=192, crop_alpha=False)],
        effect_graph=dict(nodes=[dict(id='background', type='source'), dict(id='layer:cutout', type='source'),
            dict(id='exit', type='layer_transition', inputs=['layer:cutout'],
                 transition_style=style,
                 timing={'start_beat': 0, 'duration_beats': 1}),
            dict(id='final', type='composite', inputs=['background', 'exit'])], output='final'))
    original = deepcopy(data)
    compositor = Compositor(Project(data, tmp_path))
    try:
        first, _ = compositor.frame(0, apply_quality=False)
        last, _ = compositor.frame(30, apply_quality=False)
        assert first.getpixel((50, 25)) == (220, 180, 130)
        assert last.getpixel((50, 25)) == (6, 35, 58)
    finally:
        compositor.close()
    assert data == original
