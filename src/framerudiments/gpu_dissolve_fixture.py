"""Shared reference pixels for experimental backend qualification."""
from PIL import Image

SIZE = (19, 11)
PROGRESS = (0, .25, .5, .75, 1)
DIRECTIONS = ('right', 'left', 'down', 'up')
PROFILES = ('dissolve', 'wipe')


def configs(profile):
    """Return the fixed, shared case order used by both native qualifiers."""
    if profile == 'dissolve':
        return tuple(dict(transition_style='dissolve', progress=p) for p in PROGRESS)
    if profile != 'wipe':
        raise ValueError('GPU fixture profile must be dissolve or wipe')
    return tuple(dict(transition_style='wipe', direction=d, progress=p, feather=f) for d, p, f in (
        ('right', 0, .18),
        *((direction, .37, 0) for direction in DIRECTIONS),
        *((direction, .63, .23) for direction in DIRECTIONS),
        ('up', 1, .18),
    ))


def wire_parameters(config):
    """Codes 0..3 select the wipe direction; code 4 is spatially uniform."""
    direction = DIRECTIONS.index(config['direction']) if config['transition_style'] == 'wipe' else 4
    return config['progress'], direction, config.get('feather', 0)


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