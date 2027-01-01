"""M7.5 deterministic procedural RGBA textures, mattes and vector fields.

One reference input supplies canvas dimensions and optional coverage, never RGB.
Animation comes from resolved beat tracks and DanceRudiment values. Reuse M7.3 value
noise and M6.4 palette interpolation; do not introduce a second clock or RNG.
"""
from __future__ import annotations

from copy import deepcopy
import math

from PIL import Image

from .cellular_automata import (
    AUTOMATA, CYCLIC, EXCITABLE, FOREST_FIRE, LIFE_LIKE, RADIUS_TWO_PARITY, REACTION, TERNARY, VARIABLE_STATES,
    authored_cells, ca_surface, ca_work_units, sample_ca, timed_rule_fields, validate_ca,
)
from .drawn_fractals import DRAWN_DEPTH_LIMITS, DRAWN_FAMILIES, ORBIT_FAMILIES, STROKED_FAMILIES
from .effect_graph_spatial import _noise
from .lava_lamp import wax
from .fractals import (
    ESCAPE_FRACTAL_FAMILIES, FRACTAL_FAMILIES, ROOT_BASIN_FAMILIES, escape_time_field,
    GEOMETRIC_FRACTAL_FAMILIES, geometric_fractal_field, julia_escape_field, newton_fractal_field,
    projected_volume_coordinates,
)
from .orbit_traps import TRAP_DEFAULTS, TRAP_ENUMS, TRAP_RANGES, configured_trap, orbit_step_cost
from .fractal_camera import (
    camera_zoom_bounds, CAMERA_CLOCKS, CAMERA_DEFAULTS, CAMERA_EASINGS, CAMERA_MODES, CAMERA_PAN_PATHS, CAMERA_RANGES,
    MAX_CAMERA_KEYS, DEFAULT_CAMERA_EASING, CameraTimeline, camera_coordinates, camera_enabled,
)
from .planar_maps import (
    ADVANCED_PLANAR_FAMILIES, MAGNET_FAMILIES, PHOENIX_FAMILIES, SPIDER_FAMILIES, MAGNET_COLORS,
    advanced_planar_field,
)
from .voxel_fields import (
    BULB_VOLUMES, BURNING_JULIA_CONSTANT, QUATERNION_VOLUMES, RECURSIVE_VOLUMES, VOLUME_FRACTALS,
    prepared_voxel_field,
)
from .voxel_lattices import LATTICE_VOLUMES
from .voxel_sections import SECTION_MODES, section_work_units
from .effect_graph_layer_overlays import (
    DEFAULT_STOPS, _gradient_lut, _gradient_paint, overlay_control_apply,
    overlay_control_base, overlay_parameter_descriptors, stop_control_parts, validate_overlay,
)

FIELD_TYPES = frozenset({
    'constant', 'linear', 'radial', 'angular', 'stripes', 'rings', 'checker',
    'noise', 'fbm', 'ridged', 'cellular', 'lava_lamp', *FRACTAL_FAMILIES, *AUTOMATA,
})
TRAP_FAMILIES = ESCAPE_FRACTAL_FAMILIES | ROOT_BASIN_FAMILIES | ADVANCED_PLANAR_FAMILIES
FIELD_ENUMS = {
    **TRAP_ENUMS,
    "field_magnet_color": MAGNET_COLORS,
    'field_type': FIELD_TYPES,
    'field_output': frozenset({'grayscale', 'alpha', 'color', 'vector'}),
    'field_alpha_source': frozenset({'opaque', 'current', 'original'}),
    'field_repeat': frozenset({'clamp', 'repeat', 'mirror'}),
    'field_invert': frozenset({False, True}),
    'field_ca_boundary': frozenset({'fixed', 'wrap'}),
    'field_ca_neighborhood': frozenset({'moore', 'orthogonal'}),
    'field_ca_seed_mode': frozenset({'auto', 'single', 'random', 'cluster'}),
    'field_ca_view': frozenset({'slice', 'density', 'oblique', 'surface'}),
    'field_volume_view': frozenset({'slice', 'density', 'oblique', 'surface'}),
    'field_volume_section_mode': SECTION_MODES,
    'field_vector': frozenset({'independent', 'gradient', 'curl'}),
    'field_color_space': frozenset({'srgb', 'linear_srgb', 'oklab'}),
    'field_interpolation': frozenset({'linear', 'smoothstep', 'constant'}),
}
FIELD_RANGES = {
    'field_lava_size': (.25, 2.5), 'field_lava_intensity': (0, 3),
    **TRAP_RANGES,
    **CAMERA_RANGES,
    'field_map_constant.x': (-4, 4), 'field_map_constant.y': (-4, 4),
    'field_phoenix_feedback.x': (-1.5, 1.5), 'field_phoenix_feedback.y': (-1.5, 1.5),
    'field_spider_memory': (0, 1), 'field_magnet_tolerance': (1e-10, .01),
    'field_value': (0, 1),
    'field_scale.x': (.25, 8192), 'field_scale.y': (.25, 8192),
    'field_center.x': (0, 1), 'field_center.y': (0, 1),
    'field_offset.x': (-4096, 4096), 'field_offset.y': (-4096, 4096),
    'field_angle': (-720, 720), 'field_phase': (-10000, 10000),
    'field_seed': (0, 10000), 'field_octaves': (1, 6),
    'field_lacunarity': (1, 4), 'field_persistence': (0, 1),
    'field_duty': (0, 1), 'field_softness': (0, 1), 'field_jitter': (0, 1),
    'field_contrast': (0, 8), 'field_bias': (-1, 1), 'field_gamma': (.1, 8),
    'field_vector_gain': (0, 64), 'field_derivative_step': (.25, 32),
    'field_julia_c.x': (-2, 2), 'field_julia_c.y': (-2, 2),
    'field_julia_orbit_radius': (0, 2), 'field_julia_phase': (-1, 1),
    'field_julia_zoom': (.05, 32), 'field_julia_rotation': (-1, 1),
    'field_julia_iterations': (1, 512), 'field_julia_escape_radius': (2, 64),
    'field_julia_power': (2, 8),
    'field_fractal_center.x': (-4, 4), 'field_fractal_center.y': (-4, 4),
    'field_fractal_orbit_radius': (0, 4), 'field_fractal_phase': (-1, 1),
    'field_fractal_zoom': (.05, 64), 'field_fractal_rotation': (-1, 1),
    'field_fractal_iterations': (1, 512), 'field_fractal_escape_radius': (2, 64),
    'field_fractal_power': (2, 8),
    'field_newton_center.x': (-4, 4), 'field_newton_center.y': (-4, 4),
    'field_newton_phase': (-1, 1), 'field_newton_zoom': (.05, 64),
    'field_newton_rotation': (-1, 1), 'field_newton_iterations': (1, 256),
    'field_newton_degree': (3, 8), 'field_newton_tolerance': (1e-12, .1),
    'field_newton_relaxation': (.05, 2),
    'field_fractal_depth': (1, 12),
    'field_fractal_raster_size': (128, 1024), 'field_fractal_stroke': (1, 8),
    'field_ca_totalistic_rule': (0, 3**7 - 1),
    'field_fractal_branch_angle': (20, 70), 'field_ca_radius_two_rule': (0, (1 << 32) - 1),
    'field_ca_ant_speed': (1, 128),
    'field_ca_traffic_limit': (1, 12), 'field_ca_traffic_braking': (0, 1),
    'field_ca_fire_growth': (0, 1), 'field_ca_fire_lightning': (0, 1),
    'field_volume_size': (16, 96), 'field_volume_slice': (0, 1), 'field_volume_detail': (1, 6),
    'field_volume_power': (2, 8), 'field_volume_iterations': (4, 64),
    'field_volume_box_scale': (-3.5, 3.5),
    'field_volume_azimuth': (-180, 180), 'field_volume_elevation': (-90, 90),
    'field_volume_section_roll': (-180, 180), 'field_volume_slab_thickness': (0, 1),
    'field_volume_slab_samples': (1, 17),
    'field_volume_lattice_frequency': (.5, 8), 'field_volume_lattice_thickness': (.02, 1),
    'field_volume_lattice_octaves': (1, 4), 'field_volume_lattice_gain': (0, .85),
    'field_volume_lattice_phase': (-1, 1),
    'field_volume_julia_section': (-1, 1), 'field_volume_julia_j': (-1, 1), 'field_volume_julia_k': (-1, 1),
    'field_ca_radius': (2, 6), 'field_ca_birth_min': (0, 168), 'field_ca_birth_max': (0, 168),
    'field_ca_survive_min': (0, 168), 'field_ca_survive_max': (0, 168),
    'field_ca_feed': (0, .1), 'field_ca_kill': (0, .1),
    'field_ca_diffusion_u': (0, .2), 'field_ca_diffusion_v': (0, .2), 'field_ca_reaction_spots': (0, 32),
    'field_ca_width': (4, 512), 'field_ca_height': (4, 512), 'field_ca_depth': (2, 64),
    'field_ca_generation': (0, 512), 'field_ca_density': (0, 1),
    'field_ca_elementary_rule': (0, 255), 'field_ca_states': (3, 16),
    'field_ca_threshold': (1, 26), 'field_ca_slice': (0, 1),
    'field_ca_birth_mask': (-1, (1 << 27) - 1),
    'field_ca_survival_mask': (-1, (1 << 27) - 1),
}
FIELD_DEFAULTS = {
    'field_lava_size': 1, 'field_lava_intensity': 1,
    **TRAP_DEFAULTS,
    **CAMERA_DEFAULTS,
    'field_map_constant': [.54, .08], 'field_phoenix_feedback': [-.5, 0.],
    'field_spider_memory': .5, 'field_magnet_tolerance': 1e-4, 'field_magnet_color': 'split',
    'field_type': 'noise', 'field_output': 'grayscale', 'field_alpha_source': 'opaque',
    'field_value': .5, 'field_scale': [64, 64], 'field_center': [.5, .5],
    'field_offset': [0, 0], 'field_angle': 0, 'field_phase': 0,
    'field_seed': 0, 'field_octaves': 3, 'field_lacunarity': 2, 'field_persistence': .5,
    'field_repeat': 'clamp', 'field_duty': .5, 'field_softness': .1, 'field_jitter': 1,
    'field_contrast': 1, 'field_bias': 0, 'field_gamma': 1, 'field_invert': False,
    'field_vector': 'curl', 'field_vector_gain': 1, 'field_derivative_step': 1,
    'field_color_space': 'srgb', 'field_interpolation': 'linear',
    'field_julia_c': [-.8, .156], 'field_julia_orbit_radius': 0,
    'field_julia_phase': 0, 'field_julia_zoom': 1, 'field_julia_rotation': 0,
    'field_julia_iterations': 96, 'field_julia_escape_radius': 4,
    'field_julia_power': 2,
    'field_fractal_center': [0, 0], 'field_fractal_orbit_radius': 0,
    'field_fractal_phase': 0, 'field_fractal_zoom': 1,
    'field_fractal_rotation': 0, 'field_fractal_iterations': 96,
    'field_fractal_escape_radius': 4, 'field_fractal_power': 2,
    'field_newton_center': [0, 0], 'field_newton_phase': 0,
    'field_newton_zoom': 1, 'field_newton_rotation': 0,
    'field_newton_iterations': 48, 'field_newton_degree': 3,
    'field_newton_tolerance': 1e-6, 'field_newton_relaxation': 1,
    'field_fractal_depth': 6, 'field_fractal_raster_size': 512, 'field_fractal_stroke': 2,
    'field_ca_totalistic_rule': 777, 'field_fractal_branch_angle': 45,
    'field_ca_radius_two_rule': RADIUS_TWO_PARITY, 'field_ca_ant_speed': 32,
    'field_ca_traffic_limit': 5, 'field_ca_traffic_braking': .28,
    'field_ca_fire_growth': .016, 'field_ca_fire_lightning': .001,
    'field_volume_size': 48, 'field_volume_slice': .5, 'field_volume_view': 'oblique', 'field_volume_detail': 3,
    'field_volume_power': 8, 'field_volume_iterations': 16, 'field_volume_box_scale': -1.7,
    'field_volume_azimuth': 0, 'field_volume_elevation': 0,
    'field_volume_section_mode': 'nearest', 'field_volume_section_roll': 0,
    'field_volume_slab_thickness': .2, 'field_volume_slab_samples': 7,
    'field_volume_lattice_frequency': 1.5, 'field_volume_lattice_thickness': .24,
    'field_volume_lattice_octaves': 1, 'field_volume_lattice_gain': .38, 'field_volume_lattice_phase': 0,
    'field_volume_julia_section': 0, 'field_volume_julia_j': 0, 'field_volume_julia_k': 0,
    'field_ca_radius': 2, 'field_ca_birth_min': 7, 'field_ca_birth_max': 8,
    'field_ca_survive_min': 5, 'field_ca_survive_max': 9,
    'field_ca_feed': .035, 'field_ca_kill': .059,
    'field_ca_diffusion_u': .16, 'field_ca_diffusion_v': .08, 'field_ca_reaction_spots': 0,
    'field_ca_width': 64, 'field_ca_height': 64, 'field_ca_depth': 24,
    'field_ca_generation': 48, 'field_ca_density': .34,
    'field_ca_elementary_rule': 30, 'field_ca_states': 6, 'field_ca_threshold': 2,
    'field_ca_birth_mask': -1, 'field_ca_survival_mask': -1,
    'field_ca_slice': .5, 'field_ca_view': 'oblique',
    'field_ca_boundary': 'fixed', 'field_ca_neighborhood': 'moore', 'field_ca_seed_mode': 'auto',
}
FIELD_FIELDS = frozenset(FIELD_DEFAULTS) | {'field_palette', 'field_ca_initial', 'field_choreography', 'field_camera_timeline'}
FIELD_CONTROLS = frozenset(FIELD_ENUMS) | frozenset(FIELD_RANGES)
_VECTORS = {
    'field_scale', 'field_center', 'field_offset', 'field_julia_c',
    'field_camera_pan', 'field_camera_anchor', 'field_camera_drift',
    'field_fractal_center', 'field_newton_center', 'field_trap_center', 'field_map_constant', 'field_phoenix_feedback',
}
_INTEGERS = {
    'field_seed', 'field_octaves', 'field_julia_iterations', 'field_julia_power',
    'field_fractal_iterations', 'field_fractal_power',
    'field_newton_iterations', 'field_newton_degree', 'field_fractal_depth',
    'field_ca_width', 'field_ca_height', 'field_ca_depth', 'field_ca_generation',
    'field_ca_elementary_rule', 'field_ca_states', 'field_ca_threshold',
    'field_ca_birth_mask', 'field_ca_survival_mask', 'field_ca_totalistic_rule',
    'field_fractal_raster_size', 'field_fractal_stroke', 'field_ca_radius_two_rule', 'field_ca_ant_speed',
    'field_ca_traffic_limit',
    'field_volume_size', 'field_volume_detail', 'field_volume_power', 'field_volume_iterations',
    'field_volume_slab_samples', 'field_volume_lattice_octaves',
    'field_ca_reaction_spots',
    'field_ca_radius', 'field_ca_birth_min', 'field_ca_birth_max', 'field_ca_survive_min', 'field_ca_survive_max',
}
_GRAPH_FIELDS = {'id', 'type', 'inputs', 'opacity'}
MAX_PIXELS = 33_177_600
MAX_DIMENSION = 16384
MAX_TILE_PIXELS = 262144
MAX_WORK_UNITS = 1_000_000_000
TILE_ROWS = 48


def _number(value, name, bounds, *, integer=False):
    if (type(value) not in (float, int) or not math.isfinite(value)
            or not bounds[0] <= value <= bounds[1] or (integer and type(value) is not int)):
        raise ValueError(f'{name} must be {"an integer" if integer else "finite"} in {bounds}')


def _palette_config(config):
    # Do not expose the overlay's geometric settings in the field's namespace.
    return {
        'style_type': 'gradient_overlay',
        'gradient_stops': config.get('field_palette', DEFAULT_STOPS),
        'gradient_space': config.get('field_color_space', 'srgb'),
        'gradient_interpolation': config.get('field_interpolation', 'linear'),
    }


def _palette_path(name):
    if isinstance(name, str) and name.startswith('field_palette.'):
        return 'gradient_stops.' + name.removeprefix('field_palette.')
    return None


def field_control_valid(config, name):
    if not isinstance(name, str):
        return False
    return (name in FIELD_CONTROLS or
            (_palette_path(name) is not None and
             stop_control_parts(_palette_config(config), _palette_path(name)) is not None))


def validate_field(config, input_count=None):
    """Validate the complete resolved table before allocating image buffers."""
    if not isinstance(config, dict) or set(config) - FIELD_FIELDS - _GRAPH_FIELDS - {'_field_ca_injections', '_field_ca_rule_changes'}:
        raise ValueError('unknown procedural_field property')
    if input_count is not None and (type(input_count) is not int or input_count != 1):
        raise ValueError('procedural_field needs one canvas/coverage reference input')
    for name, choices in FIELD_ENUMS.items():
        value = config.get(name, FIELD_DEFAULTS[name])
        correct_type = type(value) is bool if name == 'field_invert' else isinstance(value, str)
        if not correct_type or value not in choices:
            raise ValueError(f'invalid {name}')
    for name in _VECTORS:
        values = config.get(name, FIELD_DEFAULTS[name])
        if not isinstance(values, (list, tuple)) or len(values) != 2:
            raise ValueError(f'{name} requires two components')
        for axis, value in zip('xy', values):
            _number(value, f'{name}.{axis}', FIELD_RANGES[f'{name}.{axis}'])
    for name, bounds in FIELD_RANGES.items():
        if '.' not in name:
            _number(config.get(name, FIELD_DEFAULTS[name]), name, bounds, integer=name in _INTEGERS)
    _number(config.get('opacity', 1), 'opacity', (0, 1))
    validate_overlay(_palette_config(config))
    family = config.get('field_type')
    if family not in FRACTAL_FAMILIES and ('field_camera_timeline' in config or camera_enabled(config)):
        raise ValueError('fractal camera controls require a fractal field')
    if 'field_camera_timeline' in config:
        CameraTimeline(config)
    if (config.get('field_trap_shape', 'none') != 'none' and config.get('field_trap_mix', 1)
            and family not in TRAP_FAMILIES):
        raise ValueError('active orbit traps require a planar escape-time or root-basin fractal')
    if 'field_choreography' in config:
        from .field_choreography import parse_choreography

        parse_choreography(config)
    if family in AUTOMATA:
        validate_ca(config)
        for _, cells in config.get('_field_ca_injections', ()):
            authored_cells({**config, 'field_ca_initial': cells})
    elif {'_field_ca_injections', '_field_ca_rule_changes'} & config.keys():
        raise ValueError('a field automaton clock requires a cellular automaton')
    elif 'field_ca_initial' in config:
        raise ValueError('field_ca_initial requires a cellular automaton')
    if family == 'mandelbox' and abs(config.get('field_volume_box_scale', -1.7)) < 1.1:
        raise ValueError('field_volume_box_scale requires magnitude at least 1.1')
    if family in DRAWN_DEPTH_LIMITS and config.get('field_fractal_depth', 6) > DRAWN_DEPTH_LIMITS[family]:
        raise ValueError(f'field_fractal_depth exceeds the {family} limit of {DRAWN_DEPTH_LIMITS[family]}')


def field_control_base(config, name):
    if not field_control_valid(config, name):
        raise ValueError('unknown procedural_field control')
    if _palette_path(name):
        return overlay_control_base(_palette_config(config), _palette_path(name))
    if '.' in name:
        base, axis = name.split('.')
        default = (BURNING_JULIA_CONSTANT if base == 'field_julia_c' and config.get('field_type') == 'burning_julia_bulb'
                   else FIELD_DEFAULTS[base])
        return config.get(base, default)['xy'.index(axis)]
    return config.get(name, FIELD_DEFAULTS[name])


def field_control_apply(config, name, value):
    """Detached single-property update; joint palette constraints checked later."""
    if not field_control_valid(config, name):
        raise ValueError('unknown procedural_field control')
    out = dict(config)
    if _palette_path(name):
        updated = overlay_control_apply(_palette_config(config), _palette_path(name), value)
        out['field_palette'] = updated['gradient_stops']
        return out
    if name in FIELD_ENUMS:
        correct_type = type(value) is bool if name == 'field_invert' else isinstance(value, str)
        if not correct_type or value not in FIELD_ENUMS[name]:
            raise ValueError(f'invalid {name}')
    else:
        bounds = camera_zoom_bounds(config) if name == "field_camera_zoom" else FIELD_RANGES[name]
        _number(value, name, bounds)
        if name in _INTEGERS:
            value = round(value)
    if '.' in name:
        base, axis = name.split('.')
        out[base] = [field_control_base(config, f'{base}.{v}') for v in 'xy']
        out[base]['xy'.index(axis)] = value
    else:
        out[name] = value
    return out


def _section_controls(config):
    mode = config.get('field_volume_section_mode', 'nearest')
    fields = {'field_volume_section_mode'}
    if mode != 'nearest':
        fields.add('field_volume_section_roll')
    if mode in {'slab_mean', 'slab_max'}:
        fields.update({'field_volume_slab_thickness', 'field_volume_slab_samples'})
    return fields


def _active(config):
    kind = config.get('field_type', 'noise')
    active = {'opacity', 'field_type', 'field_output', 'field_alpha_source',
              'field_contrast', 'field_bias', 'field_gamma', 'field_invert'}
    if kind == 'constant':
        active.add('field_value')
    elif kind == 'julia':
        active.update({
            'field_scale', 'field_center', 'field_offset', 'field_angle',
            'field_julia_c', 'field_julia_orbit_radius', 'field_julia_phase',
            'field_julia_zoom', 'field_julia_rotation', 'field_julia_iterations',
            'field_julia_escape_radius', 'field_julia_power',
        })
    elif kind in ADVANCED_PLANAR_FAMILIES:
        active.update({'field_scale', 'field_center', 'field_offset', 'field_angle',
                       'field_fractal_center', 'field_fractal_orbit_radius', 'field_fractal_phase',
                       'field_fractal_zoom', 'field_fractal_rotation', 'field_fractal_iterations',
                       'field_fractal_escape_radius'})
        if kind.endswith('_julia'):
            active.add('field_map_constant')
        if kind in MAGNET_FAMILIES:
            active.update({'field_magnet_color', 'field_magnet_tolerance'})
        else:
            active.add('field_fractal_power')
        if kind in PHOENIX_FAMILIES:
            active.add('field_phoenix_feedback')
        if kind in SPIDER_FAMILIES:
            active.add('field_spider_memory')
    elif kind in ESCAPE_FRACTAL_FAMILIES:
        active.update({
            'field_scale', 'field_center', 'field_offset', 'field_angle',
            'field_fractal_center', 'field_fractal_orbit_radius', 'field_fractal_phase',
            'field_fractal_zoom', 'field_fractal_rotation', 'field_fractal_iterations',
            'field_fractal_escape_radius', 'field_fractal_power',
        })
    elif kind in GEOMETRIC_FRACTAL_FAMILIES:
        active.update({
            'field_scale', 'field_center', 'field_offset', 'field_angle',
            'field_fractal_center', 'field_fractal_orbit_radius', 'field_fractal_phase',
            'field_fractal_zoom', 'field_fractal_rotation', 'field_fractal_depth',
        })
        if kind in DRAWN_FAMILIES:
            active.add('field_fractal_raster_size')
        if kind == 'pythagoras_tree':
            active.add('field_fractal_branch_angle')
        if kind in STROKED_FAMILIES:
            active.add('field_fractal_stroke')
        if kind in (ORBIT_FAMILIES | {'barnsley_fern'}):
            active.add('field_seed')
    elif kind in VOLUME_FRACTALS:
        active.update({'field_scale', 'field_center', 'field_offset', 'field_angle',
                       'field_fractal_center', 'field_fractal_orbit_radius', 'field_fractal_phase',
                       'field_fractal_zoom', 'field_fractal_rotation', 'field_volume_size', 'field_volume_view',
                       'field_volume_azimuth', 'field_volume_elevation'})
        if config.get('field_volume_view') == 'slice':
            active.add('field_volume_slice')
            active.update(_section_controls(config))
        if kind in LATTICE_VOLUMES:
            active.update({'field_volume_lattice_frequency', 'field_volume_lattice_thickness',
                           'field_volume_lattice_octaves', 'field_volume_lattice_gain', 'field_volume_lattice_phase'})
        elif kind in RECURSIVE_VOLUMES:
            active.add('field_volume_detail')
        else:
            active.add('field_volume_iterations')
        if kind in BULB_VOLUMES:
            active.add('field_volume_power')
        if kind == 'mandelbox':
            active.add('field_volume_box_scale')
        if kind in {'quaternion_julia', 'julia_bulb', 'burning_julia_bulb'}:
            active.update({'field_julia_c', 'field_volume_julia_j'})
        if kind == 'quaternion_julia':
            active.add('field_volume_julia_k')
        if kind in QUATERNION_VOLUMES:
            active.add('field_volume_julia_section')
    elif kind in AUTOMATA:
        dimension = AUTOMATA[kind]
        active.update({
            'field_scale', 'field_center', 'field_offset', 'field_angle', 'field_seed',
            'field_ca_width', 'field_ca_height', 'field_ca_generation',
            'field_ca_boundary', 'field_ca_seed_mode', 'field_ca_density',
        })
        if kind in {'ca_wireworld', 'ca_langton_ant'}:
            active.difference_update({'field_ca_seed_mode', 'field_ca_density'})
        if kind == 'ca_langton_ant':
            active.add('field_ca_ant_speed')
        if kind == 'ca_traffic':
            active.update({'field_ca_traffic_limit', 'field_ca_traffic_braking'})
        elif dimension == 1 and kind not in REACTION:
            active.add('field_ca_totalistic_rule' if kind in TERNARY else
                       'field_ca_radius_two_rule' if kind == 'ca_radius_two' else 'field_ca_elementary_rule')
        elif kind not in (REACTION | {'ca_langton_ant', 'ca_margolus', 'ca_margolus_3d', 'ca_toom', 'ca_larger_than_life'}):
            active.add('field_ca_neighborhood')
        if dimension == 3:
            active.update({'field_ca_depth', 'field_ca_view', 'field_volume_azimuth', 'field_volume_elevation'})
            if config.get('field_ca_view') == 'slice':
                active.add('field_ca_slice')
                active.update(_section_controls(config))
        if kind in REACTION:
            active.update({'field_ca_feed', 'field_ca_kill', 'field_ca_diffusion_u', 'field_ca_diffusion_v',
                           'field_ca_reaction_spots'})
            if config.get('field_ca_reaction_spots', 0):
                active.difference_update({'field_ca_seed_mode', 'field_ca_density'})
        if kind == 'ca_larger_than_life':
            active.update({'field_ca_radius', 'field_ca_birth_min', 'field_ca_birth_max',
                           'field_ca_survive_min', 'field_ca_survive_max'})
        if kind in FOREST_FIRE:
            active.update({'field_ca_fire_growth', 'field_ca_fire_lightning'})
        if kind in LIFE_LIKE:
            active.update({'field_ca_birth_mask', 'field_ca_survival_mask'})
        if kind in VARIABLE_STATES:
            active.add('field_ca_states')
        if kind in (EXCITABLE | CYCLIC):
            active.add('field_ca_threshold')
        if 'field_ca_initial' in config:
            active.difference_update({'field_ca_seed_mode', 'field_ca_density', 'field_ca_reaction_spots'})
    elif kind in ROOT_BASIN_FAMILIES:
        active.update({
            'field_scale', 'field_center', 'field_offset', 'field_angle',
            'field_newton_center', 'field_newton_phase', 'field_newton_zoom',
            'field_newton_rotation', 'field_newton_iterations', 'field_newton_degree',
            'field_newton_tolerance', 'field_newton_relaxation',
        })
    else:
        active.update({'field_scale', 'field_center', 'field_offset', 'field_phase'})
        # Rotation does not change radial scalar distance.
        if kind not in {'radial', 'rings'}:
            active.add('field_angle')
    if kind in FRACTAL_FAMILIES:
        active.update(CAMERA_DEFAULTS)
    if kind in TRAP_FAMILIES:
        active.add('field_trap_shape')
        shape = config.get('field_trap_shape', 'none')
        if shape != 'none':
            active.update({'field_trap_center', 'field_trap_width', 'field_trap_mix', 'field_trap_detail',
                           'field_trap_region', 'field_trap_combine'})
            if shape not in {'point', 'circle'}:
                active.add('field_trap_rotation')
            if shape not in {'point', 'line', 'cross'}:
                active.add('field_trap_radius')
            if config.get('field_trap_detail') == 'bands':
                active.add('field_trap_bands')
    if kind == 'lava_lamp':
        active.update({'field_seed', 'field_lava_size'})
        if config.get('field_output', 'grayscale') in {'color', 'grayscale'}:
            active.add('field_lava_intensity')
    if kind in {'noise', 'fbm', 'ridged', 'cellular'}:
        active.add('field_seed')
    if kind in {'fbm', 'ridged'}:
        active.update({'field_octaves', 'field_lacunarity', 'field_persistence'})
    if kind in {'stripes', 'rings', 'checker'}:
        active.update({'field_softness', 'field_duty'})
    if kind in {'linear', 'radial', 'angular'}:
        active.add('field_repeat')
    if kind == 'cellular':
        active.add('field_jitter')
    if config.get('field_output', 'grayscale') == 'color':
        active.update({'field_palette', 'field_color_space', 'field_interpolation'})
    if config.get('field_output') == 'vector':
        active.update({'field_vector', 'field_vector_gain'})
        if config.get('field_vector', 'curl') != 'independent':
            active.add('field_derivative_step')
    return active


def field_parameter_descriptors(config=None, *, input_count=None):
    config = {} if config is None else config
    validate_field(config, input_count)
    active, result = _active(config), {}
    for name in sorted(FIELD_CONTROLS | {'opacity'}):
        base = name.split('.')[0]
        value = config.get('opacity', 1) if name == 'opacity' else field_control_base(config, name)
        default_config = ({'field_type': 'burning_julia_bulb'}
                          if base == 'field_julia_c' and config.get('field_type') == 'burning_julia_bulb' else {})
        default = 1 if name == 'opacity' else field_control_base(default_config, name)
        clock_owned = name == 'field_ca_generation' and 'automaton' in config.get('field_choreography', {})
        item = dict(value=value, default=default, animatable=not clock_owned, active=base in active)
        if clock_owned:
            item['driver'] = 'field_choreography.automaton'
        if name in FIELD_ENUMS:
            item.update(type='boolean' if name == 'field_invert' else 'enum',
                        choices=sorted(FIELD_ENUMS[name]), interpolation='discrete')
        else:
            unit = ('pixels' if base in {'field_scale', 'field_offset', 'field_derivative_step'} else
                    'degrees' if name in {'field_angle', 'field_fractal_branch_angle',
                                          'field_volume_azimuth', 'field_volume_elevation', 'field_volume_section_roll'} else
                    'normalized_turn' if name in {
                        'field_julia_phase', 'field_julia_rotation',
                        'field_fractal_phase', 'field_fractal_rotation',
                        'field_newton_phase', 'field_newton_rotation', 'field_trap_rotation', 'field_volume_lattice_phase',
                    } else
                    'iterations' if name in {
                        'field_julia_iterations', 'field_fractal_iterations',
                        'field_newton_iterations',
                    } else
                    'field_units' if name in {'field_phase', 'field_camera_anchor.x', 'field_camera_anchor.y',
                                                'field_camera_drift.x', 'field_camera_drift.y'} else
                    'formula_units' if base == 'field_camera_pan' else
                    'integer' if name in _INTEGERS else 'ratio')
            bounds = (0, 1) if name == 'opacity' else FIELD_RANGES[name]
            family = config.get('field_type')
            if name == 'field_fractal_depth' and family in DRAWN_DEPTH_LIMITS:
                bounds = (1, DRAWN_DEPTH_LIMITS[family])
            item.update(type='integer' if name in _INTEGERS else 'number', units=unit,
                        range=list(bounds),
                        interpolation='nearest' if name in _INTEGERS else 'linear')
        result[name] = item
    for name, item in overlay_parameter_descriptors(_palette_config(config)).items():
        if name.startswith('gradient_stops.'):
            key = name.replace('gradient_stops.', 'field_palette.', 1)
            item = deepcopy(item)
            item.pop('styles', None)
            item.pop('outputs', None)
            # The overlay descriptor uses its configured value as "default".
            item['value'] = field_control_base(config, key)
            factory = field_control_valid({}, key)
            item['default'] = field_control_base({}, key) if factory else None
            item['active'] = 'field_palette' in active
            result[key] = item
    return deepcopy(result)


def field_capabilities(config=None, *, input_count=None):
    config = {} if config is None else config
    validate_field(config, input_count)
    result = {
        'schema': 'framerudiments.procedural-field.v1', 'backend': 'cpu', 'gpu_native': False,
        'input_count': 1, 'reference_rgb_used': False, 'canvas_expansion': False,
        'deterministic': True, 'temporal_history': False, 'alpha_lineage': 'new-generated-surface',
        'field_type': config.get('field_type', 'noise'),
        'output': config.get('field_output', 'grayscale'),
        'vector_encoding': {'channels': 'RG', 'neutral_byte': 128, 'negative_scale': 128,
                            'positive_scale': 127, 'blue_byte': 128},
        'max_pixels': MAX_PIXELS, 'max_dimension': MAX_DIMENSION,
        'max_tile_pixels': MAX_TILE_PIXELS, 'max_work_units': MAX_WORK_UNITS,
        'controls': field_parameter_descriptors(config, input_count=input_count),
    }
    result['choreography'] = {
        'property': 'field_choreography', 'clock_choices': ['continuous', 'source'],
        'trigger_choices': ['beats', 'signal', 'grid', 'cue_labels'], 'injection_snap': 'next_generation',
        'track_playback_choices': ['loop', 'ping_pong'],
        'track_interpolation_choices': ['linear', 'smoothstep', 'step'],
        'restart_choices': ['beats', 'cue_labels'], 'swing_range': [0, .49],
        'section_choices': ['beats', 'cue_labels'], 'section_easing_choices': ['linear', 'smoothstep'],
        'max_sections': 24, 'max_section_properties': 32,
        'tracks': 'numeric field controls', 'max_tracks': 32, 'max_input_bindings': 16,
        'configured': deepcopy(config.get('field_choreography')),
    }
    family = config.get('field_type', 'noise')
    if family in FRACTAL_FAMILIES:
        prefix = ('field_julia' if family == 'julia' else
                  'field_newton' if family in ROOT_BASIN_FAMILIES else 'field_fractal')
        result['fractal_camera'] = {
            'timeline': 'field_camera_timeline', 'clocks': list(CAMERA_CLOCKS), 'modes': list(CAMERA_MODES),
            'easings': list(CAMERA_EASINGS), 'pan_paths': list(CAMERA_PAN_PATHS),
            'default_easing': DEFAULT_CAMERA_EASING, 'default_pan_path': 'linear',
            'max_keys': MAX_CAMERA_KEYS, 'zoom_interpolation': 'geometric',
            'zoom_range': list(CAMERA_RANGES['field_camera_zoom']),
            'viewport': 'projected volume' if family in VOLUME_FRACTALS else 'formula plane',
            'configured': deepcopy(config.get('field_camera_timeline')),
        }
        result['fractal'] = {
            'family': family,
            'available_families': sorted(FRACTAL_FAMILIES),
            'escape_time': family in (ESCAPE_FRACTAL_FAMILIES | PHOENIX_FAMILIES | SPIDER_FAMILIES),
            'rational_map': family in MAGNET_FAMILIES,
            'orbit_memory': family in (PHOENIX_FAMILIES | SPIDER_FAMILIES),
            'plane': ('seed' if family == 'julia' or family.endswith('_julia') else 'parameter')
            if family in (ESCAPE_FRACTAL_FAMILIES | ADVANCED_PLANAR_FAMILIES) else None,
            'newton_basin': family == 'newton',
            'root_basin_method': family if family in ROOT_BASIN_FAMILIES else None,
            'geometric': family in GEOMETRIC_FRACTAL_FAMILIES,
            'sampled_mask': family in (DRAWN_FAMILIES | VOLUME_FRACTALS),
            'volume': family in VOLUME_FRACTALS,
            'periodic_nodal_volume': family in LATTICE_VOLUMES,
            'quaternion_parameter_volume': family == 'quaternion_mandelbrot',
            'motion_normalized_range': [-1, 1],
            'periodic_control_span': 2,
            'periodic_control_radians': 2 * math.pi,
            'joined_endpoints': True,
            'orbit_traps': family in TRAP_FAMILIES,
            'periodic_controls': [f'{prefix}_phase', f'{prefix}_rotation'],
        }
    if family in VOLUME_FRACTALS or AUTOMATA.get(family) == 3:
        result['voxel_section'] = {
            'projection': 'orthographic', 'modes': sorted(SECTION_MODES),
            'max_slab_samples': 17, 'interpolation': 'trilinear_except_nearest',
        }
    if family in AUTOMATA:
        result['cellular_automaton'] = {
            'dimension': AUTOMATA[family], 'family': family,
            'available_families': dict(sorted(AUTOMATA.items())),
            'generation_control': 'field_ca_generation', 'stateless_seek': True,
            'initial_cells': 'field_ca_initial', 'initial_cells_are_static': True,
            'timed_rule_settings': sorted(timed_rule_fields(family)),
            'timed_rule_property': 'field_choreography.automaton.rule_changes',
        }
    return result


def _repeat(value, mode):
    import numpy as np
    if mode == 'repeat':
        return np.mod(value, 1)
    if mode == 'mirror':
        return 1 - np.abs(np.mod(value, 2) - 1)
    return np.clip(value, 0, 1)


def _band(coordinate, duty, softness):
    import numpy as np
    if duty == 0 or duty == 1:
        return np.full_like(coordinate, duty)
    # A centred band gives symmetric feathering at both wrap boundaries.
    distance = np.abs(np.mod(coordinate + .5, 1) - .5)
    half = duty * .5
    edge = min(duty, 1 - duty) * softness * .5
    if edge == 0:
        return (distance < half).astype(np.float64)
    t = np.clip((half + edge - distance) / (2 * edge), 0, 1)
    return t * t * (3 - 2 * t)


def _scalar(u, v, config, ca=None):
    import numpy as np
    kind, phase = config.get('field_type', 'noise'), config.get('field_phase', 0)
    if kind in FRACTAL_FAMILIES:
        prefix = ('field_julia' if kind == 'julia' else
                  'field_newton' if kind in ROOT_BASIN_FAMILIES else 'field_fractal')
        u, v = camera_coordinates(u, v, config, prefix)
    seed = config.get('field_seed', 0)
    if kind == 'constant':
        value = np.full_like(u, config.get('field_value', .5))
    elif kind == 'lava_lamp':
        value = wax(u, v, phase, seed, config.get('field_lava_size', 1))
    elif kind == 'julia':
        value = julia_escape_field(
            u, v,
            constant=config.get('field_julia_c', [-.8, .156]),
            orbit_radius=config.get('field_julia_orbit_radius', 0),
            phase=config.get('field_julia_phase', 0),
            zoom=config.get('field_julia_zoom', 1),
            rotation=config.get('field_julia_rotation', 0),
            iterations=config.get('field_julia_iterations', 96),
            escape_radius=config.get('field_julia_escape_radius', 4),
            power=config.get('field_julia_power', 2),
            trap=configured_trap(config),
        )
    elif kind in ADVANCED_PLANAR_FAMILIES:
        value = advanced_planar_field(
            u, v, family=kind, center=config.get('field_fractal_center', [0, 0]),
            constant=config.get('field_map_constant', [.54, .08]),
            orbit_radius=config.get('field_fractal_orbit_radius', 0),
            phase=config.get('field_fractal_phase', 0), zoom=config.get('field_fractal_zoom', 1),
            rotation=config.get('field_fractal_rotation', 0), iterations=config.get('field_fractal_iterations', 96),
            escape_radius=config.get('field_fractal_escape_radius', 4), power=config.get('field_fractal_power', 2),
            phoenix_feedback=config.get('field_phoenix_feedback', [-.5, 0]),
            spider_memory=config.get('field_spider_memory', .5),
            magnet_tolerance=config.get('field_magnet_tolerance', 1e-4),
            magnet_color=config.get('field_magnet_color', 'split'), trap=configured_trap(config),
        )
    elif kind in ESCAPE_FRACTAL_FAMILIES:
        value = escape_time_field(
            u, v,
            family=kind,
            center=config.get('field_fractal_center', [0, 0]),
            orbit_radius=config.get('field_fractal_orbit_radius', 0),
            phase=config.get('field_fractal_phase', 0),
            zoom=config.get('field_fractal_zoom', 1),
            rotation=config.get('field_fractal_rotation', 0),
            iterations=config.get('field_fractal_iterations', 96),
            escape_radius=config.get('field_fractal_escape_radius', 4),
            power=config.get('field_fractal_power', 2),
            trap=configured_trap(config),
        )
    elif kind in GEOMETRIC_FRACTAL_FAMILIES:
        value = geometric_fractal_field(
            u, v, family=kind,
            depth=config.get('field_fractal_depth', 6),
            raster_size=config.get('field_fractal_raster_size', 512),
            stroke=config.get('field_fractal_stroke', 2), seed=seed,
            branch_angle=config.get('field_fractal_branch_angle', 45),
            center=config.get('field_fractal_center', [0, 0]),
            orbit_radius=config.get('field_fractal_orbit_radius', 0),
            phase=config.get('field_fractal_phase', 0),
            zoom=config.get('field_fractal_zoom', 1),
            rotation=config.get('field_fractal_rotation', 0),
        )
    elif kind in VOLUME_FRACTALS:
        x, y = projected_volume_coordinates(
            u, v, center=config.get('field_fractal_center', [0, 0]),
            orbit_radius=config.get('field_fractal_orbit_radius', 0), phase=config.get('field_fractal_phase', 0),
            zoom=config.get('field_fractal_zoom', 1), rotation=config.get('field_fractal_rotation', 0),
        )
        value = sample_ca(ca, x, y)
    elif kind in AUTOMATA:
        value = sample_ca(ca, u, v)
    elif kind in ROOT_BASIN_FAMILIES:
        value = newton_fractal_field(
            u, v,
            center=config.get('field_newton_center', [0, 0]),
            phase=config.get('field_newton_phase', 0),
            zoom=config.get('field_newton_zoom', 1),
            rotation=config.get('field_newton_rotation', 0),
            iterations=config.get('field_newton_iterations', 48),
            degree=config.get('field_newton_degree', 3),
            tolerance=config.get('field_newton_tolerance', 1e-6),
            relaxation=config.get('field_newton_relaxation', 1), method=kind,
            trap=configured_trap(config),
        )
    elif kind in {'linear', 'radial', 'angular'}:
        coordinate = (u + .5 if kind == 'linear' else np.hypot(u, v) if kind == 'radial'
                      else np.arctan2(v, u) / (2 * math.pi) + .5)
        value = _repeat(coordinate + phase, config.get('field_repeat', 'clamp'))
    elif kind in {'stripes', 'rings', 'checker'}:
        duty, softness = config.get('field_duty', .5), config.get('field_softness', .1)
        value = _band((np.hypot(u, v) if kind == 'rings' else u) + phase, duty, softness)
        if kind == 'checker':
            other = _band(v + phase, duty, softness)
            value = value * (1 - other) + other * (1 - value)
    elif kind == 'cellular':
        x, y = u + phase, v + phase * .61803398875
        ix, iy = np.floor(x), np.floor(y)
        nearest = np.full_like(u, np.inf)
        jitter = .25 * config.get('field_jitter', 1)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                a, b = ix + dx, iy + dy
                fx = a + .5 + jitter * _noise(a, b, seed)
                fy = b + .5 + jitter * _noise(a, b, seed + 101)
                nearest = np.minimum(nearest, (x - fx)**2 + (y - fy)**2)
        # Features stay in the central half-cell: the 3x3 search is sufficient.
        value = np.clip(np.sqrt(nearest) / math.sqrt(2), 0, 1)
    else:
        count = 1 if kind == 'noise' else config.get('field_octaves', 3)
        frequency, weight, total = 1.0, 1.0, 0.0
        value = np.zeros_like(u)
        for octave in range(count):
            n = _noise(u * frequency + phase, v * frequency + phase * .61803398875, seed + octave * 17)
            value += weight * (1 - np.abs(n) if kind == 'ridged' else (n + 1) * .5)
            total += weight
            frequency *= config.get('field_lacunarity', 2)
            weight *= config.get('field_persistence', .5)
        value /= total
    value = np.clip((value - .5) * config.get('field_contrast', 1) + .5 + config.get('field_bias', 0), 0, 1)
    value = value ** config.get('field_gamma', 1)
    return 1 - value if config.get('field_invert', False) else value


def _transform(x, y, size, config):
    sx, sy = config.get('field_scale', [64, 64])
    cx, cy = config.get('field_center', [.5, .5])
    ox, oy = config.get('field_offset', [0, 0])
    angle = math.radians(config.get('field_angle', 0))
    c, s = math.cos(angle), math.sin(angle)
    # Scale first so rotation preserves the radial distance even for unequal axes.
    dx, dy = (x + .5 - cx * size[0] - ox) / sx, (y + .5 - cy * size[1] - oy) / sy
    return c * dx + s * dy, -s * dx + c * dy


def _vector(u, v, config, ca=None):
    import numpy as np
    gain = config.get('field_vector_gain', 1)
    if gain == 0:
        return np.zeros_like(u), np.zeros_like(v)
    mode = config.get('field_vector', 'curl')
    if mode == 'independent':
        second = {**config, 'field_seed': config.get('field_seed', 0) + 101}
        du, dv = (.27, -.19) if ca is not None else (31.7, -19.3)
        a, b = 2 * _scalar(u, v, config, ca) - 1, 2 * _scalar(u + du, v + dv, second, ca) - 1
    else:
        h = config.get('field_derivative_step', 1)
        sx, sy = config.get('field_scale', [64, 64])
        angle = math.radians(config.get('field_angle', 0))
        c, s = math.cos(angle), math.sin(angle)
        du, dv = h * c / sx, -h * s / sx
        a = (_scalar(u + du, v + dv, config, ca) - _scalar(u - du, v - dv, config, ca)) / (2 * h)
        du, dv = h * s / sy, h * c / sy
        b = (_scalar(u + du, v + dv, config, ca) - _scalar(u - du, v - dv, config, ca)) / (2 * h)
        if mode == 'curl':
            a, b = b, -a
    return np.clip(a * gain, -1, 1), np.clip(b * gain, -1, 1)


def field_work_units(size, config):
    """Conservative weighted scalar samples, not a promised time/RAM estimate."""
    kind = config.get('field_type', 'noise')
    per_sample = (config.get('field_julia_iterations', 96) if kind == 'julia' else
                  6 * config.get('field_fractal_iterations', 96) if kind in MAGNET_FAMILIES else
                  2 * config.get('field_fractal_iterations', 96) if kind in (PHOENIX_FAMILIES | SPIDER_FAMILIES) else
                  config.get('field_fractal_iterations', 96) if kind in ESCAPE_FRACTAL_FAMILIES else
                  3 * config.get('field_newton_iterations', 48) if kind == 'halley' else
                  2 * config.get('field_newton_iterations', 48) if kind == 'newton' else
                  12 if kind in DRAWN_FAMILIES else
                  3 * config.get('field_fractal_depth', 6) if kind in GEOMETRIC_FRACTAL_FAMILIES else
                  72 if kind == 'cellular' else
                  16 if kind == 'lava_lamp' else
                  4 * config.get('field_octaves', 3) if kind in {'fbm', 'ridged'} else
                  4 if kind == 'noise' else 1)
    trap_shape = config.get('field_trap_shape', 'none')
    if kind in TRAP_FAMILIES and trap_shape != 'none' and config.get('field_trap_mix', 1):
        count = (config.get('field_julia_iterations', 96) if kind == 'julia'
                 else config.get('field_newton_iterations', 48) if kind in ROOT_BASIN_FAMILIES
                 else config.get('field_fractal_iterations', 96))
        per_sample += orbit_step_cost(trap_shape) * count
    evaluations = 1
    if config.get('field_output') == 'vector':
        evaluations = 2 if config.get('field_vector', 'curl') == 'independent' else 4
    simulation = ca_work_units(config) if kind in AUTOMATA else 0
    if kind in DRAWN_FAMILIES:
        # Include the one logical raster and a conservative construction allowance.
        depth = config.get('field_fractal_depth', 6)
        work = {'barnsley_fern': 1 << (depth + 8), 'dragon_curve': 1 << depth, 'koch_snowflake': 3 * 4**depth,
                'levy_c': (1 << depth) + 1, 'hilbert_curve': depth * 4**depth,
                'pythagoras_tree': 8 * (1 << depth), 'h_tree': 2 * 4**depth,
                'sierpinski_pentagon': 5 * 5**depth, 'hexaflake': 6 * 7**depth}
        if kind in ORBIT_FAMILIES:
            work[kind] = 2 * (1 << (depth + 9)) * (16 + 8 * depth)
        simulation += config.get('field_fractal_raster_size', 512)**2 + 8 * work[kind]
    rotation = config.get('field_volume_azimuth', 0) or config.get('field_volume_elevation', 0)
    if AUTOMATA.get(kind) == 3:
        shape = config.get('field_ca_depth', 24), config.get('field_ca_height', 64), config.get('field_ca_width', 64)
        if config.get('field_ca_view') == 'slice':
            simulation += section_work_units(shape, config)
        if rotation:
            simulation += 40 * math.prod(shape)
    if kind in VOLUME_FRACTALS:
        edge = config.get('field_volume_size', 48)
        samples = edge**3
        cost = (12 * config.get('field_volume_detail', 3) if kind in RECURSIVE_VOLUMES else
                24 * config.get('field_volume_lattice_octaves', 1) if kind in LATTICE_VOLUMES else
                24 * config.get('field_volume_iterations', 16))
        simulation += samples * (cost + (43 if rotation else 3))
        if config.get('field_volume_view') == 'slice':
            simulation += section_work_units((edge,) * 3, config)
        per_sample = 10
    return simulation + size[0] * size[1] * per_sample * evaluations


def render_procedural_field(reference, config, *, original_alpha=None, tile_rows=TILE_ROWS):
    """Produce a new same-canvas surface; graph applies output opacity once.

    grayscale: scalar RGB, coverage alpha. alpha: white RGB, scalar*coverage
    alpha. color: shared premultiplied palette interpolation. vector: signed RG
    with exact byte-128 neutral. Coverage is opaque/current/original explicitly.
    """
    import numpy as np

    validate_field(config, 1)
    if (not isinstance(reference, Image.Image) or reference.mode != 'RGBA' or min(reference.size) < 1
            or max(reference.size) > MAX_DIMENSION or reference.width * reference.height > MAX_PIXELS):
        raise ValueError('procedural_field needs a nonempty RGBA reference within its canvas budget')
    if original_alpha is not None and (not isinstance(original_alpha, Image.Image)
            or original_alpha.mode != 'L' or original_alpha.size != reference.size):
        raise ValueError('original alpha must be a same-sized L image')
    if type(tile_rows) is not int or not 1 <= tile_rows <= 256:
        raise ValueError('tile_rows must be 1..256')
    if field_work_units(reference.size, config) > MAX_WORK_UNITS:
        raise ValueError('procedural_field exceeds its deterministic work budget')
    ca = None
    if config.get('field_type') in AUTOMATA:
        ca = ca_surface(config)
        if 'field_scale' not in config:
            config = {**config, 'field_scale': reference.size}
    elif config.get('field_type') in VOLUME_FRACTALS:
        ca = prepared_voxel_field(config)
        if 'field_scale' not in config:
            config = {**config, 'field_scale': [min(reference.size)] * 2}
    mode = config.get('field_output', 'grayscale')
    alpha_source = config.get('field_alpha_source', 'opaque')
    coverage = (None if alpha_source == 'opaque' else
                original_alpha if alpha_source == 'original' and original_alpha is not None else
                reference.getchannel('A'))
    lava = config.get('field_type') == 'lava_lamp'
    if lava and 'field_scale' not in config:
        # The entire mask determines the vessel, never the current tile.
        bounds = coverage.getbbox() if coverage is not None else (0, 0, *reference.size)
        if bounds is None:
            return Image.new('RGBA', reference.size)
        left, top, right, bottom = bounds
        config = {**config, 'field_scale': [right-left, bottom-top]}
        config.setdefault('field_center', [(left+right)/(2*reference.width), (top+bottom)/(2*reference.height)])
    paint_config = _palette_config(config)
    lut = _gradient_lut(paint_config) if mode == 'color' else None
    result = Image.new('RGBA', reference.size)
    tile_rows = min(tile_rows, max(1, MAX_TILE_PIXELS // reference.width))
    for top in range(0, reference.height, tile_rows):
        bottom = min(top + tile_rows, reference.height)
        y, x = np.indices((bottom - top, reference.width), dtype=np.float64)
        y += top
        u, v = _transform(x, y, reference.size, config)
        alpha = (np.ones_like(u) if coverage is None else
                 np.asarray(coverage.crop((0, top, reference.width, bottom)), dtype=np.float64) / 255)
        if mode == 'vector':
            a, b = _vector(u, v, config, ca)
            def encode(q):
                return (128 + q * np.where(q >= 0, 127, 128)) / 255
            rgb = np.stack([encode(a), encode(b), np.full_like(a, 128 / 255)], axis=-1)
        else:
            value = _scalar(u, v, config, ca)
            if mode == 'color':
                rgb, paint_alpha = _gradient_paint(value, np.zeros_like(value), (0, 0, 1, 1), paint_config, lut)
                alpha *= paint_alpha
            elif mode == 'alpha':
                rgb = np.ones((*u.shape, 3), dtype=np.float64)
                alpha *= value
            else:
                rgb = np.repeat(value[..., None], 3, axis=-1)
        if lava and mode in {'color', 'grayscale'}:
            rgb = rgb * config.get('field_lava_intensity', 1)
        rgba = np.uint8(np.rint(np.clip(np.concatenate([rgb, alpha[..., None]], axis=-1), 0, 1) * 255))
        rgba[rgba[..., 3] == 0, :3] = 0
        result.paste(Image.fromarray(rgba), (0, top))
    return result
