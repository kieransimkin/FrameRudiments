"""Auditable inventory of FrameRudiments-owned effect/control surfaces.

Discovery uses the rendering registries and validators; it executes no shader,
audio analysis, native motion or optional engine and opens no media.
"""
from copy import deepcopy

from . import __version__
from .bundled_gl_transitions import shader_catalogue
from .effect_graph import EffectGraph, KINDS, TRANSITION_KINDS, TRANSITION_STYLES
from .effect_graph_fields import FIELD_TYPES
from .effect_graph_filter import FILTER_TYPES
from .optics import MODES as OPTICAL_MODES
from .effect_graph_layer_styles import STYLE_TYPES
from .effect_graph_raster import RASTER_TYPES
from .effect_graph_spatial import WARP_TYPES
from .material_controls import LAYER_CONTROL_RANGES, material_control_ranges
from .rudiment_renderers import default_renderers
from .temporal_fx_m11 import temporal_parameter_descriptors
from .visual_style import VISUAL_RANGES
from .visualiser_parameters import visualiser_parameter_descriptors

SCHEMA = 'framerudiments.effect-controls-catalogue.v1'
SECTIONS = ('renderers', 'graph', 'materials', 'visual', 'temporal', 'particles',
            'full_frame', 'composition')

# These references satisfy the graph's schema checks. Discovery never renders
# the graph, resolves the references or includes them in the returned config.
DISCOVERY_ASSETS = {
    'sam_matte': {'sam_target': 'squirrel'},
    'bitmap_camera': {'bitmap_manifest': 'catalogue.dzi'},
    'space_flight': {'space_survey': {'path': 'catalogue.json', 'sha256': '0' * 64}},
}
ASSET_REQUIREMENTS = {
    'sam_matte': 'Local SAM 2.1 Tiny and Grounding DINO Tiny for named targets',
    'ai_redetail': 'Offline RasterMoves upscaler, optional refiner and OpenCV for temporal stability',
    'bitmap_camera': 'local Deep Zoom .dzi manifest',
    'space_flight': 'local SHA-256-pinned space survey manifest',
}


def _graph_entry(kind, config=None):
    config = {} if config is None else config
    if kind in {'pinned_lut', 'pinned_overlay'}:
        from .effect_graph_parameters import pinned_asset_parameter_descriptors
        return {'kind': kind, 'configuration': config,
                'binding': 'effect_graph_controls: node + property',
                'parameters': pinned_asset_parameter_descriptors(kind),
                'fixed': ['id', 'inputs', 'asset hashes', 'asset format'],
                'validation': 'native_scalar_schema; full graph validates supplied assets',
                'configuration_required': ('local digest-pinned LUT and encoding' if kind == 'pinned_lut'
                                           else 'local digest-pinned visual video and frame ordinal')}
    inputs = (['a', 'b', 'mask', 'mask2'] if config.get('transition_style') == 'edge_mesh_region_morph' else
              ['a', 'b', 'mask'] if config.get('transition_style') == 'matte' or config.get('optic')=='masked_mix' else
              ['a', 'b'] if kind in {'transition', 'gl_transition', 'composite', 'matte'} or
              config.get('optic') in ('cube_strip','stereo_anaglyph','stereo_side_by_side','history_shutter','depth_path_stroke') or config.get('warp_type') == 'displacement' else ['a'])
    node = {'id': 'effect', 'type': kind, 'inputs': inputs,
            **DISCOVERY_ASSETS.get(kind, {}), **config}
    if config.get('optic') in ('path_trim_stroke','path_texture_stamps','path_fill_polygon'):
        # Validate discovery against an explicit representative polyline, not
        # a fabricated project asset. The caller still supplies real geometry.
        node['optic_path_spec'] = ({'points': [[.1,.2],[.9,.2],[.5,.8]], 'closed': True}
                                  if config.get('optic')=='path_fill_polygon' else
                                  {'points': [[.1, .5], [.9, .5]], 'closed': False})
    if config.get('optic') == 'point_lattice':
        node['optic_lattice_spec']={'counts':[3,3,2],'extents':[3,3,3],'camera':{},'color':'white'}
    if config.get('optic') == 'depth_path_stroke':
        node['optic_world_path_spec']={'points':[[-2,0,0],[2,0,0]],'camera':{},'near':1,'far':40}
    if kind == 'source':
        node.pop('inputs')
    if kind in TRANSITION_KINDS:
        node['timing'] = {'repeat': 'loop', 'duration_beats': 4, 'period_beats': 4}
    if kind == 'spectral_displacement' or config.get('transition_style') == 'spectral':
        node['bands'] = [{'id': 'band', 'source_color': '#ff0000'}]
    graph = EffectGraph({'nodes': [
        {'id': key, 'type': 'source'} for key in ('a', 'b', 'mask', 'mask2')
    ] + [node], 'output': 'effect'})
    entry = {'kind': kind, 'configuration': config,
             'binding': 'effect_graph_controls: node + property',
             'parameters': graph.control_descriptors('effect'),
             'fixed': ['id', 'inputs', 'asset/shader references', 'band/stop array topology'],
             'validation': 'native_graph_with_frame_local_joint_constraints'}
    if config.get('optic') in ('path_trim_stroke','path_texture_stamps','path_fill_polygon'):
        entry['configuration_required'] = 'explicit normalized points and closed flag'
    if config.get('optic') == 'point_lattice':
        entry['configuration_required']='explicit world-space lattice count, extents, camera and color'
    if config.get('optic') == 'depth_path_stroke':
        entry['configuration_required']='explicit world path, camera and calibrated linear depth plate'
    if kind in ASSET_REQUIREMENTS:
        entry['configuration_required'] = ASSET_REQUIREMENTS[kind]
    return entry


def _graph_catalogue():
    rows = {}
    variants = {
        'procedural_field': ('field_type', FIELD_TYPES),
        'layer_style': ('style_type', STYLE_TYPES),
        'spatial_warp': ('warp_type', WARP_TYPES),
        'raster_effect': ('raster_type', RASTER_TYPES),
        'filter': ('filter_type', FILTER_TYPES),
        'optical': ('optic', OPTICAL_MODES),
        'transition': ('transition_style', TRANSITION_STYLES - {'gl_transition'}),
        'layer_transition': ('transition_style', ('shatter', 'tear', 'particle_drift')),
    }
    for kind in sorted(KINDS):
        if kind == 'gl_transition':
            for shader in shader_catalogue():
                rows[f'{kind}/{shader["id"]}'] = _graph_entry(kind, {'shader': shader})
        elif kind in variants:
            key, values = variants[kind]
            for value in sorted(values):
                rows[f'{kind}/{value}'] = _graph_entry(kind, {key: value})
        else:
            rows[kind] = _graph_entry(kind)
    # A shader is a reviewed SHA-pinned project input; discovery must not invent
    # a trusted source or compile one. Only the host-owned uniforms are bound.
    rows['transition/gl_transition'] = {
        'kind': 'transition', 'binding': 'effect_graph_controls: node + property',
        'parameters': {key: {'type': 'number', 'range': bounds, 'bindable': True}
                       for key, bounds in {'progress': [0, 1], 'opacity': [0, 1],
                           'time_seconds': [0, 1e8], 'time_delta_seconds': [0, 3600]}.items()},
        'fixed': ['reviewed shader bytes/hash', 'passes', 'input arity', 'max_pass_bytes',
                  'shader-owned constants/custom uniforms'],
        'configuration_required': 'pinned trusted_shader; timing controls require authored timing',
    }
    return rows


def _range_rows(ranges, prefix='style.'):
    return {prefix + key: {'type': 'number', 'range': list(bounds[:2]), 'bindable': True}
            for key, bounds in ranges.items()}


def effect_controls_catalogue(section=None):
    if section is not None and section not in SECTIONS:
        raise ValueError('Unknown effect control catalogue section')
    rows = {}
    if section in (None, 'renderers'):
        registry = default_renderers()
        rows['renderers'] = {name: {'parameters': registry.parameter_descriptors(name),
            'binding': 'layer.modulations: style.*; shared visual.*',
            'history': 'observed native motion/StemLab samples; unchanged source interpretation',
            'fixed': ['renderer identity', 'motion dimensions/axes contract', 'history allocation',
                      'backend', 'pinned assets', 'calibrated FFT source interpretation'],
            'parameter_scope': 'shared constructor fields; actual use depends on variant'}
            for name in registry.names}
    if section in (None, 'graph'):
        rows['graph'] = _graph_catalogue()
    if section in (None, 'materials'):
        from .fire_renderer import METHODS
        rows['materials'] = {}
        for kind in ('water', 'rain', 'fog', 'snow', 'ice', 'fire'):
            for method in METHODS if kind == 'fire' else (None,):
                name = kind + ('/' + method if method else '')
                rows['materials'][name] = {'parameters': _range_rows({
                    **material_control_ranges(kind, method, palette=True), **LAYER_CONTROL_RANGES}),
                    'binding': 'layer.modulations',
                    'fixed': ['method/backend', 'seed', 'resolution/grid', 'asset hashes',
                              'simulation/source clock', 'speed/time offsets']
                              + (['style.surface_curve'] if method == 'alcohol' else []),
                    'conditional': 'palette_vertical requires an authored fire palette; alcohol uses its surface colour ramp'}
    if section in (None, 'visual'):
        from .scoped_effects import CHOICE_TARGETS
        rows['visual'] = {'parameters': _range_rows(VISUAL_RANGES, 'visual.'),
            'choice_targets': sorted(CHOICE_TARGETS),
            'binding': 'layer.modulations; element_effects; post_effects; engine input/feedback/output stages',
            'fixed': ['stage identity/order', 'input/output surfaces'],
            'alpha': 'source alpha preserved by the selected native effect'}
    if section in (None, 'temporal'):
        from .quality_effects import TemporalShutter
        rows['temporal'] = {
            'shutter': {'parameters': _range_rows(TemporalShutter._RANGES, 'temporal.'),
                        'binding': 'post_effects.temporal.modulations'},
            'native_fx': {'parameters': temporal_parameter_descriptors({
                'motion_echoes': {}, 'directional_blur': {}, 'slit_scan': {}}),
                'binding': 'post_effects.temporal_fx.modulations',
                'fixed': ['time_remap rational rate or integrated rate_keys/window/interpolation', 'repeat boundary'],
                'budget': '32-frame history; 48 native taps; 256 MiB RGB; joint count*delay <=32'},
            'feedback': {'parameters': {}, 'classification': 'fixed_recurrence',
                'reason': 'delay/tap weights/reset/checkpoint identity define accumulated history',
                'appearance_control': 'modulate the input/output graph or scoped stage around the recurrence'},
        }
    if section in (None, 'particles'):
        from .particle_engine import PARAMETERS
        from .lyric_indicator import ALLOWED_MODULATIONS
        rows['particles'] = {
            'emitter': {'parameters': _range_rows(PARAMETERS), 'binding': 'layer.modulations',
                        'history': 'native per-birth/frame sampling; existing active-particle budgets'},
            'word_indicator': {'targets': sorted(ALLOWED_MODULATIONS),
                               'binding': 'word_indicator.modulations',
                               'fixed': ['word/cue ledger', 'font/asset hashes']},
        }
    if section in (None, 'full_frame'):
        rows['full_frame'] = {engine: {'parameters': visualiser_parameter_descriptors({
            'output_palette_grade': {'stops': ['#000000', '#ffffff'], 'amount': 1}}),
            'binding': 'effects[].modulations',
            'additional_controls': 'composite.modulations and input/feedback/output EffectStage modulations',
            'fixed': ['engine/preset code/hash', 'seed', 'processing scale/mesh allocation', 'preset timeline'],
            'history': 'sequential exact encoded frames and existing PCM window',
            'preset_scope': 'all installed presets share these host controls; internal preset variables are opaque'}
            for engine in ('butterchurn', 'projectm')}
    if section in (None, 'composition'):
        rows['composition'] = {
            'transition_chain': {'classification': 'expanded_native_graph',
                'control_route': 'each expanded stage uses the transition/effect property contracts above'},
            'layer_animation_and_masks': {'classification': 'keyframed_or_graph_equivalent',
                'control_route': 'graph opacity/spatial_warp/matte on the isolated layer',
                'fixed': ['track/source identity', 'clip vertex topology', 'authored schedule']},
            'rich_text': {'classification': 'layout_static_graph_appearance',
                'control_route': 'graph outline, bevel, emboss, gradient_overlay, inner/outer_glow, drop_shadow',
                'fixed': ['font bytes/hash', 'word layout and timing', 'native text effect configuration'],
                'note': 'graph effects process rasterised text; they do not edit font layout or imply pixel parity'},
            'burn_and_freeze': {'classification': 'caller_sampled_native_utilities',
                'parameters': {'progress': {'range': [0, 1]}},
                'control_route': 'NaturalMaterial.burn/freeze accept caller-sampled progress; no project layer binding'},
            'external_filters': {'classification': 'separate_pinned_adapter',
                'fixed': ['OpenFX binary/manifest/license', 'ISF shader input declarations', 'model/provider cache'],
                'control_route': 'use the adapter declared parameters; no implicit plugin/model execution or new DSP'},
        }
    counts = {}
    for key in ('renderers', 'graph', 'materials', 'full_frame'):
        if key in rows:
            counts[key + '_entries'] = len(rows[key])
            counts[key + '_parameter_entries'] = sum(len(item['parameters']) for item in rows[key].values())
    if 'visual' in rows:
        counts['visual_parameters'] = len(rows['visual']['parameters'])
    if 'temporal' in rows:
        counts['native_temporal_parameters'] = len(rows['temporal']['native_fx']['parameters'])
    # Parameter entries include fields shared by variants; they are not a claim
    # of distinct kernels or actual execution of every upstream preset.
    return {'schema': SCHEMA, 'version': __version__, 'sections': deepcopy(rows),
        'counts': counts,
        'drivers': ['StemLab FFT recordings', 'StemLab peak recordings', 'native DanceRudiments motions'],
        'driver_contract': 'same native source seconds/continuous beat, finite recordings, causal lag/FIR',
        'classification_contract': 'numeric, validated choices, structural identity, or named existing adapter',
        'execution_evidence': False}
