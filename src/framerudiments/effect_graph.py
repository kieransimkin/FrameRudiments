"""Deterministic effect DAG with CPU and OpenGL execution.

Compositor integration supplies source RGBA images and per-frame DanceRudiment
controls.
"""
from __future__ import annotations

from dataclasses import dataclass
from copy import deepcopy
from collections.abc import Mapping
from math import isfinite
from pathlib import Path
from PIL import Image, ImageColor
from .keyframes import sample_envelope, validate_envelope

from .effect_graph_parameters import GENERIC_DEFAULTS, generic_control_bounds, graph_parameter_descriptors

from .effect_graph_fields import (
    AUTOMATA, FIELD_CONTROLS, FIELD_ENUMS, FIELD_FIELDS, field_capabilities,
    field_control_apply, field_control_base, field_control_valid,
    render_procedural_field, validate_field,
)
from .field_choreography import FieldChoreography
from .bitmap_camera import BITMAP_FIELDS, DeepZoomBitmap, validate_bitmap_camera
from .raster_detail import DETAIL_KEY, RasterDetail, raster_depth_tree
from .raster_locked_zoom import exact_strategy
from .raster_pan import PAN_KEYS
from .io import integer
from .raster_lod_fade import DEFAULT_DEPTH_STEP, MAX_LOD_BLEND_FRAMES, RegionalDepthHistory, VisibleDepthHistory
from .raster_detail_controls import (
    PREFIX as DETAIL_PREFIX, RasterDetailTimeline,
    detail_apply, detail_base_value, detail_choices, detail_profile, detail_target,
)
from .space_flight import SPACE_BOUNDS, SPACE_DEFAULTS, SPACE_FIELDS, SpaceSurvey, SpaceTimeline, validate_space_flight
from .fractal_camera import CAMERA_RANGES, VIEWPORT_BORDERS, VIEWPORT_FIELDS, render_viewport_camera, validate_viewport_camera
from .effect_graph_raster import (
    RASTER_CONTROLS, RASTER_ENUMS, RASTER_FIELDS, raster_capabilities,
    raster_control_apply, raster_control_base, render_raster_with_alpha, validate_raster,
)
from .effect_graph_spatial import (
    WARP_CONTROLS, WARP_ENUMS, WARP_FIELDS, spatial_capabilities,
    spatial_control_apply, spatial_control_base, render_spatial_warp_with_alpha, spatial_is_identity, validate_spatial,
)
from .effect_graph_blend import COMPOSITE_MODES, composite_blend
from .effect_graph_style_contract import (
    completed_style_report, graph_style_manifest, style_node_report,
)
from .effect_graph_layer_styles import (
    STYLE_CONTROLS, STYLE_ENUMS, STYLE_FIELDS, render_layer_style,
    style_control_valid, validate_style_inputs,
    style_control_apply, style_control_base, validate_style,
)
from .effect_graph_filter import (
    FILTER_FIELDS, FILTER_CONTROLS, FILTER_ENUMS, filter_capabilities,
    filter_control_apply, filter_control_base, render_filter, validate_filter,
)
from . import optics
from .cube_lut import LUT_NODE_FIELDS, validate_lut_node, render_lut
from .pinned_overlay import OVERLAY_NODE_FIELDS, validate_overlay_node, render_overlay
from . import ai_redetail, ai_seeds, sam_matte
from .effect_graph_transitions import render_transition
from .layer_transitions import (
    LAYER_TRANSITION_FIELDS, SHARD_CONTROL_RANGES, TEAR_CONTROL_RANGES, FRAGMENT_RANGES,
    layer_transition_control_ranges, validate_layer_transition, render_layer_transition,
)
from .gl_transitions import GL_TRANSITION_FIELDS, validate_gl_transition
from .bundled_gl_transitions import validate_gl_transition as validate_bundled_gl_transition
from .effect_graph_transition_chains import expand_transition_chains
from .effect_graph_transition_timing import (
    TIMING_DEFAULTS, TIMING_ENUMS, TIMING_RANGES,
    transition_timing_progress, validate_transition_timing,
)
from .effect_graph_transition_geometry import (
    GEOMETRIC_STYLES, GEOMETRY_DEFAULTS, GEOMETRY_RANGES, validate_transition_geometry,
)
from .effect_graph_ripples import RIPPLE_VARIANTS
from .effect_graph_transition_meteor import METEOR_FIELDS, METEOR_RANGES, validate_meteor
from .effect_graph_transition_mattes import MATTE_TRANSITION_CHANNELS, validate_transition_matte
from .effect_graph_transition_spectral import (
    control_apply as spectral_transition_control_apply,
    control_base as spectral_transition_control_base,
    control_choices as spectral_transition_control_choices,
    control_parts as spectral_transition_control_parts, validate_transition_spectral,
)
from .effect_graph_mattes import (
    ALPHA_SOURCES, MATTE_COMBINES, KEY_SPACES, apply_matte, chroma_key, validate_key, validate_matte,
)
from .effect_graph_spectral import (
    SPECTRAL_ALPHA_MODES, SPECTRAL_MODES, SPECTRAL_SPACES,
    spectral_control_apply, spectral_control_base, spectral_control_parts,
    spectral_displacement, validate_spectral,
)

MAX_NODES = 256
MAX_INPUTS = 32
TRANSITION_KINDS = {'transition', 'gl_transition', 'layer_transition'}
KINDS = {'ai_redetail', 'sam_matte', 'pinned_lut', 'pinned_overlay', 'optical', 'source', 'copy', 'opacity', 'matte', 'chroma_key', 'chromatic_displacement',
         'spectral_displacement', 'composite', 'gl_transition', 'transition', 'layer_transition', 'layer_style', 'spatial_warp', 'raster_effect', 'procedural_field', 'filter', 'viewport_camera', 'bitmap_camera', 'space_flight'}
TRANSITION_STYLES = {'dissolve', 'wipe', 'radial', 'matte', 'spectral', 'gl_transition', 'shooting_star', 'coverage_morph', 'structure_morph', 'structure_handoff', 'scene_morph_step', 'edge_mesh_morph', 'edge_mesh_region_morph', 'edge_mesh_strong_morph', *GEOMETRIC_STYLES, *optics.JOINS}
TRANSITION_DIRECTIONS = {'right', 'left', 'down', 'up'}
CONTROL_TARGETS = {
    'sam_matte': set(),
    'ai_redetail': set(ai_redetail.BOUNDS) | ai_redetail.MASK_FIELDS,
    'optical': {'optic_' + k for k in optics.DEFAULTS},
    'layer_transition': {'progress', *SHARD_CONTROL_RANGES, *TEAR_CONTROL_RANGES, *FRAGMENT_RANGES},
    'filter': set(FILTER_CONTROLS),
    'pinned_lut': {'mix'},
    'pinned_overlay': {'mix'},
    'procedural_field': set(FIELD_CONTROLS),
    'bitmap_camera': set(CAMERA_RANGES),
    'space_flight': set(SPACE_DEFAULTS),
    'viewport_camera': {*CAMERA_RANGES, 'field_camera_border'},
    'raster_effect': set(RASTER_CONTROLS),
    'spatial_warp': set(WARP_CONTROLS),
    'layer_style': set(STYLE_CONTROLS),
    'opacity': {'opacity'},
    'matte': {'feather', 'expand', 'mask_opacity', 'mask_combine', 'matte_channel', 'invert', 'alpha_source'},
    'chroma_key': {'tolerance', 'softness', 'despill', 'matte_pedestal', 'edge_expand', 'edge_feather',
                   'edge_decontaminate', 'edge_radius', 'key_color.r', 'key_color.g', 'key_color.b',
                   'key_space', 'alpha_source'},
    'chromatic_displacement': {f'{c}_offset.{axis}' for c in ('red', 'green', 'blue') for axis in ('x', 'y')},
    'spectral_displacement': {'mix', 'spectral_mode', 'alpha_mode'},
    'gl_transition': {'progress'},
    'transition': {'progress', 'time_seconds', 'time_delta_seconds', 'feather', 'center.x', 'center.y', 'transition_style', 'direction',
                   'threshold', 'mask_gamma', 'matte_channel', 'invert', 'key_color.r',
                   'key_color.g', 'key_color.b', 'key_space', 'tolerance', 'softness',
                   'wash_variant', *GEOMETRY_RANGES, *METEOR_RANGES},
}
# Every image-processing node has an independent output-opacity control.
for _targets in CONTROL_TARGETS.values():
    _targets.add('opacity')
CONTROL_TARGETS['source'] = {'opacity'}
CONTROL_TARGETS['copy'] = {'opacity'}
CONTROL_TARGETS['composite'] = {'opacity', 'mode'}
ENUM_CONTROLS = {
    'ai_redetail': {'mask_combine': MATTE_COMBINES, 'matte_channel': frozenset({'alpha', 'luminance'}),
                    'invert': frozenset({True, False})},
    'filter': FILTER_ENUMS,
    'procedural_field': FIELD_ENUMS,
    'viewport_camera': {'field_camera_border': VIEWPORT_BORDERS},
    'raster_effect': RASTER_ENUMS,
    'spatial_warp': WARP_ENUMS,
    'layer_style': STYLE_ENUMS,
    'matte': {'mask_combine': MATTE_COMBINES, 'matte_channel': frozenset({'alpha', 'luminance'}),
              'alpha_source': ALPHA_SOURCES,
              'invert': frozenset({True, False})},
    'chroma_key': {'key_space': KEY_SPACES, 'alpha_source': ALPHA_SOURCES},
    'transition': {'transition_style': TRANSITION_STYLES, 'direction': TRANSITION_DIRECTIONS,
                   'matte_channel': MATTE_TRANSITION_CHANNELS, 'invert': frozenset({True, False}),
                   'key_space': KEY_SPACES, 'alpha_mode': SPECTRAL_ALPHA_MODES,
                   'wash_variant': RIPPLE_VARIANTS},
    'spectral_displacement': {'spectral_mode': SPECTRAL_MODES, 'alpha_mode': SPECTRAL_ALPHA_MODES},
    'composite': {'mode': COMPOSITE_MODES},
}
ENUM_DEFAULTS = {'alpha_source': 'current', 'mask_combine': 'multiply', 'matte_channel': 'alpha', 'invert': False,
                 'key_space': 'rgb', 'transition_style': 'dissolve', 'direction': 'right', 'mode': 'over',
                 'spectral_mode': 'overlay', 'alpha_mode': 'expanded'}
ENUM_DEFAULTS['wash_variant'] = 'rings'




@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    inputs: tuple[str, ...]
    config: dict


class EffectGraph:
    """Validate a bounded DAG and execute using immutable-by-contract RGBA inputs."""

    def __init__(self, spec: dict, *, asset_base=None, lod_blend_frames=0):
        self.lod_blend_frames = integer(lod_blend_frames, "RasterMoves depth blend frames",
                                        maximum=MAX_LOD_BLEND_FRAMES)
        self.asset_base = Path(asset_base).resolve() if asset_base is not None else None
        self.bitmap_assets = {}
        self.raster_detail_assets = {}
        self.redetail_assets = {}
        self.progress_ramps = {}
        self.sam_assets = {}
        self.raster_lod_lineages = {}
        self.space_assets = {}
        spec, self.chain_expansions = expand_transition_chains(spec, max_nodes=MAX_NODES)
        if not isinstance(spec, dict) or set(spec) != {'nodes', 'output'}:
            raise ValueError('graph must contain exactly nodes and output')
        entries = spec['nodes']
        if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_NODES:
            raise ValueError('graph must contain 1..256 nodes')
        self.nodes = {}
        for entry in entries:
            if not isinstance(entry, dict) or not {'id', 'type'} <= entry.keys():
                raise ValueError('invalid node')
            if set(entry) - {'id', 'type', 'inputs', 'opacity', 'mode', 'invert', 'feather', 'key_color', 'tolerance', 'softness', 'despill', 'matte_channel', 'red_offset', 'green_offset', 'blue_offset', 'transition_style', 'direction', 'progress', 'center', 'expand', 'mask_opacity', 'mask_combine', 'key_space',
                               'key_colors', 'edge_expand', 'edge_feather', 'edge_decontaminate', 'edge_radius', 'alpha_source', 'matte_pedestal',
                               'bands', 'spectral_mode', 'alpha_mode', 'mix', 'threshold', 'mask_gamma',
                               *ai_redetail.FIELDS, *sam_matte.FIELDS, 'progress_ramp',
                               'timing', 'shader', 'wash_variant', 'mesh_cells', 'mesh_landmarks', 'mesh_occlusion', 'mesh_match_mode', *LAYER_TRANSITION_FIELDS, *GEOMETRY_RANGES, *METEOR_FIELDS, *STYLE_FIELDS, *WARP_FIELDS, *RASTER_FIELDS, *FIELD_FIELDS, *VIEWPORT_FIELDS, *BITMAP_FIELDS, *SPACE_FIELDS, *optics.FIELDS, *FILTER_FIELDS, *GL_TRANSITION_FIELDS, *LUT_NODE_FIELDS, *OVERLAY_NODE_FIELDS}:
                raise ValueError('unknown node property')
            key, kind = entry['id'], entry['type']
            if {'mesh_cells','mesh_landmarks','mesh_occlusion','mesh_match_mode'}.intersection(entry):
                if kind!='transition' or entry.get('transition_style') not in {'edge_mesh_morph','edge_mesh_region_morph','edge_mesh_strong_morph'}:
                    raise ValueError('mesh controls require the edge_mesh_morph transition')
                from .edge_mesh_morph import validate_mesh_controls
                validate_mesh_controls(entry)
            if kind != 'sam_matte' and sam_matte.FIELDS.intersection(entry):
                raise ValueError('SAM properties require a sam_matte node')
            if kind != 'ai_redetail' and ai_redetail.FIELDS.intersection(entry):
                raise ValueError('AI detail properties require an ai_redetail node')
            if kind != 'transition' and METEOR_FIELDS.intersection(entry):
                raise ValueError('star parameters require a shooting_star transition')
            if not isinstance(key, str) or not key or len(key) > 128 or key in self.nodes:
                raise ValueError('duplicate or invalid node id')
            if 'progress_ramp' in entry:
                if kind != 'transition' or 'timing' in entry:
                    raise ValueError('progress_ramp requires a transition without beat timing')
                self.progress_ramps[key] = validate_envelope(entry['progress_ramp'])
            if kind not in KINDS:
                raise ValueError(f'unsupported node type: {kind}')
            if kind != 'transition' and GL_TRANSITION_FIELDS.intersection(entry):
                raise ValueError('GL transition fields require a transition node')
            if 'alpha_source' in entry and kind not in {'matte', 'chroma_key', 'layer_style'}:
                raise ValueError('alpha_source is only supported on matte, chroma_key and layer_style nodes')
            if kind != 'layer_style' and (STYLE_FIELDS - {'alpha_source'}) & entry.keys():
                raise ValueError('layer-style properties require a layer_style node')
            if kind == 'layer_style':
                validate_style(entry)
            if kind != 'spatial_warp' and WARP_FIELDS & entry.keys():
                raise ValueError('warp properties require a spatial_warp node')
            if kind not in {'procedural_field', 'viewport_camera', 'bitmap_camera'} and FIELD_FIELDS & entry.keys():
                raise ValueError('field properties require a procedural_field or viewport_camera node')
            if SPACE_FIELDS & entry.keys() and kind != 'space_flight':
                raise ValueError('space properties require a space_flight node')
            if DETAIL_KEY in entry and kind not in {'viewport_camera', 'bitmap_camera'}:
                raise ValueError('RasterMoves detail requires a bitmap or viewport camera')
            if BITMAP_FIELDS & entry.keys() and kind != 'bitmap_camera':
                raise ValueError('bitmap properties require a bitmap_camera node')
            if 'field_camera_border' in entry and kind != 'viewport_camera':
                raise ValueError('camera border requires a viewport_camera node')
            if kind != 'raster_effect' and RASTER_FIELDS & entry.keys():
                raise ValueError('raster properties require a raster_effect node')
            if kind != 'optical' and optics.FIELDS.intersection(entry):
                raise ValueError('optic properties require optical node')
            if kind != 'pinned_overlay' and OVERLAY_NODE_FIELDS & entry.keys():
                raise ValueError('Overlay properties require a pinned_overlay node')
            if kind != 'pinned_lut' and LUT_NODE_FIELDS & entry.keys():
                raise ValueError('LUT properties require a pinned_lut node')
            if kind != 'filter' and FILTER_FIELDS & entry.keys():
                raise ValueError('filter properties require a filter node')
            if 'shader' in entry and kind != 'gl_transition':
                raise ValueError('shader is only supported on gl_transition nodes')
            if kind != 'layer_transition' and LAYER_TRANSITION_FIELDS & entry.keys():
                raise ValueError('layer-transition properties require a layer_transition node')
            if kind == 'layer_transition':
                validate_layer_transition(entry)
            if 'timing' in entry and kind not in TRANSITION_KINDS:
                raise ValueError('timing is only supported on transition or layer_transition nodes')
            if 'timing' in entry and kind == 'layer_transition':
                validate_transition_timing(entry['timing'])
            inputs = entry.get('inputs', [])
            if not isinstance(inputs, list) or len(inputs) > MAX_INPUTS or not all(isinstance(i, str) for i in inputs):
                raise ValueError('invalid inputs')
            if (kind == 'source' and inputs) or (kind in {'copy', 'opacity', 'chroma_key', 'chromatic_displacement', 'spectral_displacement', 'filter', 'pinned_lut', 'pinned_overlay', 'layer_transition'} and len(inputs) != 1) or (kind == 'matte' and not 2 <= len(inputs) <= 9) or (kind == 'composite' and len(inputs) < 2) or (kind == 'transition' and len(inputs) != (3 if entry.get('transition_style') == 'matte' else 4 if entry.get('transition_style') == 'edge_mesh_region_morph' else 2)):
                raise ValueError(f'wrong input count for {kind}')
            if kind == 'optical':
                entry = {'optic': 'transform', **entry}
                optics.validate(entry, len(inputs))
            if kind == 'layer_style':
                validate_style_inputs(entry, len(inputs))
            if kind == 'gl_transition':
                validate_bundled_gl_transition(entry, len(inputs))
            if kind == 'filter':
                validate_filter(entry, len(inputs))
            if kind == 'pinned_lut':
                entry = validate_lut_node(entry, asset_base=self.asset_base)
            if kind == 'pinned_overlay':
                entry=validate_overlay_node(entry,asset_base=self.asset_base)
            if kind == 'procedural_field':
                validate_field(entry, len(inputs))
            if kind == 'viewport_camera':
                validate_viewport_camera(entry, len(inputs))
            if kind == 'bitmap_camera':
                validate_bitmap_camera(entry, len(inputs))
            if kind == 'space_flight':
                validate_space_flight(entry, len(inputs))
            if kind == 'raster_effect':
                validate_raster(entry, len(inputs))
            if kind == 'ai_redetail':
                ai_redetail.validate(entry, len(inputs))
            if kind == 'sam_matte':
                sam_matte.validate(entry, len(inputs))
            if kind == 'spatial_warp':
                validate_spatial(entry, len(inputs))
            opacity = entry.get('opacity', 1.0)
            if type(opacity) not in (int, float) or not isfinite(opacity) or not 0 <= opacity <= 1:
                raise ValueError('opacity must be finite and between 0 and 1')
            if kind == 'matte':
                validate_matte(entry, len(inputs))
            if kind == 'chromatic_displacement':
                for channel in ('red_offset', 'green_offset', 'blue_offset'):
                    vector = entry.get(channel, [0, 0])
                    if (not isinstance(vector, (tuple, list)) or len(vector) != 2
                            or any(type(v) not in (int, float) or not isfinite(v)
                                   or abs(v) > 4096 for v in vector)):
                        raise ValueError(f'invalid {channel} displacement vector')
            if kind == 'chroma_key':
                validate_key(entry)
            if kind == 'spectral_displacement':
                validate_spectral(entry)
            if kind == 'transition':
                if entry.get('transition_style', 'dissolve') not in TRANSITION_STYLES:
                    raise ValueError('unsupported transition style')
                if entry.get('transition_style') in {'edge_mesh_morph','edge_mesh_strong_morph'} and entry.get('mesh_occlusion',False):
                    raise ValueError("Mesh occlusion requires edge_mesh_region_morph and two region mask inputs")
                if entry.get('transition_style')=='edge_mesh_region_morph' and entry.get('mesh_occlusion',True) is False:
                    raise ValueError("Use edge_mesh_morph for a pure warp without region occlusion")
                validate_gl_transition(entry)
                validate_transition_matte(entry)
                validate_transition_spectral(entry)
                validate_transition_geometry(entry)
                validate_meteor(entry)
                if 'timing' in entry:
                    validate_transition_timing(entry['timing'])
                if entry.get('direction', 'right') not in TRANSITION_DIRECTIONS:
                    raise ValueError('unsupported transition direction')
                for name, default, maximum in [('progress', 0.0, 1.0), ('feather', 0.0, 1.0)]:
                    value = entry.get(name, default)
                    if type(value) not in (float, int) or not isfinite(value) or not 0 <= value <= maximum:
                        raise ValueError(f'invalid transition {name}')
                center = entry.get('center', [0.5, 0.5])
                if (not isinstance(center, (tuple, list)) or len(center) != 2
                        or any(type(v) not in (float, int) or not isfinite(v) or not 0 <= v <= 1
                               for v in center)):
                    raise ValueError('invalid transition center')
            accepted_modes = COMPOSITE_MODES if kind == 'composite' else {'over', 'add'}
            if not isinstance(entry.get('mode', 'over'), str) or entry.get('mode', 'over') not in accepted_modes:
                raise ValueError('unsupported blend mode')
            self.nodes[key] = Node(key, kind, tuple(inputs), entry)
        self.output = spec['output']
        if self.output not in self.nodes:
            raise ValueError('unknown output')
        self.order = []
        states = {}

        def visit(key):
            if key not in self.nodes:
                raise ValueError(f'unknown input: {key}')
            if states.get(key) == 1:
                raise ValueError('effect graph cycle')
            if states.get(key) == 2:
                return
            states[key] = 1
            for upstream in self.nodes[key].inputs:
                visit(upstream)
            states[key] = 2
            self.order.append(key)

        visit(self.output)
        self.detail_timelines = {
            key: RasterDetailTimeline(self.nodes[key].config[DETAIL_KEY])
            for key in self.order if 'timeline' in self.nodes[key].config.get(DETAIL_KEY, {})
        }
        self.field_choreography = {}
        self.space_timelines = {key: SpaceTimeline(self.nodes[key].config) for key in self.order
                                if self.nodes[key].kind == 'space_flight' and
                                'space_timeline' in self.nodes[key].config}
        budget = {'samples': 0, 'cells': 0}
        for key in self.order:
            cfg = self.nodes[key].config
            if {'field_choreography', 'field_camera_timeline'} & cfg.keys():
                program = FieldChoreography(cfg)
                program.bind(budget=budget)
                self.field_choreography[key] = program
        self.smooth_camera_beat = any(program.camera is not None and program.camera.smooth_beat
                                      for program in self.field_choreography.values())
        self.raster_camera_timelines = {}
        self.raster_depth_trees = {}
        for key in self.order:
            node = self.nodes[key]
            detail = node.config.get(DETAIL_KEY)
            if detail is None or node.kind not in {'viewport_camera', 'bitmap_camera'}:
                continue
            program = self.field_choreography.get(key)
            camera = None if program is None else program.camera
            if 'depth_tree' in detail:
                if camera is None:
                    raise ValueError('RasterMoves depth_tree needs field_camera_timeline')
                self.raster_depth_trees[key] = raster_depth_tree(detail, camera)
            strategy = detail.get('strategy', 'auto')
            planned = strategy == 'timeline' or (strategy == 'auto' and camera is not None and camera.centered)
            if not planned:
                if detail_profile(detail).get('lod_blend_mode') == 'hybrid':
                    raise ValueError('RasterMoves hybrid depth blending requires a planned camera timeline')
                if detail.get('lod_prebuild'):
                    raise ValueError('RasterMoves lod_prebuild needs a planned camera timeline')
                continue
            if camera is None:
                raise ValueError('RasterMoves timeline strategy needs field_camera_timeline')
            if detail.keys() & (PAN_KEYS | {
                    'lod_region_pixels', 'lod_reveal', 'lod_first_zoom',
                    'lod_depth_count', 'lod_generated_size'}):
                raise ValueError('RasterMoves planned timeline uses tiled generation; remove fixed-depth stack options')
            self.raster_camera_timelines[key] = camera
        # Only nodes reachable from the selected output participate in execution.
        # The compositor uses this set to validate provider names at preparation
        # and to supply transparent images for valid but inactive layers.
        self.source_ids = frozenset(
            key for key in self.order if self.nodes[key].kind == 'source'
        )
        self.layer_style_ids = frozenset(
            key for key in self.order if self.nodes[key].kind == 'layer_style'
        )
        self.gl_transition_ids = frozenset(
            key for key in self.order if self.nodes[key].kind == 'gl_transition'
        )
        # Diagnostics only: never read by rendering or native motion evaluation.
        self._style_render_report = {}


    def validate_control_target(self, node_id, property_name):
        node = self.nodes.get(node_id)
        if (node is not None and node.kind == 'ai_redetail' and isinstance(property_name, str)
                and property_name in ai_seeds.CONTROLS):
            ai_seeds.validate_target(node.config, property_name)
        if node is not None and node.kind == 'ai_redetail' and property_name == 'ai_prompt_mix':
            ai_redetail.prompt_base(node.config)
        if (node is not None and node.kind == 'ai_redetail' and len(node.inputs) == 1
                and isinstance(property_name, str) and property_name in ai_redetail.MASK_FIELDS):
            raise ValueError('AI detail mask controls require a mask input')
        if node is not None and node.kind == 'optical' and property_name not in optics.targets(node.config['optic']):
            raise ValueError('inactive optical control')
        if node_id in self.raster_depth_trees and isinstance(property_name, str) and (
                property_name in CAMERA_RANGES or property_name.startswith(DETAIL_PREFIX)):
            raise ValueError('RasterMoves depth_tree requires authored camera and model settings')
        if node_id in self.raster_camera_timelines and isinstance(property_name, str) and property_name in CAMERA_RANGES:
            raise ValueError('RasterMoves planned camera geometry must come from its authored keyframes')
        if node is not None and detail_target(node.config.get(DETAIL_KEY), property_name):
            return
        if (node is not None and node.kind == 'transition' and property_name in METEOR_RANGES
                and node.config.get('transition_style') != 'shooting_star'):
            raise ValueError('star controls require shooting_star transition')
        if (node is not None and node.kind == 'layer_transition'
                and property_name in SHARD_CONTROL_RANGES.keys() | TEAR_CONTROL_RANGES.keys() | FRAGMENT_RANGES.keys()
                and property_name not in layer_transition_control_ranges(node.config)):
            raise ValueError('unknown or inapplicable layer transition control target')
        if (node is not None and node.kind == 'transition'
                and property_name in {'time_seconds', 'time_delta_seconds'}
                and node.config.get('transition_style') != 'gl_transition'):
            raise ValueError('GL time controls require gl_transition style')
        if node is not None and node.kind == 'procedural_field':
            if (property_name == 'field_ca_generation'
                    and 'automaton' in node.config.get('field_choreography', {})):
                raise ValueError('the field automaton clock owns field_ca_generation')
            if property_name == 'opacity' or field_control_valid(node.config, property_name):
                return
            raise ValueError('unknown procedural_field control target')
        if node is not None and node.kind == 'layer_style':
            if property_name == 'opacity' or style_control_valid(node.config, property_name):
                return
            raise ValueError('unknown or inapplicable layer_style control target')
        if (node is not None and node.kind in TRANSITION_KINDS
                and isinstance(property_name, str) and property_name.startswith('timing.')
                and isinstance(node.config.get('timing'), dict)
                and property_name.removeprefix('timing.') in (TIMING_ENUMS.keys() | TIMING_RANGES.keys())):
            if property_name == 'timing.preset' and 'keys' in node.config['timing']:
                raise ValueError('timing preset cannot override keyframes')
            return
        if (node is not None and node.kind == 'transition'
                and property_name in GEOMETRY_RANGES
                and node.config.get('transition_style', 'dissolve') not in GEOMETRIC_STYLES):
            raise ValueError('geometric control target requires geometric transition style')
        if (node is not None and node.kind == 'transition' and property_name == 'wash_variant'
                and node.config.get('transition_style') != 'wash'):
            raise ValueError('wash variant control requires wash transition style')
        if node is None or not isinstance(property_name, str) or (
                property_name not in CONTROL_TARGETS.get(node.kind, set())
                and not self._is_extra_key_colour_target(node, property_name)
                and not (node.kind == 'spectral_displacement'
                         and spectral_control_parts(node.config, property_name) is not None)
                and not (node.kind == 'transition' and node.config.get('transition_style') == 'spectral'
                         and (property_name in {'mix', 'alpha_mode'} or
                              spectral_transition_control_parts(node.config, property_name) is not None))):
            raise ValueError('unknown or inapplicable graph control target')

    @staticmethod
    def _is_extra_key_colour_target(node, property_name):
        if node.kind != 'chroma_key' or not isinstance(property_name, str):
            return False
        parts = property_name.split('.')
        return (len(parts) == 3 and parts[0] == 'key_colors' and parts[1].isdigit()
                and parts[2] in {'r', 'g', 'b'} and
                int(parts[1]) < len(node.config.get('key_colors', [])))

    def is_categorical_control(self, node_id, property_name):
        self.validate_control_target(node_id, property_name)
        node = self.nodes[node_id]
        if property_name.startswith(DETAIL_PREFIX):
            return detail_choices(node.config[DETAIL_KEY], property_name) is not None
        return (node.kind in TRANSITION_KINDS and property_name.startswith('timing.')
                and property_name.removeprefix('timing.') in TIMING_ENUMS
                or property_name in ENUM_CONTROLS.get(node.kind, {})
                or (node.kind == 'spectral_displacement'
                    and spectral_control_parts(node.config, property_name) is not None
                    and property_name.endswith('.space'))
                or (node.kind == 'transition' and node.config.get('transition_style') == 'spectral'
                    and spectral_transition_control_choices(node.config, property_name) is not None))

    def validate_control_choices(self, node_id, property_name, choices):
        self.validate_control_target(node_id, property_name)
        node = self.nodes[node_id]
        if (node.kind == 'transition' and node.config.get('transition_style') == 'shooting_star'
                and property_name == 'direction' and any(value not in {'left', 'right'} for value in choices)):
            raise ValueError('shooting_star direction choices must be left or right')
        accepted = (detail_choices(node.config[DETAIL_KEY], property_name) if property_name.startswith(DETAIL_PREFIX)
                    else ENUM_CONTROLS.get(node.kind, {}).get(property_name))
        if node.kind in TRANSITION_KINDS and property_name.startswith('timing.'):
            accepted = TIMING_ENUMS.get(property_name.removeprefix('timing.'))
        if (accepted is None and node.kind == 'spectral_displacement'
                and spectral_control_parts(node.config, property_name) is not None
                and property_name.endswith('.space')):
            accepted = SPECTRAL_SPACES
        if (accepted is None and node.kind == 'transition'
                and node.config.get('transition_style') == 'spectral'):
            accepted = spectral_transition_control_choices(node.config, property_name)
        if accepted is None:
            raise ValueError('categorical choices require an enum graph control')
        if (not isinstance(choices, list) or not 2 <= len(choices) <= 32
                or any(type(v) is not bool and not isinstance(v, str) for v in choices)
                or any(v not in accepted for v in choices)
                or len({(type(v), v) for v in choices}) != len(choices)):
            raise ValueError('invalid categorical graph control choices')
        if node.kind == 'spatial_warp' and property_name == 'warp_type':
            for value in choices:
                validate_spatial({**node.config, 'warp_type': value}, len(node.inputs))
        if node.kind == 'layer_style' and property_name in {'style_type', 'pattern_kind'}:
            for value in choices:
                validate_style_inputs(style_control_apply(node.config, property_name, value), len(node.inputs))
        # A transition's input arity is immutable; categorical style changes
        # cannot swap a two-input effect into a three-input matte node.
        if node.kind == 'transition' and property_name == 'transition_style':
            for style in choices:
                validate_meteor({**node.config, 'transition_style': style})
            if METEOR_FIELDS.intersection(node.config) and any(style != 'shooting_star' for style in choices):
                raise ValueError('star settings require shooting_star transition')
            if any((style == 'gl_transition') !=
                   (node.config.get('transition_style') == 'gl_transition') for style in choices):
                raise ValueError('GL shader transition cannot switch to or from native styles')
            if any((style == 'matte') != (len(node.inputs) == 3) for style in choices):
                raise ValueError('transition style choice changes input count')
            if any((style == 'spectral') != ('bands' in node.config) for style in choices):
                raise ValueError('transition style choice changes spectral bands')
            if GEOMETRY_RANGES.keys() & node.config.keys():
                if any(style not in GEOMETRIC_STYLES for style in choices):
                    raise ValueError('geometric transition settings require geometric style')
            if 'wash_variant' in node.config and any(style != 'wash' for style in choices):
                raise ValueError('wash transition settings require wash style')

    def _raster_detail(self, key, config):
        if key not in self.raster_detail_assets:
            self.raster_detail_assets[key] = RasterDetail(config[DETAIL_KEY], base=self.asset_base)
        return self.raster_detail_assets[key]

    def _render_raster_detail(self, key, source, size, config, original, context, lod_history, lod_feedback,
                              lod_exact=None):
        timeline = self.raster_camera_timelines.get(key)
        tree = self.raster_depth_trees.get(key)
        branches = None if tree is None else tree.at(context)
        if timeline is None and exact_strategy(source, size, config, self.nodes[key].config,
                                               project_blend_frames=self.lod_blend_frames):
            schedule = None if lod_exact is None else lambda first, step, zoom: lod_exact(key, first, step, zoom)
            authored = self.nodes[key].config
            keys = authored.get("field_camera_timeline", {}).get("keyframes", ())
            max_zoom = max((k.get("zoom", authored.get("field_camera_zoom", 1)) for k in keys), default=None)
            return self._raster_detail(key, config).render_exact(
                source, size, config, original, schedule=schedule, max_zoom=max_zoom, branches=branches,
                branch_zooms=tree.branch_zooms if tree is not None else ())
        if config[DETAIL_KEY].get("lod_reveal") == "integrated":
            raise ValueError("RasterMoves integrated reveal requires a locked viewport camera")
        frames = config[DETAIL_KEY].get("lod_blend_frames", self.lod_blend_frames)
        previous, feedback, regional_opacity = (), None, None
        region = config[DETAIL_KEY].get("lod_region_pixels")
        if region:
            if frames < 2:
                raise ValueError("RasterMoves lod_region_pixels requires a multi-frame fade")
            if (any(config.get("field_camera_pan", (0, 0))) or any(config.get("field_camera_drift", (0, 0)))
                    or any(abs(n) > .5 for n in config.get("field_camera_anchor", (0, 0)))
                    or tuple(config.get("field_camera_anchor", (0, 0))) !=
                    tuple(self.nodes[key].config.get("field_camera_anchor", (0, 0)))):
                raise ValueError("RasterMoves regional reveal requires a locked, in-image anchor")
        step = config[DETAIL_KEY].get("depth_step", DEFAULT_DEPTH_STEP)
        full = (timeline is not None or branches is not None
                or config[DETAIL_KEY].get("lod_feedback_mode", "visible") == "full")
        if frames > 1:
            if lod_history is None:
                raise ValueError("RasterMoves lod_blend_frames requires a frame history provider")
            previous = tuple(lod_history(key, frames - 1))
            native = source.native_zoom(size) if isinstance(source, DeepZoomBitmap) else 1.0
            zoom = config.get("field_camera_zoom", 1)
            if lod_feedback is not None and (region or not full):
                kwargs = {"depth_step": step} if step != DEFAULT_DEPTH_STEP else {}
                if region:
                    feedback, regional_opacity = lod_feedback(key, native, frames, zoom, max(size), region, **kwargs)
                else:
                    feedback = lod_feedback(key, native, frames, zoom, **kwargs)
            elif region or not full:
                index = getattr(context, "frame", None)
                if type(index) is not int or index < 0:
                    raise ValueError("RasterMoves visible feedback requires a nonnegative frame index")
                prior = tuple(lod_history(key, index))
                if len(prior) != index:
                    raise ValueError("RasterMoves visible feedback requires history back to the first frame")
                def zoom_at(n):
                    return zoom if n == index else prior[index - n - 1]
                if region:
                    trace = RegionalDepthHistory(native, frames, max(size), region, depth_step=step)
                    feedback, regional_opacity = trace.advance(index, zoom_at, zoom)
                else:
                    trace = VisibleDepthHistory(native, frames, depth_step=step)
                    feedback = trace.advance(index, zoom_at)
        return self._raster_detail(key, config).render(
            source, size, config, original, blend_frames=frames, past_zooms=previous,
            feedback=feedback, regional_opacity=regional_opacity, timeline=timeline, branches=branches)

    def rastermoves_reports(self):
        """Inspect native provenance and tile counts from opted-in render nodes."""
        return {key: entry.report() for assets in (self.raster_detail_assets, self.redetail_assets)
                for key, entry in assets.items()}

    def close(self):
        for entry in self.sam_assets.values():
            entry.close()
        self.sam_assets.clear()
        for entry in self.redetail_assets.values():
            entry.close()
        self.redetail_assets.clear()
        for entry in self.raster_detail_assets.values():
            entry.close()
        self.raster_detail_assets.clear()
        self.raster_lod_lineages.clear()

    def control_descriptors(self, node_id, *, active_only=False):
        """Detached native parameter metadata for every supported node kind."""
        return graph_parameter_descriptors(self, node_id, active_only=active_only)

    def apply_control_values(self, parameter_values):
        """Apply native parameter paths to a new, fully validated static graph.

        This uses the rendering resolver without a frame context, preserving
        authored timing. Input configurations and nested fields remain untouched.
        Transition chains retain their expanded addresses and discovery mapping;
        authoring adapters own projection back to the original shorthand.
        """
        if not isinstance(parameter_values, Mapping):
            raise ValueError('parameter_values must be a mapping')
        configs = self._resolved_configs(parameter_values, preserve_detail=True)
        result = EffectGraph({'nodes': [deepcopy(configs.get(key, node.config))
                                       for key, node in self.nodes.items()],
                              'output': self.output}, asset_base=self.asset_base,
                             lod_blend_frames=self.lod_blend_frames)
        result.chain_expansions = deepcopy(self.chain_expansions)
        return result

    def field_manifest(self):
        """Detached M7.5 capabilities and controls for reachable generated fields."""
        return {
            key: {'inputs': list(self.nodes[key].inputs),
                  **field_capabilities(self.nodes[key].config, input_count=len(self.nodes[key].inputs))}
            for key in self.order if self.nodes[key].kind == 'procedural_field'
        }

    def raster_manifest(self):
        """Detached M7.4 capability/control report for reachable raster nodes."""
        return {
            key: {'inputs': list(self.nodes[key].inputs),
                  **raster_capabilities(self.nodes[key].config, input_count=len(self.nodes[key].inputs))}
            for key in self.order if self.nodes[key].kind == 'raster_effect'
        }

    def filter_manifest(self):
        """Detached capability/control inventory for GPU-eligible effect filters."""
        return {key: filter_capabilities(self.nodes[key].config)
                for key in self.order if self.nodes[key].kind == 'filter'}

    def spatial_manifest(self, *, gpu_backend=None):
        """Detached capability/control report for reachable spatial-warp nodes."""
        return {
            key: {'inputs': list(self.nodes[key].inputs),
                  **spatial_capabilities(
                      self.nodes[key].config, input_count=len(self.nodes[key].inputs),
                      precise_gpu=getattr(gpu_backend, 'supports_precise_spatial_warps', False),
                  )}
            for key in self.order if self.nodes[key].kind == 'spatial_warp'
        }

    def style_manifest(self, *, include_unreachable=False, active_only=False):
        """Detached M6 capability/control inventory, including expanded chain IDs."""
        return graph_style_manifest(self, include_unreachable=include_unreachable, active_only=active_only)

    def style_render_report(self):
        """Last successful adapter-mediated graph sample (not project success).

        The adapter clears this before attempting a new graph evaluation. A
        failure elsewhere in the compositor may leave the previous sample here;
        inspect its sample_context. Direct render() callers use their own report.
        Capture is sample-local, not a temporal-shutter bounds union. Use
        separate compositor instances when rendering in concurrent workers.
        """
        return deepcopy(self._style_render_report)

    def base_control_value(self, node_id, property_name, *, detail_profile=None, detail_prompt_mix=None):
        self.validate_control_target(node_id, property_name)
        config = self.nodes[node_id].config
        if property_name in ai_seeds.CONTROLS:
            return ai_seeds.base(config, property_name)
        if property_name == 'ai_prompt_mix':
            return ai_redetail.prompt_base(config)
        if property_name.startswith(DETAIL_PREFIX):
            return detail_base_value(config[DETAIL_KEY], property_name, detail_profile, prompt_mix=detail_prompt_mix)
        if self.nodes[node_id].kind == 'space_flight' and property_name in SPACE_DEFAULTS:
            return config.get(property_name, SPACE_DEFAULTS[property_name])
        if self.nodes[node_id].kind in {'viewport_camera', 'bitmap_camera'}:
            if property_name in CAMERA_RANGES:
                return field_control_base(config, property_name)
            if property_name == 'field_camera_border':
                return config.get(property_name, 'transparent')
        if self.nodes[node_id].kind == 'procedural_field' and property_name != 'opacity':
            return field_control_base(config, property_name)
        if self.nodes[node_id].kind == 'raster_effect' and property_name != 'opacity':
            return raster_control_base(config, property_name)
        if self.nodes[node_id].kind == 'spatial_warp' and property_name != 'opacity':
            return spatial_control_base(config, property_name)
        if self.nodes[node_id].kind == 'optical':
            return optics.base(config, property_name)
        if self.nodes[node_id].kind == 'filter' and property_name != 'opacity':
            return filter_control_base(config, property_name)
        if self.nodes[node_id].kind == 'layer_style' and property_name != 'opacity':
            return style_control_base(config, property_name)
        if self.nodes[node_id].kind in TRANSITION_KINDS and property_name.startswith('timing.'):
            name = property_name.removeprefix('timing.')
            return config['timing'].get(name, TIMING_DEFAULTS.get(name, config['timing'].get('duration_beats', 4)))
        if self.nodes[node_id].kind == 'spectral_displacement' and property_name.startswith('bands.'):
            return spectral_control_base(config, property_name)
        if self.nodes[node_id].kind == 'transition' and property_name.startswith('bands.'):
            return spectral_transition_control_base(config, property_name)
        if property_name in ENUM_CONTROLS.get(self.nodes[node_id].kind, {}):
            return config.get(property_name, ENUM_DEFAULTS[property_name])
        if property_name.startswith('key_colors.'):
            _, index, component = property_name.split('.')
            return ImageColor.getrgb(config['key_colors'][int(index)])[{'r': 0, 'g': 1, 'b': 2}[component]]
        if property_name.endswith(('.x', '.y')):
            key, axis = property_name.rsplit('.', 1)
            return config.get(key, [0.5, 0.5] if key == 'center' else [0, 0])[0 if axis == 'x' else 1]
        if property_name.startswith('key_color.'):
            primary = config.get('key_color', (config.get('key_colors') or ['#00ff00'])[0])
            return ImageColor.getrgb(primary)[{'r': 0, 'g': 1, 'b': 2}[property_name[-1]]]
        if self.nodes[node_id].kind == 'transition' and property_name in GEOMETRY_RANGES:
            return config.get(property_name, 0 if property_name == 'wash_seed' else GEOMETRY_DEFAULTS[property_name])
        return config.get(property_name, GENERIC_DEFAULTS.get(property_name, 0))

    def backend_plan(self, source_surfaces, **kwargs):
        """Allocation-free, sample-specific backend/resource preflight (M8.1).

        No context is created and no render is performed. Supply native-resolved
        parameter_values/context to inspect the same controls used by render().
        """
        from .effect_graph_backend_contract import plan_effect_graph
        return plan_effect_graph(self, source_surfaces, **kwargs)

    def detail_timeline_values(self, context):
        return {(key, prop): value for key, timeline in self.detail_timelines.items()
                for prop, value in timeline.values(context).items()}

    def _resolved_configs(self, parameter_values=None, context=None, *, preserve_detail=False):
        """One shared resolver for rendering and preflight; authored data stays immutable."""
        parameter_values = parameter_values or {}
        if not isinstance(parameter_values, Mapping):
            raise ValueError('parameter_values must be a mapping')
        configs = {}
        if context is not None:
            for key, node in self.nodes.items():
                if node.kind == 'optical' and 'optic_keys' in node.config:
                    configs[key] = {**node.config, **optics.sample(node.config, context.output_seconds)}
            for key, program in self.field_choreography.items():
                config = dict(self.nodes[key].config)
                config.pop('field_choreography', None)
                config.pop('field_camera_timeline', None)
                values, inputs, edits = program.values(context)
                for prop, value in values.items():
                    if prop == 'opacity':
                        config[prop] = value
                    else:
                        config = field_control_apply(config, prop, value)
                if inputs:
                    config['_field_ca_injections'] = inputs
                if edits:
                    config['_field_ca_rule_changes'] = edits
                configs[key] = config
            for key, timeline in self.space_timelines.items():
                config = dict(self.nodes[key].config)
                config.pop('space_timeline', None)
                config.update(timeline.values(context))
                configs[key] = config
        else:
            # Standalone renders of new authored centre tracks use the
            # declared opening pose when no frame context was supplied.
            for key, program in self.field_choreography.items():
                if program.camera is None or not (program.camera.centered or key in self.raster_camera_timelines
                                                  or key in self.raster_depth_trees):
                    continue
                cfg = dict(self.nodes[key].config)
                cfg.pop('field_camera_timeline', None)
                for prop,value in program.camera.values(None).items():
                    cfg = field_control_apply(cfg,prop,value)
                configs[key] = cfg
        detail_updates = {}
        if context is not None:
            for (key, prop), value in self.detail_timeline_values(context).items():
                detail_updates.setdefault(key, {})[prop] = value
        for target, value in parameter_values.items():
            if not isinstance(target, tuple) or len(target) != 2:
                raise ValueError('graph control target must be (node_id, property)')
            node_id, property_name = target
            node = self.nodes.get(node_id)
            self.validate_control_target(node_id, property_name)
            if property_name.startswith(DETAIL_PREFIX):
                detail_updates.setdefault(node_id, {})[property_name] = value
                continue
            if node.kind == 'space_flight' and property_name in SPACE_BOUNDS:
                from .io import number
                lo, hi = SPACE_BOUNDS[property_name]
                configs.setdefault(node_id, dict(node.config))[property_name] = number(
                    value, property_name, minimum=lo, maximum=hi)
                continue
            if node.kind in {'viewport_camera', 'bitmap_camera'} and property_name in CAMERA_RANGES:
                configs[node_id] = field_control_apply(configs.get(node_id, node.config), property_name, value)
                continue
            if node.kind == 'procedural_field' and property_name != 'opacity':
                configs[node_id] = field_control_apply(configs.get(node_id, node.config), property_name, value)
                continue
            if node.kind == 'raster_effect' and property_name != 'opacity':
                configs[node_id] = raster_control_apply(configs.get(node_id, node.config), property_name, value)
                continue
            if node.kind == 'spatial_warp' and property_name != 'opacity':
                configs[node_id] = spatial_control_apply(configs.get(node_id, node.config), property_name, value)
                continue
            if node.kind == 'optical':
                configs[node_id] = {**configs.get(node_id, node.config), property_name: optics.checked(property_name, value)}
                continue
            if node.kind == 'filter' and property_name != 'opacity':
                configs[node_id] = filter_control_apply(configs.get(node_id, node.config), property_name, value)
                continue
            if node.kind == 'layer_style' and property_name != 'opacity':
                configs[node_id] = style_control_apply(
                    configs.get(node_id, node.config), property_name, value
                )
                continue
            if node.kind in TRANSITION_KINDS and property_name.startswith('timing.'):
                part = property_name.removeprefix('timing.')
                if part in TIMING_ENUMS:
                    if (type(value) is not bool and not isinstance(value, str)) or value not in TIMING_ENUMS[part]:
                        raise ValueError('invalid categorical timing control')
                elif (type(value) not in (int, float) or not isfinite(value)
                      or not TIMING_RANGES[part][0] <= value <= TIMING_RANGES[part][1]):
                    raise ValueError('transition timing control out of range')
                if part == 'steps':
                    if not float(value).is_integer() or value == 1:
                        raise ValueError('timing steps must be 0 or 2..64')
                    value = int(value)
                cfg = configs.setdefault(node_id, dict(node.config))
                cfg['timing'] = {**cfg.get('timing', {}), part: value}
                continue
            if node.kind == 'spectral_displacement' and property_name.startswith('bands.'):
                configs[node_id] = spectral_control_apply(
                    configs.get(node_id, node.config), property_name, value
                )
                continue
            if node.kind == 'transition' and property_name.startswith('bands.'):
                configs[node_id] = spectral_transition_control_apply(
                    configs.get(node_id, node.config), property_name, value
                )
                continue
            enum_values = ENUM_CONTROLS.get(node.kind, {}).get(property_name)
            if enum_values is not None:
                if (type(value) is not bool and not isinstance(value, str)) or value not in enum_values:
                    raise ValueError('invalid categorical graph control value')
                configs.setdefault(node_id, dict(node.config))[property_name] = value
                continue
            if type(value) not in (float, int) or not isfinite(value):
                raise ValueError('graph control must be finite numeric')
            bounds = generic_control_bounds(node.kind, property_name)
            if not bounds[0] <= value <= bounds[1]:
                raise ValueError('graph control out of range')
            config = configs.setdefault(node_id, dict(node.config))
            if property_name.endswith(('.x', '.y')):
                vector_name, axis = property_name.rsplit('.', 1)
                vector = list(config.get(vector_name, [0.5, 0.5] if vector_name == 'center' else [0, 0]))
                vector[0 if axis == 'x' else 1] = value
                config[vector_name] = vector
            elif property_name.startswith('key_colors.'):
                _, ordinal, component = property_name.split('.')
                index = int(ordinal)
                colours = list(config.get('key_colors', []))
                rgb = list(ImageColor.getrgb(colours[index]))
                rgb[{'r': 0, 'g': 1, 'b': 2}[component]] = round(value)
                colours[index] = '#%02x%02x%02x' % tuple(rgb)
                config['key_colors'] = colours
            elif property_name.startswith('key_color.'):
                channel = {'r': 0, 'g': 1, 'b': 2}[property_name.rsplit('.', 1)[1]]
                # For key_colors-only configs, key_color.* aliases the first
                # colour rather than silently injecting an extra key.
                if 'key_color' not in config and config.get('key_colors'):
                    colours = list(config['key_colors'])
                    rgb = list(ImageColor.getrgb(colours[0]))
                    rgb[channel] = round(value)
                    colours[0] = '#%02x%02x%02x' % tuple(rgb)
                    config['key_colors'] = colours
                else:
                    rgb = list(ImageColor.getrgb(config.get('key_color', '#00ff00')))
                    rgb[channel] = round(value)
                    config['key_color'] = '#%02x%02x%02x' % tuple(rgb)
            else:
                config[property_name] = (round(value) if property_name in {'segments', 'wash_seed'}
                                         and node.kind == 'transition' else value)
        for key, updates in detail_updates.items():
            cfg = configs.setdefault(key, dict(self.nodes[key].config))
            cfg[DETAIL_KEY] = detail_apply(cfg[DETAIL_KEY], updates, preserve=preserve_detail)
        # The host clock drives timing without accumulating mutable state.
        # An explicit native progress binding takes priority over the timer.
        for key in self.order:
            node = self.nodes[key]
            if node.kind == 'ai_redetail' and context is not None:
                for name in ai_seeds.CONTROLS:
                    if name + '_sequence' in node.config and (key, name) not in parameter_values:
                        configs.setdefault(key, dict(node.config))[name] = ai_seeds.resolve(node.config, context, name)
            if key in self.progress_ramps and (key, 'progress') not in parameter_values:
                progress = sample_envelope(self.progress_ramps[key], getattr(context, 'output_seconds', 0.))
                configs.setdefault(key, dict(node.config))['progress'] = progress
            if node.kind not in TRANSITION_KINDS or 'timing' not in node.config:
                continue
            effective = configs.get(key, node.config)
            validate_transition_timing(effective['timing'])
            if context is not None and (key, 'progress') not in parameter_values:
                progress = transition_timing_progress(
                    effective['timing'], continuous_beat=context.beat,
                    source_beat=getattr(context, 'source_beat', None),
                )
                configs.setdefault(key, dict(node.config))['progress'] = progress
        for key, config in configs.items():
            if self.nodes[key].kind == 'layer_transition':
                validate_layer_transition(config)
            if self.nodes[key].kind == 'filter':
                validate_filter(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'space_flight':
                validate_space_flight(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'bitmap_camera':
                validate_bitmap_camera(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'viewport_camera':
                validate_viewport_camera(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'procedural_field':
                program = self.field_choreography.get(key)
                if program and program.lattice and config.get('field_type') not in AUTOMATA:
                    raise ValueError('a field automaton clock requires a cellular automaton')
                validate_field(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'raster_effect':
                validate_raster(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'layer_style':
                validate_style(config)
                validate_style_inputs(config, len(self.nodes[key].inputs))
            if self.nodes[key].kind == 'transition':
                validate_transition_geometry(config)
                validate_gl_transition(config)
        return configs

    def validate_required_backend(self, gpu_backend):
        if self.gl_transition_ids and (
                not callable(getattr(gpu_backend, 'render_gl_transition', None))
                or getattr(gpu_backend, 'closed', False)):
            from .effect_graph_gpu import GPUUnsupported

            raise GPUUnsupported('gl_transition requires an active OpenGL 3.3+ effect graph backend')

    def render(self, sources: dict[str, Image.Image], *, parameter_values=None,
               gpu_backend=None, gpu_strict=False, context=None, style_report=None,
               lod_history=None, lod_feedback=None, lod_exact=None, release_linear=False) -> Image.Image:
        """Render with optional resolved per-frame controls keyed by (node_id, property).

        Values are already evaluated by the host modulation engine. Never mutate
        the validated graph or its configuration during frame evaluation.
        """
        self.validate_required_backend(gpu_backend)
        if style_report is not None:
            if not isinstance(style_report, dict):
                raise ValueError('style_report must be a dictionary')
            # Clear stale caller diagnostics before validating this evaluation.
            style_report.clear()
        style_rows = {} if style_report is not None else None
        configs = self._resolved_configs(parameter_values, context)
        results = {}
        if gpu_backend is not None:
            # Last completed evaluation only; no feedback into deterministic effects.
            gpu_backend.last_dispatch = {'gpu_nodes': 0, 'cpu_fallbacks': 0}
            if callable(getattr(gpu_backend, 'begin_transfer_sample', None)):
                gpu_backend.begin_transfer_sample()
        # The pinned shader adapter uses the bridge and needs an active GPU.
        # Resident graphs and islands can retry the entire graph on the CPU.
        allow_resident = not self.gl_transition_ids
        if allow_resident and gpu_backend is not None and style_report is None and callable(
                getattr(gpu_backend, 'render_resident_graph', None)):
            from .effect_graph_gpu_resident import supported
            if supported(self, configs, precise_gpu=getattr(gpu_backend, 'supports_precise_spatial_warps', False)):
                from .effect_graph_gpu import GPUUnsupported
                try:
                    return gpu_backend.render_resident_graph(self, sources, configs)
                except GPUUnsupported:
                    if gpu_strict:
                        raise
                    # A resident budget rejection must fall back as a WHOLE
                    # graph, not incur more per-node uploads into the same budget.
                    gpu_backend.last_dispatch['cpu_fallbacks'] = 1
                    return self.render(sources, parameter_values=parameter_values,
                                       context=context, lod_history=lod_history, lod_feedback=lod_feedback, lod_exact=lod_exact)
        # Carry each branch's source alpha as immutable metadata. Unary effects,
        # including mattes and colour keys, inherit it through arbitrary forks.
        # A merge/transition starts a new source silhouette at its output.
        original_alphas = {}
        # Source/canvas clip pipelines are often linear. Release a consumed
        # image immediately in the ordinary CPU graph, without changing DAG
        # scheduling, pixel operators, or any fork/GPU/style behaviour.
        linear_chain = (release_linear is True and gpu_backend is None and style_report is None
                        and self.nodes[self.order[0]].kind == 'source'
                        and all(self.nodes[key].kind in {'optical', 'chroma_key', 'pinned_lut', 'copy', 'opacity'}
                                and self.nodes[key].inputs == (previous,)
                                for previous, key in zip(self.order, self.order[1:])))
        islands_by_member = {}
        if (allow_resident and gpu_backend is not None and not gpu_strict and style_report is None
                and getattr(gpu_backend, 'supports_gpu_islands', False)
                and callable(getattr(gpu_backend, 'render_resident_graph', None))):
            from .effect_graph_gpu_islands import plan_islands
            islands, rejected_islands = plan_islands(
                self, configs, precise_gpu=getattr(gpu_backend, 'supports_precise_spatial_warps', False))
            for island in islands:
                for member in island.members:
                    islands_by_member[member] = island
            if hasattr(gpu_backend, 'last_transport'):
                gpu_backend.last_transport['gpu_island_rejections'] = rejected_islands
        for key in self.order:
            node = self.nodes[key]
            kind = node.kind
            config = configs.get(key, node.config)
            island = islands_by_member.get(key)
            if island is not None and key != island.output:
                continue
            if island is not None:
                from .effect_graph_gpu_islands import execute_island
                from .effect_graph_gpu import GPUUnsupported
                try:
                    result = execute_island(gpu_backend, island, results)
                except GPUUnsupported:
                    gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    return self.render(sources, parameter_values=parameter_values,
                                       context=context, style_report=style_report,
                                       lod_history=lod_history, lod_feedback=lod_feedback, lod_exact=lod_exact)
                inputs = [results[name] for name in node.inputs if name in results]
            if kind == 'source':
                if key not in sources or sources[key].mode != 'RGBA':
                    raise ValueError(f'missing RGBA source: {key}')
                result = sources[key].copy()
            elif island is None:
                inputs = [results[name] for name in node.inputs]
                if kind != 'layer_style' and any(im.size != inputs[0].size for im in inputs):
                    raise ValueError('graph input dimensions must match')
                if kind == 'copy':
                    result = inputs[0].copy()
                elif kind == 'opacity':
                    # Applied by the universal per-node output-opacity stage.
                    result = inputs[0].copy()
                elif kind == 'matte':
                    if gpu_backend is not None:
                        from .effect_graph_gpu import GPUUnsupported
                        try:
                            result = gpu_backend.apply_matte(
                                inputs, config, original_alpha=original_alphas[node.inputs[0]])
                            gpu_backend.last_dispatch['gpu_nodes'] += 1
                        except GPUUnsupported:
                            if gpu_strict:
                                raise
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                            result = apply_matte(inputs, config, original_alpha=original_alphas[node.inputs[0]])
                    else:
                        result = apply_matte(inputs, config, original_alpha=original_alphas[node.inputs[0]])
                elif kind == 'chroma_key':
                    if gpu_backend is not None:
                        from .effect_graph_gpu import GPUUnsupported
                        try:
                            result = gpu_backend.chroma_key(
                                inputs[0], config, original_alpha=original_alphas[node.inputs[0]])
                            gpu_backend.last_dispatch['gpu_nodes'] += 1
                        except GPUUnsupported:
                            if gpu_strict:
                                raise
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                            result = chroma_key(inputs[0], config, original_alpha=original_alphas[node.inputs[0]])
                    else:
                        result = chroma_key(inputs[0], config, original_alpha=original_alphas[node.inputs[0]])
                elif kind == 'procedural_field':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('procedural_field GPU execution is not implemented; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result = render_procedural_field(
                        inputs[0], config, original_alpha=original_alphas[node.inputs[0]],
                    )
                elif kind == 'sam_matte':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('sam_matte requires a host surface; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    if key not in self.sam_assets:
                        self.sam_assets[key] = sam_matte.SamMatte(node.config, self.asset_base)
                    result = self.sam_assets[key].render(inputs[0], context)
                elif kind == 'ai_redetail':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('ai_redetail requires a host surface; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    if key not in self.redetail_assets:
                        self.redetail_assets[key] = ai_redetail.Redetail(node.config, self.asset_base)
                    result = self.redetail_assets[key].render(inputs[0], config, context, inputs[1:])
                elif kind == 'raster_effect':
                    # CPU reference, including identity operations in strict mode.
                    # Never advertise a raster node as an executed GPU shader.
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('raster_effect GPU execution is not implemented; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result, raster_alpha = render_raster_with_alpha(
                        inputs[0], config, original_alpha=original_alphas[node.inputs[0]],
                    )
                elif kind == 'space_flight':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('space_flight GPU execution is not implemented; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    if key not in self.space_assets:
                        self.space_assets[key] = SpaceSurvey(config['space_survey'], base=self.asset_base)
                    result = self.space_assets[key].render(inputs[0].size, config)
                elif kind == 'bitmap_camera':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('bitmap_camera GPU execution is not implemented; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    if key not in self.bitmap_assets:
                        manifest = Path(config['bitmap_manifest'])
                        if not manifest.is_absolute():
                            if self.asset_base is None:
                                raise ValueError('relative bitmap_manifest requires the project asset directory')
                            manifest = self.asset_base / manifest
                        self.bitmap_assets[key] = DeepZoomBitmap(manifest, digest=config.get('bitmap_manifest_sha256'))
                    bitmap = self.bitmap_assets[key]
                    canvas_size = inputs[0].size
                    zoom = config.get('field_camera_zoom', 1)
                    exact = DETAIL_KEY in config and exact_strategy(
                        bitmap, canvas_size, config, node.config, project_blend_frames=self.lod_blend_frames)
                    if DETAIL_KEY in config and (key in self.raster_camera_timelines
                            or zoom > bitmap.native_zoom(canvas_size) or (exact and zoom >= 1)):
                        def original_bitmap():
                            return bitmap.render(canvas_size, config)
                        result = self._render_raster_detail(
                            key, bitmap, canvas_size, config, original_bitmap, context, lod_history, lod_feedback, lod_exact)
                    else:
                        if key in self.raster_detail_assets:
                            self.raster_detail_assets[key].native_sample()
                        result = bitmap.render(canvas_size, config)
                elif kind == 'viewport_camera':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('viewport_camera GPU execution is not implemented; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result, warped_alpha = render_viewport_camera(
                        inputs[0], config, original_alpha=original_alphas[node.inputs[0]])
                    zoom = config.get('field_camera_zoom', 1)
                    exact = DETAIL_KEY in config and exact_strategy(
                        inputs[0], inputs[0].size, config, node.config, project_blend_frames=self.lod_blend_frames)
                    if DETAIL_KEY in config and (key in self.raster_camera_timelines
                            or zoom > 1 or (exact and zoom >= 1)):
                        if config.get('field_camera_border', 'transparent') != 'transparent':
                            raise ValueError('RasterMoves detail uses a transparent source boundary')
                        result = self._render_raster_detail(
                            key, inputs[0], inputs[0].size, config, lambda: result, context, lod_history, lod_feedback, lod_exact)
                    elif key in self.raster_detail_assets:
                        self.raster_detail_assets[key].native_sample()
                elif kind == 'spatial_warp':
                    validate_spatial(config, len(inputs))
                    from .effect_graph_gpu import GPUUnsupported
                    original = original_alphas[node.inputs[0]]
                    control_map = inputs[1] if len(inputs) == 2 else None
                    warp = getattr(gpu_backend, 'spatial_warp', None)
                    warped = None
                    if callable(warp):
                        try:
                            warped = warp(inputs, config, original_alpha=original)
                        except GPUUnsupported:
                            if gpu_strict:
                                raise
                        else:
                            if getattr(gpu_backend, 'last_spatial_draws', not spatial_is_identity(config)):
                                gpu_backend.last_dispatch['gpu_nodes'] += 1
                    elif gpu_strict:
                        raise GPUUnsupported('spatial_warp requires a compatible GPU backend')
                    if warped is None:
                        if gpu_backend is not None:
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                        warped = render_spatial_warp_with_alpha(
                            inputs[0], config, map_image=control_map,
                            original_alpha=original,
                        )
                    result, warped_alpha = warped
                elif kind == 'layer_style':
                    # M6 CPU reference: no claim of GPU-native style execution.
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('layer_style GPU execution is not implemented; use cpu or auto')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result = render_layer_style(
                        inputs[0], config, original_alpha=original_alphas[node.inputs[0]],
                        pattern_image=inputs[1] if len(inputs) == 2 else None,
                    )
                elif kind == 'chromatic_displacement':
                    if gpu_backend is None or not any(any(config.get(f'{c}_offset', [0, 0]))
                                                      for c in ('red', 'green', 'blue')):
                        result = _chromatic_displacement(inputs[0], config)
                    else:
                        from .effect_graph_gpu import GPUUnsupported
                        try:
                            result = gpu_backend.chromatic_displacement(inputs[0], config)
                            gpu_backend.last_dispatch['gpu_nodes'] += 1
                        except GPUUnsupported:
                            if gpu_strict:
                                raise
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                            result = _chromatic_displacement(inputs[0], config)
                elif kind == 'optical':
                    if gpu_backend is not None:
                        from .effect_graph_gpu import GPUUnsupported
                        if gpu_strict:
                            raise GPUUnsupported('optical effects require CPU')
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    if config['optic']=='masked_mix':
                        config={**config,'_reference':inputs[1],'_mask':inputs[2]}
                    elif config['optic']=='history_shutter':
                        config={**config,'_history':inputs[1:]}
                    elif len(inputs)==2:
                        if config['optic'] in ('cube_strip','stereo_anaglyph','stereo_side_by_side','depth_path_stroke'):
                            config = {**config, '_reference': inputs[1]}
                        else:
                            config = {**config, '_depth': inputs[1].convert('L')}
                    result = optics.render(inputs[0], config, context.output_seconds if context else 0)
                elif kind == 'pinned_overlay':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('pinned overlay uses CPU reference')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result=render_overlay(inputs[0],config)
                elif kind == 'pinned_lut':
                    if gpu_strict:
                        from .effect_graph_gpu import GPUUnsupported
                        raise GPUUnsupported('pinned LUT uses the CPU reference')
                    if gpu_backend is not None:
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result = render_lut(inputs[0], config['lut_asset'], config['lut_encoding'], config.get('mix', 1))
                elif kind == 'filter':
                    if (gpu_backend is None or config.get('filter_mix', 1) == 0
                            or config.get('filter_type', 'blur') == 'blur' and config.get('filter_radius', 1.5) == 0
                            or config.get('filter_type', 'blur') == 'bloom' and config.get('filter_strength', 1) == 0):
                        result = render_filter(inputs[0], config)
                    else:
                        from .effect_graph_gpu import GPUUnsupported
                        try:
                            result = gpu_backend.render_filter(inputs[0], config)
                            gpu_backend.last_dispatch['gpu_nodes'] += 1
                        except GPUUnsupported:
                            if gpu_strict:
                                raise
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                            result = render_filter(inputs[0], config)
                elif kind == 'spectral_displacement':
                    if gpu_backend is None or config.get('mix', 1) == 0:
                        # Zero mix is an exact, allocation-free source pass-through.
                        result = (inputs[0].copy() if config.get('mix', 1) == 0
                                  else spectral_displacement(inputs[0], config))
                    else:
                        from .effect_graph_gpu import GPUUnsupported
                        try:
                            result = gpu_backend.spectral_displacement(inputs[0], config)
                            gpu_backend.last_dispatch['gpu_nodes'] += 1
                        except GPUUnsupported:
                            if gpu_strict:
                                raise
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                            result = spectral_displacement(inputs[0], config)
                elif kind == 'gl_transition':
                    result = gpu_backend.render_gl_transition(
                        *inputs, config, output_seconds=context.output_seconds if context is not None else 0,
                    )
                    if 0 < config.get('progress', 0) < 1:
                        gpu_backend.last_dispatch['gpu_nodes'] += 1
                elif kind == 'layer_transition':
                    if gpu_backend is not None:
                        from .effect_graph_gpu import GPUUnsupported
                        if gpu_strict:
                            raise GPUUnsupported('layer_transition uses the CPU reference')
                        gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                    result = render_layer_transition(inputs[0], config)
                elif kind == 'transition':
                    # Revalidate after resolving DanceRudiment overrides.
                    validate_transition_matte(config)
                    validate_transition_spectral(config)
                    validate_transition_geometry(config)
                    validate_meteor(config)
                    style = config.get('transition_style', 'dissolve')
                    if {'mesh_cells','mesh_landmarks','mesh_occlusion','mesh_match_mode'}.intersection(config):
                        if style not in {'edge_mesh_morph','edge_mesh_region_morph','edge_mesh_strong_morph'}:
                            raise ValueError('mesh controls require an edge mesh transition')
                        from .edge_mesh_morph import validate_mesh_controls
                        validate_mesh_controls(config)
                    if style == 'edge_mesh_region_morph':
                        from .edge_mesh_morph import edge_mesh_morph,validate_mesh_controls
                        cells,landmarks,_,match_mode=validate_mesh_controls(config)
                        if gpu_backend is not None:
                            from .effect_graph_gpu import GPUUnsupported
                            if gpu_strict:
                                raise GPUUnsupported("Region edge mesh uses the CPU reference")
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                        result=edge_mesh_morph(inputs[0],inputs[1],config.get('progress',0),
                            cells=cells,landmarks=landmarks,occlusion=True,source_mask=inputs[2],target_mask=inputs[3],match_mode=match_mode)
                    elif style == 'gl_transition':
                        from .gl_transitions import render_gl_transition
                        result = render_gl_transition(gpu_backend, inputs[0], inputs[1], config)
                        if gpu_backend is not None and 0 < config.get('progress', 0) < 1:
                            gpu_backend.last_dispatch['gpu_nodes'] += 1
                    elif gpu_backend is not None and 0 < config.get('progress', 0) < 1:
                        if style not in {'dissolve', 'wipe', 'radial'}:
                            from .effect_graph_gpu import GPUUnsupported
                            if gpu_strict:
                                raise GPUUnsupported(f'{style} geometric/spectral/matte transition GPU shader is not implemented')
                            gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                            result = render_transition(inputs[0], inputs[1], config,
                                                       matte_image=inputs[2] if len(inputs) == 3 else None)
                        else:
                            from .effect_graph_gpu import GPUUnsupported
                            try:
                                result = gpu_backend.render_transition(inputs[0], inputs[1], config)
                                gpu_backend.last_dispatch['gpu_nodes'] += 1
                            except GPUUnsupported:
                                if gpu_strict:
                                    raise
                                gpu_backend.last_dispatch['cpu_fallbacks'] += 1
                                result = render_transition(inputs[0], inputs[1], config)
                    else:
                        # Exact endpoints never need a GPU upload.
                        result = render_transition(inputs[0], inputs[1], config,
                                                   matte_image=inputs[2] if len(inputs) == 3 else None)
                else:
                    result = inputs[0].copy()
                    for layer in inputs[1:]:
                        if config.get('mode', 'over') == 'over':
                            result = Image.alpha_composite(result, layer)
                        elif config.get('mode', 'over') != 'add':
                            result = composite_blend(result, layer, config['mode'])
                        else:
                            # Additive blend in premultiplied space, then unassociate.
                            import numpy as np
                            a = np.asarray(result, dtype=np.float32) / 255
                            b = np.asarray(layer, dtype=np.float32) / 255
                            ap, bp = a[..., 3:4], b[..., 3:4]
                            alpha = 1 - (1 - ap) * (1 - bp)
                            premul = np.clip(a[..., :3] * ap + b[..., :3] * bp, 0, alpha)
                            rgb = np.divide(premul, alpha, out=np.zeros_like(premul), where=alpha > 0)
                            result = Image.fromarray(np.uint8(np.rint(np.concatenate([rgb, alpha], axis=-1) * 255)), 'RGBA')
            # A branch's opacity belongs to its resulting surface, regardless
            # of effect kind. This also makes source, matte, transition and
            # composite opacity independently DanceRudiment-addressable.
            opacity = config.get('opacity', 1)
            if island is None and opacity != 1:
                result = result.copy()
                result.putalpha(result.getchannel('A').point(lambda a: round(a * opacity)))
            if kind == 'layer_style' and style_rows is not None:
                style_rows[key] = style_node_report(
                    node, config, inputs[0], result,
                    original_alpha=original_alphas[node.inputs[0]], gpu_backend=gpu_backend,
                )
            results[key] = result
            if island is not None:
                if key != self.output:
                    owner = island.lineage_source
                    original_alphas[key] = result.getchannel('A') if owner == key else original_alphas[owner]
            elif kind == 'raster_effect':
                original_alphas[key] = raster_alpha
            elif kind in {'spatial_warp', 'viewport_camera'}:
                original_alphas[key] = warped_alpha
            elif (kind=='pinned_overlay' and config.get('overlay_composite')=='over') or kind in {'source', 'sam_matte', 'composite', 'procedural_field', 'bitmap_camera', 'space_flight', 'transition', 'gl_transition'} or (kind=='optical' and config.get('optic') in ('stereo_anaglyph','stereo_side_by_side','path_texture_stamps','point_lattice','masked_mix') and config.get('optic_mix',1)!=0) or (kind=='optical' and config.get('optic') in ('history_shutter','depth_path_stroke') and config.get('optic_amount',1)*config.get('optic_mix',1)!=0):
                original_alphas[key] = result.getchannel('A')
            else:
                original_alphas[key] = original_alphas[node.inputs[0]]
            if linear_chain and node.inputs:
                previous = node.inputs[0]
                consumed = results.pop(previous)
                original_alphas.pop(previous)
                if consumed is not result:
                    consumed.close()
        final = results[self.output] if linear_chain else results[self.output].copy()
        if style_report is not None:
            style_report.update(completed_style_report(self, style_rows, final, context=context))
        return final


def _chromatic_displacement(image: Image.Image, config: dict) -> Image.Image:
    """Displace independently sampled RGB channels with transparent borders.

    Original alpha is retained so the effect cannot accidentally reveal pixels
    outside the source silhouette. A future spectral-band node will support
    arbitrary source/destination colours and separate channel-alpha policies.
    """
    import numpy as np
    src = np.asarray(image, dtype=np.uint8)
    height, width = src.shape[:2]
    output = np.zeros_like(src)
    output[..., 3] = src[..., 3]
    yy, xx = np.indices((height, width), dtype=np.float64)
    for index, key in enumerate(('red_offset', 'green_offset', 'blue_offset')):
        dx, dy = config.get(key, [0, 0])
        sx, sy = xx - dx, yy - dy
        # Bilinear sampling with a transparent (zero-valued) border. The
        # integer-offset case remains exact and agrees with the legacy path.
        x0 = np.floor(sx).astype(np.int64)
        y0 = np.floor(sy).astype(np.int64)
        tx, ty = sx - x0, sy - y0
        channel = np.zeros((height, width), dtype=np.float64)
        for ox, oy, weight in (
            (0, 0, (1 - tx) * (1 - ty)),
            (1, 0, tx * (1 - ty)),
            (0, 1, (1 - tx) * ty),
            (1, 1, tx * ty),
        ):
            xi, yi = x0 + ox, y0 + oy
            valid = (xi >= 0) & (xi < width) & (yi >= 0) & (yi < height)
            channel[valid] += src[yi[valid], xi[valid], index] * weight[valid]
        output[..., index] = np.uint8(np.rint(np.clip(channel, 0, 255)))
    return Image.fromarray(output, 'RGBA')
