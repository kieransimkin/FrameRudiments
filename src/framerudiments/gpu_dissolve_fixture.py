"""Shared reference pixels for experimental backend qualification."""
from PIL import Image

from .effect_graph_mattes import MAX_KEY_COLOURS

SIZE = (19, 11)
GPU_PARAMETER_BYTES = 80
# The two u32 padding words align the shader's two vec4 key groups.
VULKAN_CASE_FORMAT = '<fIffffIf8x8I'
PROGRESS = (0, .25, .5, .75, 1)
DIRECTIONS = ('right', 'left', 'down', 'up')
PROFILES = ('dissolve', 'wipe', 'radial', 'zoom')


def configs(profile):
    """Return the fixed, shared case order used by both native qualifiers."""
    if profile == 'dissolve':
        return tuple(dict(transition_style='dissolve', progress=p) for p in PROGRESS)
    if profile == 'radial':
        return tuple(dict(transition_style='radial', progress=p, feather=f, center=center) for p, f, center in (
            (0, .18, [.27, .72]),
            (.32, 0, [.5, .5]),
            (.44, .22, [.5, .5]),
            (.40, 0, [.27, .72]),
            (.54, .19, [.27, .72]),
            (.47, .23, [0, 1]),
            (1, .18, [1, 0]),
        ))
    if profile == 'zoom':
        return tuple(dict(transition_style='zoom', progress=p, feather=f, center=center,
                          direction=direction, strength=strength, zoom=zoom)
                     for p, f, center, direction, strength, zoom in (
                         (0, 0, [.5, .5], 'right', .75, 1),
                         (.28, 0, [.5, .5], 'right', .75, 1),
                         (.43, .22, [.23, .81], 'right', 1, 4),
                         (.65, .11, [0, 1], 'up', .77, 2.7),
                         (.73, .08, [1, 0], 'left', 0, 4),
                         (1, .15, [.23, .81], 'down', 1, 4),
                     ))
    if profile != 'wipe':
        raise ValueError('GPU fixture profile must be dissolve, wipe, radial or zoom')
    return tuple(dict(transition_style='wipe', direction=d, progress=p, feather=f) for d, p, f in (
        ('right', 0, .18),
        *((direction, .37, 0) for direction in DIRECTIONS),
        *((direction, .63, .23) for direction in DIRECTIONS),
        ('up', 1, .18),
    ))


def wire_parameters(config):
    """Codes 0–7 are two-source; 8–11 are alpha/luma, 12/13 RGB and 14/15 OKLab."""
    from .effect_graph_transition_geometry import GEOMETRY_DEFAULTS

    style = config['transition_style']
    progress = config['progress']
    feather = config.get('feather', 0)
    if style == 'matte':
        channel = config.get('matte_channel', 'alpha')
        inverted = int(config.get('invert', False))
        if channel == 'chroma':
            code = (14 if config.get('key_space') == 'oklab' else 12) + inverted
        else:
            code = 8 + int(channel == 'luminance') + 2 * inverted
        # Form the cutoff before the float32 wire conversion, as the CPU does.
        cutoff = config.get('threshold', .5) + .5 - progress
        # Reuse the otherwise unused Y slot of a matte case for the exponent.
        gamma = config.get('mask_gamma', 1)
        if channel == 'chroma':
            colours = config.get('key_colors', [])
            if 'key_color' in config or not colours:
                colours = [config.get('key_color', '#00ff00'), *colours]
            keys = [int(colour[1:], 16) for colour in colours]
            if len(keys) > MAX_KEY_COLOURS:
                raise ValueError('Too many offline chroma colours')
            return (progress, code, feather, cutoff, gamma, config.get('tolerance', .1), len(keys),
                    config.get('softness', .1), *keys, *([0] * (MAX_KEY_COLOURS - len(keys))))
        return progress, code, feather, cutoff, gamma, 0, 0, 0, *((0,) * MAX_KEY_COLOURS)
    if style == 'zoom':
        code = 7 if config.get('direction') in ('left', 'up') else 6
        amount = config.get('strength', GEOMETRY_DEFAULTS['strength']) * config.get('zoom', GEOMETRY_DEFAULTS['zoom'])
    else:
        code = DIRECTIONS.index(config['direction']) if style == 'wipe' else {'dissolve': 4, 'radial': 5}[style]
        amount = 0
    return progress, code, feather, *config.get('center', (.5, .5)), amount, 0, 0, *((0,) * MAX_KEY_COLOURS)


def sources():
    width, height = SIZE
    pixels = [[], []]
    for y in range(height):
        for x in range(width):
            pixels[0].append(((x * 41 + y * 3) % 256, (y * 43 + x) % 256, 239, [0, 64, 192, 255][x % 4]))
            pixels[1].append((18, (x * 29 + y) % 256, (y * 31 + x * 2) % 256, [0, 255, 128, 255][y % 4]))
    images = tuple(Image.new('RGBA', SIZE) for _ in pixels)
    for image, values in zip(images, pixels, strict=True):
        image.putdata(values)
    return images


def max_difference(a, b):
    return max(abs(x - y) for x, y in zip(a, b, strict=True))