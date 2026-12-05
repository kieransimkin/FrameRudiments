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
TEAR_DEFAULTS = {
    'tear_axis': 'vertical', 'tear_position': .5, 'tear_jaggedness': .035,
    'tear_segments': 32, 'tear_seed': 41, 'tear_duration': .65,
    'tear_gravity': 9., 'tear_separation': .26, 'tear_spin': 60.,
    'tear_open_fraction': .18,
}
TEAR_FIELDS = frozenset(TEAR_DEFAULTS)
LAYER_TRANSITION_FIELDS = SHARD_FIELDS | TEAR_FIELDS
TEAR_CONTROL_RANGES = {
    'tear_duration': (.05, 4), 'tear_gravity': (0, 40),
    'tear_separation': (0, 4), 'tear_spin': (0, 1440), 'tear_open_fraction': (.05, .5),
}


def layer_transition_control_ranges(config):
    return dict(TEAR_CONTROL_RANGES if config.get('transition_style', 'shatter') == 'tear'
                else SHARD_CONTROL_RANGES)
MAX_PIXELS = 33_177_600
MAX_TILE_PIXELS = 4_194_304
MAX_CACHED_PIXELS = 1_048_576


def validate_layer_transition(config):
    style = config.get('transition_style', 'shatter') if isinstance(config, dict) else None
    if not isinstance(style, str) or style not in {'shatter', 'tear'}:
        raise ValueError('layer_transition supports shatter or tear')
    allowed = (SHARD_FIELDS if style == 'shatter' else TEAR_FIELDS) | {'id', 'type', 'inputs', 'progress', 'opacity', 'mode', 'timing', 'transition_style'}
    if not isinstance(config, dict) or set(config) - allowed:
        raise ValueError('unknown layer_transition property')
    if style == 'tear':
        _validate_tear(config)
        return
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


def _validate_tear(config):
    axis = config.get('tear_axis', 'vertical')
    if not isinstance(axis, str) or axis not in {'vertical', 'horizontal'}:
        raise ValueError('tear_axis must be vertical or horizontal')
    limits = {'progress': (0, 1), 'tear_position': (.15, .85), 'tear_jaggedness': (0, .12),
              'tear_segments': (4, 128), 'tear_seed': (0, 2**32-1), **TEAR_CONTROL_RANGES}
    for name, (low, high) in limits.items():
        value = config.get(name, TEAR_DEFAULTS.get(name, 0))
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f'{name} must be finite in [{low}, {high}]')
        if name in {'tear_seed', 'tear_segments'} and type(value) is not int:
            raise ValueError(f'{name} must be an integer')


def _tear_partition(width, height, axis, position, jaggedness, segments, seed):
    """Complementary masks share a seeded, irregular seam; no duplicate alpha."""
    import numpy as np

    if width * height > 16_777_216 or min(width, height) < 2:
        raise ValueError('tear foreground must be at least 2x2 and at most 16,777,216 pixels')
    along, across = (height, width) if axis == 'vertical' else (width, height)
    rng = random.Random(seed)
    count = min(segments, along-1)
    knots = np.linspace(0, along-1, count+1)
    cuts = [max(1, min(across-1, round((position+rng.uniform(-jaggedness, jaggedness))*across))) for _ in knots]
    seam = np.rint(np.interp(np.arange(along), knots, cuts)).astype('int32')
    selected = np.arange(across)[None, :] < seam[:, None]
    if axis == 'horizontal':
        selected = selected.T
    first = Image.fromarray(selected.astype('uint8')*255)
    second = ImageChops.invert(first)
    return (first, second), tuple(int(value) for value in seam)


@lru_cache(maxsize=8)
def _small_tear_partition(width, height, axis, position, jaggedness, segments, seed):
    return _tear_partition(width, height, axis, position, jaggedness, segments, seed)


def tear_transform(config, ordinal, canvas, progress):
    """Two rigid halves separate after the rip; displacement uses source seconds."""
    t = max(0., progress-config.get('tear_open_fraction', .18))*config.get('tear_duration', .65)
    side = -1 if ordinal == 0 else 1
    gravity = .5*config.get('tear_gravity', 9.)*canvas[1]*t*t
    speed = side*config.get('tear_separation', .26)*t
    dx, dy = ((speed*canvas[0], gravity) if config.get('tear_axis', 'vertical') == 'vertical'
              else (0., gravity+speed*canvas[1]))
    return dx, dy, side*config.get('tear_spin', 60.)*t


def _composite_rigid(result, tile, centre, transform):
    dx, dy, angle = transform
    radians = math.radians(angle)
    rotated_width = math.ceil(abs(math.cos(radians))*tile.width+abs(math.sin(radians))*tile.height)+2
    rotated_height = math.ceil(abs(math.sin(radians))*tile.width+abs(math.cos(radians))*tile.height)+2
    if abs(angle) >= 1e-12 and rotated_width*rotated_height > MAX_PIXELS:
        raise ValueError('tear rotated half exceeds pixel budget')
    rotated = (tile if abs(angle) < 1e-12 else
               tile.convert('RGBa').rotate(angle, resample=Image.Resampling.BICUBIC, expand=True).convert('RGBA'))
    x, y = round(centre[0]+dx-rotated.width/2), round(centre[1]+dy-rotated.height/2)
    left, top = max(0, x), max(0, y)
    right, bottom = min(result.width, x+rotated.width), min(result.height, y+rotated.height)
    if right > left and bottom > top:
        result.alpha_composite(rotated.crop((left-x, top-y, right-x, bottom-y)), (left, top))


def _render_tear(image, config, progress, bounds):
    original = image.crop(bounds)
    partition = _small_tear_partition if original.width*original.height <= MAX_CACHED_PIXELS else _tear_partition
    axis = config.get('tear_axis', 'vertical')
    masks, seam = partition(original.width, original.height, axis,
        config.get('tear_position', .5), config.get('tear_jaggedness', .035),
        config.get('tear_segments', 32), config.get('tear_seed', 41))
    opening = config.get('tear_open_fraction', .18)
    result = Image.new('RGBA', image.size)
    if progress < opening:
        # A growing transparent crack follows the same seam before pieces fall.
        tile = original.copy()
        alpha = tile.getchannel('A')
        count = max(1, round(len(seam)*progress/opening))
        path = [(cut, index) if axis == 'vertical' else (index, cut)
                for index, cut in enumerate(seam[:count])]
        if len(path) > 1:
            ImageDraw.Draw(alpha).line(path, fill=0, width=max(1, round(min(original.size)*.012)))
        tile.putalpha(alpha)
        result.alpha_composite(tile, bounds[:2])
        return result
    fade = min(1., (1-progress)/.12)
    for ordinal, mask in enumerate(masks):
        tile = original.copy()
        alpha = ImageChops.multiply(tile.getchannel('A'), mask)
        # Keep the opened crack visible at the exact change from ripping to
        # falling, even when displacement rounds to zero on a small canvas.
        path = [(cut, index) if axis == 'vertical' else (index, cut)
                for index, cut in enumerate(seam)]
        ImageDraw.Draw(alpha).line(path, fill=0, width=max(1, round(min(original.size)*.012)))
        piece_bounds = alpha.getbbox()
        if piece_bounds is None:
            continue
        if fade < 1:
            alpha = alpha.point(lambda value: round(value*fade))
        tile.putalpha(alpha)
        tile = tile.crop(piece_bounds)
        centre = (bounds[0]+(piece_bounds[0]+piece_bounds[2])/2,
                  bounds[1]+(piece_bounds[1]+piece_bounds[3])/2)
        _composite_rigid(result, tile, centre, tear_transform(config, ordinal, image.size, progress))
    return result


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

    Blank pixels and glyph counters remain transparent. Shatter uses jittered
    triangles; tear opens a jagged seam before two halves fall. Progress is
    supplied by the native clock/control resolver, so replay needs no history.
    """
    validate_layer_transition(config)
    if image.mode != 'RGBA' or image.width * image.height > MAX_PIXELS or max(image.size) > 16384:
        raise ValueError('layer_transition requires bounded RGBA input (at most 33,177,600 pixels, 16,384 per side)')
    progress = config.get('progress', 0)
    if progress == 0:
        return image.copy()
    result = Image.new('RGBA', image.size)
    bounds = image.getchannel('A').getbbox()
    if progress == 1 or bounds is None:
        return result
    if config.get('transition_style') == 'tear':
        return _render_tear(image, config, progress, bounds)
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
