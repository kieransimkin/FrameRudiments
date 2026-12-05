"""Seeded cutout shards with analytic source-time gravity; no simulation state."""
from functools import lru_cache
import math
import random

from PIL import Image, ImageChops, ImageDraw

SHARD_DEFAULTS = {
    'shard_columns': 16, 'shard_rows': 3, 'shard_seed': 41,
    'shard_duration': .55, 'shard_gravity': 10.0,
    'shard_scatter': .22, 'shard_spin': 180.0,
}
SHARD_FIELDS = frozenset(SHARD_DEFAULTS)
SHARD_CONTROL_RANGES = {
    'shard_duration': (.05, 4), 'shard_gravity': (0, 40),
    'shard_scatter': (0, 4), 'shard_spin': (0, 1440),
}
MAX_PIXELS = 33_177_600
MAX_TILE_PIXELS = 4_194_304
MAX_CACHED_PIXELS = 1_048_576


def validate_layer_transition(config):
    allowed = SHARD_FIELDS | {'id', 'type', 'inputs', 'progress', 'opacity', 'mode', 'timing', 'transition_style'}
    if not isinstance(config, dict) or set(config) - allowed:
        raise ValueError('unknown layer_transition property')
    if config.get('transition_style', 'shatter') != 'shatter':
        raise ValueError('layer_transition supports shatter')
    limits = {'progress': (0, 1), 'shard_columns': (2, 64), 'shard_rows': (1, 64),
              'shard_seed': (0, 2**32-1), **SHARD_CONTROL_RANGES}
    for name, (low, high) in limits.items():
        value = config.get(name, SHARD_DEFAULTS.get(name, 0))
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f'{name} must be finite in [{low}, {high}]')
        if name in {'shard_columns', 'shard_rows', 'shard_seed'} and type(value) is not int:
            raise ValueError(f'{name} must be an integer')
    if config.get('shard_columns', 16) * config.get('shard_rows', 3) > 256:
        raise ValueError('shatter allows at most 512 triangular shards')


def _partition(width, height, columns, rows, seed):
    """One integer label per texel: shared edges never duplicate source alpha."""
    import numpy as np

    columns, rows = min(columns, width), min(rows, height)
    if math.ceil(width / columns) * math.ceil(height / rows) > MAX_TILE_PIXELS:
        raise ValueError('shatter tile exceeds pixel budget; increase the grid density')
    rng = random.Random(seed)
    points = []
    for y in range(rows + 1):
        line = []
        for x in range(columns + 1):
            px = x * (width - 1) / columns
            py = y * (height - 1) / rows
            if 0 < x < columns:
                px += rng.uniform(-.22, .22) * width / columns
            if 0 < y < rows:
                py += rng.uniform(-.22, .22) * height / rows
            line.append((round(px), round(py)))
        points.append(line)
    labels = Image.new('I', (width, height))
    draw = ImageDraw.Draw(labels)
    polygons = []
    ordinal = 0
    for y in range(rows):
        for x in range(columns):
            a, b, c, d = points[y][x], points[y][x+1], points[y+1][x+1], points[y+1][x]
            triangles = ((a, b, c), (a, c, d)) if rng.random() < .5 else ((a, b, d), (b, c, d))
            for triangle in triangles:
                ordinal += 1
                draw.polygon(triangle, fill=ordinal)
                polygons.append((ordinal, triangle))
    pieces = []
    for ordinal, triangle in polygons:
        left, right = min(p[0] for p in triangle), max(p[0] for p in triangle)+1
        top, bottom = min(p[1] for p in triangle), max(p[1] for p in triangle)+1
        bounds = (left, top, right, bottom)
        if (right-left) * (bottom-top) > MAX_TILE_PIXELS:
            raise ValueError('shatter tile exceeds pixel budget; increase the grid density')
        selected = np.asarray(labels.crop(bounds)) == ordinal
        if selected.any():
            mask = Image.fromarray(selected.astype('uint8')*255)
            pieces.append((bounds, mask, ordinal))
    return tuple(pieces)


@lru_cache(maxsize=8)
def _small_partition(width, height, columns, rows, seed):
    return _partition(width, height, columns, rows, seed)


def shard_transform(config, ordinal, centre, canvas, progress):
    """Rigid transform in pixels/degrees; gravity is canvas-heights/second²."""
    rng = random.Random((config.get('shard_seed', 41) << 12) ^ ordinal)
    t = progress * config.get('shard_duration', .55)
    spread = config.get('shard_scatter', .22)
    vx = ((centre[0] / canvas[0] - .5) * 1.6 + rng.uniform(-.65, .65)) * spread * canvas[0]
    vy = rng.uniform(-.3, .25) * spread * canvas[1]
    spin = rng.uniform(-1, 1) * config.get('shard_spin', 180)
    return vx*t, vy*t + .5*config.get('shard_gravity', 10)*canvas[1]*t*t, spin*t


def render_layer_transition(image, config):
    """Return a new RGBA layer; progress 0 is exact input, 1 is fully clear.

    Blank pixels and glyph counters remain transparent. Each input texel belongs
    to exactly one jittered triangular piece. Progress is supplied by the native
    clock/control resolver, so seeks and chunk replay need no previous frames.
    """
    validate_layer_transition(config)
    if image.mode != 'RGBA' or image.width * image.height > MAX_PIXELS:
        raise ValueError('shatter requires bounded RGBA input (at most 33,177,600 pixels)')
    progress = config.get('progress', 0)
    if progress == 0:
        return image.copy()
    result = Image.new('RGBA', image.size)
    bounds = image.getchannel('A').getbbox()
    if progress == 1 or bounds is None:
        return result
    original = image.crop(bounds)
    columns = config.get('shard_columns', 16)
    rows = config.get('shard_rows', 3)
    seed = config.get('shard_seed', 41)
    partition = _small_partition if original.width * original.height <= MAX_CACHED_PIXELS else _partition
    pieces = partition(original.width, original.height, columns, rows, seed)
    fade = min(1, (1-progress)/.2)
    for tile_bounds, mask, ordinal in pieces:
        tile = original.crop(tile_bounds)
        alpha = ImageChops.multiply(tile.getchannel('A'), mask)
        if not alpha.getbbox():
            continue
        if fade < 1:
            alpha = alpha.point(lambda value: round(value*fade))
        tile.putalpha(alpha)
        centre = (bounds[0] + (tile_bounds[0]+tile_bounds[2])/2,
                  bounds[1] + (tile_bounds[1]+tile_bounds[3])/2)
        dx, dy, angle = shard_transform(config, ordinal, centre, image.size, progress)
        rotated = (tile if abs(angle) < 1e-12 else
                   tile.convert('RGBa').rotate(angle, resample=Image.Resampling.BICUBIC, expand=True).convert('RGBA'))
        x, y = round(centre[0]+dx-rotated.width/2), round(centre[1]+dy-rotated.height/2)
        left, top = max(0, x), max(0, y)
        right, bottom = min(image.width, x+rotated.width), min(image.height, y+rotated.height)
        if right > left and bottom > top:
            clipped = rotated.crop((left-x, top-y, right-x, bottom-y))
            result.alpha_composite(clipped, (left, top))
    return result
