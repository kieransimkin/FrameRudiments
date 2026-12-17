"""Catalogue coverage and actual native/recording-driven rendering regressions."""
from copy import deepcopy
import json

from PIL import Image, ImageDraw
import pytest

from framerudiments.effect_controls_catalogue import effect_controls_catalogue
from framerudiments.effect_graph import EffectGraph, KINDS
from framerudiments.effect_graph_modulation import EffectGraphControls
from framerudiments.layer_transitions import SHARD_CONTROL_RANGES, TEAR_CONTROL_RANGES
from framerudiments.natural_materials import NaturalMaterial, NaturalMaterialLayer
from framerudiments.parameter_modulation import ParameterModulations
from framerudiments.renderer_modulation import RendererModulations
from framerudiments.rudiment_renderers import default_renderers
from framerudiments.temporal_fx_m11 import (
    NativeTemporalFX, temporal_fx_bounds, temporal_parameter_descriptors,
)
from framerudiments.visualiser_parameters import VisualiserModulations
from framerudiments.visualisers import apply_palette_grade
from test_water_modulation import context, project, recording


def native_project(directory):
    result = project(directory)
    result.frame_count, result.fps, result.sample_rate = 240, 60, 48000
    result.start_sample, result.end_sample, result.inputs = 0, 4 * 48000, []
    return result


def test_catalogue_covers_every_registered_family_and_uses_native_descriptors():
    catalogue = effect_controls_catalogue()
    sections = catalogue['sections']
    registry = default_renderers()
    assert set(sections['renderers']) == set(registry.names)
    assert {row['kind'] for row in sections['graph'].values()} == KINDS
    for kind, parameter in [('bitmap_camera', 'field_camera_zoom'), ('space_flight', 'space_yaw'),
                            ('ai_redetail', 'ai_stability')]:
        row = sections['graph'][kind]
        assert row['configuration_required']
        assert row['configuration'] == {}
        assert row['parameters'][parameter]['bindable']
    assert {key.split('/')[0] for key in sections['materials']} == {
        'water', 'rain', 'fog', 'snow', 'fire', 'ice'}
    for name, row in sections['renderers'].items():
        assert row['parameters'] == registry.parameter_descriptors(name)
        assert row['parameters'], name
    shatter = sections['graph']['layer_transition/shatter']['parameters']
    assert set(SHARD_CONTROL_RANGES) <= shatter.keys()
    assert shatter['shard_gravity']['default'] == 10
    assert shatter['shard_spin']['units'] == 'degrees_per_second'
    assert shatter['timing.preset']['bindable']
    assert not shatter['timing.steps']['bindable']
    tear = sections['graph']['layer_transition/tear']['parameters']
    assert set(TEAR_CONTROL_RANGES) <= tear.keys()
    assert not (set(SHARD_CONTROL_RANGES) & tear.keys())
    assert sections['renderers']['rangoli']['parameters']['petals']['type'] == 'integer'
    assert 'light_direction' in sections['renderers']['spatial-music-terrain']['parameters']
    assert sections['renderers']['spatial-music-terrain']['parameters']['seed']['bounds'][1] == 2147483647
    assert json.loads(json.dumps(catalogue, allow_nan=False)) == catalogue


@pytest.mark.parametrize('target', list(SHARD_CONTROL_RANGES))
def test_shatter_movement_controls_use_real_fft_peak_and_native_motion(tmp_path, target):
    motion = recording(tmp_path)
    g = EffectGraph({'nodes': [{'id': 'ink', 'type': 'source'},
        {'id': 'exit', 'type': 'layer_transition', 'inputs': ['ink']}], 'output': 'exit'})
    original = deepcopy(g.nodes['exit'].config)
    interval = [.1, .55] if target == 'shard_duration' else list(SHARD_CONTROL_RANGES[target])
    controls = EffectGraphControls(project(tmp_path), g, [
        dict(node='exit', property=target, motion=motion, axis='band_000', range=interval),
        dict(node='exit', property='progress', motion=motion, axis='peak', range=[.15, .35]),
        dict(node='exit', property='opacity', motion=dict(kind='named', pattern='circle', rate=.25),
             axis='x', range=[.7, 1]),
    ], context)
    source = Image.new('RGBA', (192, 128))
    ImageDraw.Draw(source).rectangle((50, 20, 140, 45), fill='orange')
    pixels = {n: g.render({'ink': source}, parameter_values=controls.values(context(n), g)).tobytes()
              for n in (0, 30, 50)}
    assert pixels[0] != pixels[30] != pixels[50]
    assert g.render({'ink': source}, parameter_values=controls.values(context(30), g)).tobytes() == pixels[30]
    assert g.nodes['exit'].config == original
    with pytest.raises(ValueError):
        g.validate_control_target('exit', 'shard_columns')


def test_shatter_timing_choices_share_existing_transition_timing_and_joint_validation():
    g = EffectGraph({'nodes': [{'id': 'ink', 'type': 'source'},
        {'id': 'exit', 'type': 'layer_transition', 'inputs': ['ink'],
         'timing': {'duration_beats': 2, 'period_beats': 4, 'repeat': 'loop'}}], 'output': 'exit'})
    changed = g.apply_control_values({('exit', 'timing.preset'): 'triangle',
                                     ('exit', 'timing.phase_beats'): .5})
    assert changed.nodes['exit'].config['timing']['preset'] == 'triangle'
    with pytest.raises(ValueError):
        g.apply_control_values({('exit', 'timing.duration_beats'): 8})
    assert 'preset' not in g.nodes['exit'].config['timing']


@pytest.mark.parametrize('target', list(TEAR_CONTROL_RANGES))
def test_tear_movement_controls_are_style_specific_and_sample_native_sources(tmp_path, target):
    motion = recording(tmp_path)
    g = EffectGraph({'nodes': [{'id': 'ink', 'type': 'source'},
        {'id': 'exit', 'type': 'layer_transition', 'transition_style': 'tear',
         'inputs': ['ink'], 'tear_gravity': 2, 'tear_duration': .35}], 'output': 'exit'})
    ranges = {'tear_duration': [.1, .55], 'tear_gravity': [0, 8],
              'tear_separation': [.05, .5], 'tear_spin': [0, 180], 'tear_open_fraction': [.05, .2]}
    controls = EffectGraphControls(project(tmp_path), g, [
        dict(node='exit', property=target, motion=motion, axis='band_000', range=ranges[target]),
        dict(node='exit', property='progress', motion=motion, axis='peak', range=[.25, .4]),
        dict(node='exit', property='opacity', motion=dict(kind='named', pattern='circle', rate=.25),
             axis='x', range=[.6, 1]),
    ], context)
    image = Image.new('RGBA', (192, 128))
    ImageDraw.Draw(image).rectangle((50, 20, 140, 50), fill='orange')
    first = g.render({'ink': image}, parameter_values=controls.values(context(0), g))
    current = g.render({'ink': image}, parameter_values=controls.values(context(30), g))
    assert first.tobytes() != current.tobytes()
    g.render({'ink': image}, parameter_values=controls.values(context(90), g))
    assert g.render({'ink': image}, parameter_values=controls.values(context(30), g)).tobytes() == current.tobytes()
    with pytest.raises(ValueError, match='control target'):
        EffectGraphControls(None, g, [dict(node='exit', property='shard_gravity')], None)
    assert 'tear_spin' not in g.nodes['exit'].config


def test_ice_actual_pixels_and_layer_intensity_are_seek_safe(tmp_path):
    material = NaturalMaterial((64, 64), 'ice')
    baseline = material.render(.25).tobytes()
    for name, value in {'scale': 3, 'turbulence': 1.8, 'glow': 1.9}.items():
        assert material.render(.25, controls={name: value}).tobytes() != baseline
    assert material.render(.25).tobytes() == baseline
    motion = recording(tmp_path)
    cfg = dict(id='ice', kind='ice', bounds=[0, 0, 64, 64], drive=.8, modulations=[
        dict(target='style.scale', motion=motion, axis='band_000', range=[.25, 4]),
        dict(target='style.drive', motion=motion, axis='peak', range=[0, 1]),
        dict(target='style.glow', motion=dict(kind='named', pattern='circle', rate=.25),
             axis='x', range=[0, 2]),
    ])
    layer = NaturalMaterialLayer(project(tmp_path), cfg, context)
    blank = Image.new('RGBA', (64, 64))
    assert layer.draw(blank.copy(), context(0)) is None
    current = blank.copy()
    assert layer.draw(current, context(30)) is not None
    again = blank.copy()
    layer.draw(blank.copy(), context(90))
    layer.draw(again, context(30))
    assert current.tobytes() == again.tobytes()
    with pytest.raises(ValueError):
        material.render(.25, controls={'speed': 3})


TEMPORAL = {'motion_echoes': {'count': 1, 'delay_frames': 1},
            'directional_blur': {}, 'slit_scan': {}}


@pytest.mark.parametrize('target,desc', list(temporal_parameter_descriptors(TEMPORAL).items()))
def test_every_temporal_parameter_resolves_before_tap_admission(tmp_path, target, desc):
    motion = recording(tmp_path)
    row = dict(target=target, motion=motion, axis='band_000')
    row.update(choices=desc['choices']) if 'choices' in desc else row.update(range=desc['range'])
    owner = NativeTemporalFX(native_project(tmp_path), {**TEMPORAL, 'modulations': [row]}, context)
    plan = owner.plan(30)
    _, stage, name = target.split('.')
    values = dict(dict(plan.modulation_values)[target])
    assert plan.settings()[stage][name] == values['value']
    assert plan.limits['unique_frame_taps'] <= 48
    pixels = {n: Image.new('RGB', owner.size, (n % 255, n * 3 % 255, 128))
              for n in plan.source_frames}
    output, report = owner.apply(pixels, plan, context(30))
    assert report['parameters'][stage][name] == values['value']
    owner.plan(90)
    assert owner.plan(30) == plan
    assert output.tobytes() == owner.apply(pixels, plan, context(30))[0].tobytes()


def test_temporal_joint_limits_and_dynamic_cache_reach_include_remap(tmp_path):
    assert temporal_fx_bounds({'motion_echoes': {}}) == (6, 0)
    assert temporal_fx_bounds({'directional_blur': {}}) == (4, 0)
    assert temporal_fx_bounds({'slit_scan': {}}) == (8, 0)
    row = dict(target='temporal_fx.motion_echoes.delay_frames',
               motion=recording(tmp_path), axis='peak', range=[1, 32])
    config = {'motion_echoes': {'count': 12}, 'modulations': [row],
              'time_remap': {'output_start': 20, 'output_end': 80, 'source_start': 0, 'rate': [1, 2]}}
    owner = NativeTemporalFX(native_project(tmp_path), config, context)
    with pytest.raises(ValueError, match='32-frame'):
        owner.plan(30)
    past, future = temporal_fx_bounds(config)
    assert past > 32 and future >= 1


def test_renderer_appearance_choices_and_full_numeric_ranges_use_native_sampler(tmp_path):
    registry = default_renderers()
    motion = recording(tmp_path)
    rows = [dict(target='style.fill', choices=['red', 'blue'], motion=motion, axis='peak'),
            dict(target='style.petals', range=[3, 128], motion=motion, axis='band_000'),
            dict(target='style.rotation_gain', range=[12000, 24000], motion=motion, axis='band_000'),
            dict(target='visual.palette', choices=['aurora', 'ember'], motion=motion, axis='peak')]
    # Use the existing palette registry rather than invented names.
    from framerudiments.visual_style import PALETTES
    rows[-1]['choices'] = list(PALETTES)[:2]
    owner = RendererModulations(project(tmp_path), rows, context, registry=registry,
        name='rangoli', size=(128, 128), base_style={}, base_visual={})
    first = owner.apply(context(0), {}, {})
    current = owner.apply(context(30), {}, {})
    assert first != current
    assert type(current[0]['petals']) is int
    assert current[2]['style.petals']['consumed_value'] == current[0]['petals']
    assert 12000 <= current[0]['rotation_gain'] <= 24000
    registry.create('rangoli', (128, 128), current[0])
    owner.apply(context(90), {}, {})
    assert owner.apply(context(30), {}, {}) == current
    with pytest.raises(ValueError):
        RendererModulations(None, [dict(target='style.backend', choices=['cpu', 'gpu'])], None,
            registry=registry, name='spatial-music-terrain', size=(128, 128), base_style={}, base_visual={})


def test_visualiser_grade_and_input_mix_are_detached_native_parameters(tmp_path):
    motion = recording(tmp_path)
    spec = dict(input_mix=.65, output_palette_grade={'stops': ['#000000', '#ffffff'], 'amount': 1},
        modulations=[dict(target='effect.input_mix', motion=motion, axis='peak', range=[.001, 1]),
                     dict(target='effect.output_palette_grade.amount', motion=motion, axis='band_000', range=[0, 1]),
                     dict(target='effect.output_palette_grade.stops.1.r', motion=dict(kind='named', pattern='circle', rate=.25),
                          axis='x', range=[0, 255])])
    before = deepcopy(spec)
    owner = VisualiserModulations(project(tmp_path), spec, context)
    quiet = owner.apply(context(0), spec)
    mix, grade, report = owner.apply(context(30), spec)
    assert quiet[0] != mix and len(report) == 3
    image = Image.new('RGBA', (16, 16), (180, 150, 120, 100))
    result = apply_palette_grade(image, grade)
    assert result.tobytes() != image.tobytes()
    assert result.getchannel('A').tobytes() == image.getchannel('A').tobytes()
    assert spec == before


def test_invalid_typed_targets_and_choices_fail_before_motion_io():
    for row in ({'target': 'unknown', 'motion': {}},
                {'target': 'axis', 'choices': ['x', 'bad'], 'motion': {}},
                {'target': 'axis', 'range': [0, 1], 'motion': {}}):
        with pytest.raises(ValueError):
            ParameterModulations(None, [row], None, {'axis': {'type': 'enum', 'choices': ['x', 'y']}}, label='test')


def test_typed_integer_choices_and_extended_timing_ranges_reach_native_consumers(tmp_path):
    motion = recording(tmp_path)
    controls = ParameterModulations(project(tmp_path), [dict(target='count', choices=[1.0, 8.0],
        motion=motion, axis='peak')], context, {'count': {'type': 'integer', 'range': [1, 8]}}, label='test')
    assert type(controls.apply(context(30), {'count': 1})[0]['count']) is int
    g = EffectGraph({'nodes': [{'id': 'ink', 'type': 'source'},
        {'id': 'exit', 'type': 'layer_transition', 'inputs': ['ink'],
         'timing': {'duration_beats': 2}}], 'output': 'exit'})
    driver = EffectGraphControls(project(tmp_path), g, [dict(node='exit', property='timing.start_beat',
        motion=motion, axis='band_000', range=[50000, 100000])], context)
    values = driver.values(context(30), g)
    assert 50000 <= values[('exit', 'timing.start_beat')] <= 100000
    assert g.apply_control_values(values).nodes['exit'].config['timing']['start_beat'] > 50000


def test_effect_chain_sends_native_mix_and_grade_to_actual_frame_stage(tmp_path, monkeypatch):
    from framerudiments.visualisers import EffectChain
    motion = recording(tmp_path)
    p = native_project(tmp_path)
    p.data = {}
    spec = dict(id='controlled', engine='butterchurn', input_mix=.65, seed=0,
        preset={'path': 'unused-by-spy'}, output_palette_grade={'stops': ['#000000', '#ff0000'], 'amount': 1},
        modulations=[dict(target='effect.input_mix', motion=motion, axis='peak', range=[.01, 1]),
                     dict(target='effect.output_palette_grade.amount', motion=motion, axis='band_000', range=[0, 1])])
    calls = []
    class Backend:
        evidence = {'engine': 'test-stage-spy'}
        def __init__(self, *args, **kwargs):
            self.mix = args[3]
        def set_input_mix(self, value):
            self.mix = value
        def process(self, image, ctx, pcm):
            calls.append((ctx.frame, self.mix))
            return image.copy()
        def close(self):
            pass
    class Audio:
        evidence = {'source': 'test-only'}
        def __init__(self, *args):
            pass
        def at(self, frame):
            return []
        def close(self):
            pass
    monkeypatch.setattr('framerudiments.visualisers.EffectAudio', Audio)
    chain = EffectChain(p, [spec], None, tmp_path, factories={'butterchurn': Backend}, context_at=context)
    try:
        image = Image.new('RGBA', (64, 64), (160, 160, 160, 255))
        first = chain.process(image, context(0))
        for frame in range(1, 31):
            current = chain.process(image, context(frame))
        assert calls[0][1] != calls[-1][1]
        assert first.tobytes() != current.tobytes()
        evidence = chain.evidence()
        assert evidence['parameter_modulations'][0]
        assert evidence['parameter_modulation_last_values'][0]['effect.input_mix']['value'] == calls[-1][1]
        with pytest.raises(ValueError, match='sequential'):
            chain.process(image, context(2))
    finally:
        chain.close()
