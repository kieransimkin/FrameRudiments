"""Shared reference pixels for experimental backend qualification."""
from PIL import Image

SIZE = (19, 11)
PROGRESS = (0, .25, .5, .75, 1)
DIRECTIONS = ('right', 'left', 'down', 'up')
PROFILES = ('dissolve', 'wipe', 'radial')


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
    if profile != 'wipe':
        raise ValueError('GPU fixture profile must be dissolve, wipe or radial')
    return tuple(dict(transition_style='wipe', direction=d, progress=p, feather=f) for d, p, f in (
        ('right', 0, .18),
        *((direction, .37, 0) for direction in DIRECTIONS),
        *((direction, .63, .23) for direction in DIRECTIONS),
        ('up', 1, .18),
    ))


def wire_parameters(config):
    """Codes 0..3 select a wipe direction; 4 is uniform; 5 is radial."""
    style = config['transition_style']
    code = DIRECTIONS.index(config['direction']) if style == 'wipe' else {'dissolve': 4, 'radial': 5}[style]
    return config['progress'], code, config.get('feather', 0), *config.get('center', (.5, .5))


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