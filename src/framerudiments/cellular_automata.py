"""Bounded, deterministic cellular automata for procedural fields."""
from __future__ import annotations

from functools import lru_cache
from itertools import product


AUTOMATA = {
    "ca_elementary": 1,
    "ca_totalistic": 1,
    "ca_reversible": 1,
    "ca_life": 2,
    "ca_highlife": 2,
    "ca_seeds": 2,
    "ca_brians_brain": 2,
    "ca_cyclic": 2,
    "ca_wireworld": 2,
    "ca_excitable": 2,
    "ca_life_3d": 3,
    "ca_excitable_3d": 3,
    "ca_generations_3d": 3,
    "ca_crystal_3d": 3,
}
_DEFAULT_RULES = {
    "ca_life": ((3,), (2, 3)),
    "ca_highlife": ((3, 6), (2, 3)),
    "ca_seeds": ((2,), ()),
    "ca_life_3d": ((5,), (4, 5)),
    "ca_generations_3d": ((5,), (4, 5)),
    "ca_crystal_3d": ((4,), (3, 4, 5)),
}
LIFE_LIKE = frozenset(_DEFAULT_RULES)
EXCITABLE = frozenset({"ca_excitable", "ca_excitable_3d"})
VARIABLE_STATES = EXCITABLE | {"ca_cyclic", "ca_generations_3d"}


def _offsets(ndim, neighborhood="moore"):
    return tuple(offset for offset in product((-1, 0, 1), repeat=ndim)
                 if any(offset) and (neighborhood == "moore" or sum(map(abs, offset)) == 1))


def _shift(grid, offset, wrap):
    import numpy as np

    # Read from neighbor index i+offset, never from the array being updated.
    result = np.roll(grid, tuple(-x for x in offset), axis=tuple(range(grid.ndim)))
    if not wrap:
        for axis, amount in enumerate(offset):
            if amount:
                where = [slice(None)] * grid.ndim
                where[axis] = -1 if amount > 0 else 0
                result[tuple(where)] = 0
    return result


def elementary_step(row, rule, wrap):
    import numpy as np

    index = (_shift(row, (-1,), wrap) << 2) | (row << 1) | _shift(row, (1,), wrap)
    return np.asarray([(rule >> n) & 1 for n in range(8)], dtype=np.uint8)[index]


def totalistic_step(row, rule, wrap):
    """Three-state radius-one rule: base-three digit s determines sum s."""
    import numpy as np

    totals = _shift(row, (-1,), wrap) + row + _shift(row, (1,), wrap)
    table = np.asarray([(rule // 3**n) % 3 for n in range(7)], dtype=np.uint8)
    return table[totals]


def reversible_step(previous, current, rule, wrap):
    """Second-order reversible rule with a fixed-order XOR of the previous row."""
    return elementary_step(current, rule, wrap) ^ previous


def _neighbor_count(grid, offsets, wrap, target=None):
    import numpy as np

    result = np.zeros_like(grid, dtype=np.uint8)
    for offset in offsets:
        neighbor = _shift(grid, offset, wrap)
        if target is None:
            result += neighbor
        else:
            same = neighbor == target
            if not wrap:
                for axis, amount in enumerate(offset):
                    if amount:
                        where = [slice(None)] * grid.ndim
                        where[axis] = -1 if amount > 0 else 0
                        same[tuple(where)] = False
            result += same
    return result


def _rule_mask(counts):
    return sum(1 << n for n in counts)


def life_step(grid, birth, survive, *, wrap=True, neighborhood="moore"):
    import numpy as np

    count = _neighbor_count(grid, _offsets(grid.ndim, neighborhood), wrap)
    masks = np.where(grid != 0, np.uint32(survive), np.uint32(birth))
    return ((masks >> count.astype(np.uint32)) & 1).astype(np.uint8)


def wireworld_step(grid, wrap, neighborhood="moore"):
    """0 empty, 1 head, 2 tail, 3 conductor."""
    import numpy as np

    heads = _neighbor_count((grid == 1).astype(np.uint8), _offsets(2, neighborhood), wrap)
    return np.where(grid == 1, 2, np.where(grid == 2, 3,
                    np.where((grid == 3) & ((heads == 1) | (heads == 2)), 1, grid))).astype(np.uint8)


def _wire_seed(shape, seed, neighborhood):
    import numpy as np

    h, w = shape
    grid = np.zeros(shape, dtype=np.uint8)
    # Two independent tracks when there is room. Chamfer Moore corners to avoid
    # short circuits; the orthogonal variant uses square corners.
    n_tracks = 2 if h >= 14 and w >= 14 else 1
    for i in range(n_tracks):
        y0, y1 = i * (h // n_tracks) + 1, (i + 1) * (h // n_tracks) - 2
        x0, x1 = 1, w - 2
        c = int(neighborhood == "moore" and min(y1 - y0, x1 - x0) >= 3)
        path = ([(y0, x) for x in range(x0 + c, x1 + 1 - c)] +
                [(y, x1) for y in range(y0 + 1, y1 + 1 - c)] +
                [(y1, x) for x in range(x1 - 1, x0 - 1 + c, -1)] +
                [(y, x0) for y in range(y1 - 1, y0, -1)])
        for point in path:
            grid[point] = 3
        head = (seed + i * len(path) // 3) % len(path)
        grid[path[head - 1]] = 2
        grid[path[head]] = 1
    return grid


def excitable_step(grid, states, threshold, *, wrap, neighborhood):
    """Greenberg–Hastings: an excited neighbor starts a refractory cycle."""
    import numpy as np

    count = _neighbor_count((grid == 1).astype(np.uint8), _offsets(grid.ndim, neighborhood), wrap)
    return np.where(grid == 0, count >= threshold, (grid + 1) % states).astype(np.uint8)


def generations_step(grid, states, birth, survive, *, wrap, neighborhood):
    """Life-like births and survivals, with refractory states after live state 1."""
    import numpy as np

    active = (grid == 1).astype(np.uint8)
    next_live = life_step(active, birth, survive, wrap=wrap, neighborhood=neighborhood)
    return np.where(grid == 0, next_live,
                    np.where((grid == 1) & (next_live != 0), 1, (grid + 1) % states)).astype(np.uint8)


def _seed(shape, mode, seed, density, states):
    import numpy as np

    grid = np.zeros(shape, dtype=np.uint8)
    middle = tuple(n // 2 for n in shape)
    if mode == "single":
        grid[middle] = 1
        return grid
    rng = np.random.Generator(np.random.PCG64(seed))
    if mode == "cluster":
        region = tuple(slice(max(0, c - n // 4), min(n, c + n // 4 + 1))
                       for c, n in zip(middle, shape))
    else:
        region = (...,)
    seeded = grid[region]
    live = rng.random(seeded.shape) < density
    if states > 2:
        seeded[:] = np.where(live, rng.integers(1, states, seeded.shape, dtype=np.uint8), 0)
    else:
        seeded[:] = live
    return grid


@lru_cache(maxsize=8)
def _simulate(kind, width, height, depth, generation, seed, seed_mode, density, wrap,
              rule, neighborhood, states, threshold, birth_mask, survival_mask, totalistic_rule):
    import numpy as np

    dimension = AUTOMATA[kind]
    shape = (width,) if dimension == 1 else (height, width) if dimension == 2 else (depth, height, width)
    stochastic_phases = EXCITABLE | {"ca_cyclic"}
    seed_states = states if kind in stochastic_phases else 3 if kind == "ca_totalistic" else 2
    grid = (_wire_seed(shape, seed, neighborhood) if kind == "ca_wireworld"
            else _seed(shape, seed_mode, seed, density, seed_states))
    if dimension == 1:
        # A scrolling history. Keep only the requested window, newest row at bottom.
        history = np.zeros((height, width), dtype=np.uint8)
        start = max(0, generation - height + 1)
        previous = np.zeros_like(grid)
        for tick in range(generation + 1):
            if tick >= start:
                history[height - 1 - (generation - tick)] = grid
            if tick < generation:
                if kind == "ca_totalistic":
                    grid = totalistic_step(grid, totalistic_rule, wrap)
                elif kind == "ca_reversible":
                    previous, grid = grid, reversible_step(previous, grid, rule, wrap)
                else:
                    grid = elementary_step(grid, rule, wrap)
        grid = history
    else:
        if kind in LIFE_LIKE:
            birth, survive = _DEFAULT_RULES[kind]
            birth_mask = _rule_mask(birth) if birth_mask == -1 else birth_mask
            survival_mask = _rule_mask(survive) if survival_mask == -1 else survival_mask
        offsets = _offsets(dimension, neighborhood)
        for _ in range(generation):
            if kind == "ca_brians_brain":
                count = _neighbor_count((grid == 1).astype(np.uint8), offsets, wrap)
                grid = np.where(grid == 1, 2, (grid == 0) & (count == 2)).astype(np.uint8)
            elif kind == "ca_wireworld":
                grid = wireworld_step(grid, wrap, neighborhood)
            elif kind in EXCITABLE:
                grid = excitable_step(grid, states, threshold, wrap=wrap, neighborhood=neighborhood)
            elif kind == "ca_generations_3d":
                grid = generations_step(grid, states, birth_mask, survival_mask,
                                        wrap=wrap, neighborhood=neighborhood)
            elif kind == "ca_cyclic":
                target = (grid + 1) % states
                count = _neighbor_count(grid, offsets, wrap, target)
                grid = np.where(count >= threshold, target, grid)
            else:
                grid = life_step(grid, birth_mask, survival_mask, wrap=wrap, neighborhood=neighborhood)
    grid.setflags(write=False)
    return grid


def ca_settings(config):
    """Resolve settings once per render; dimensions are logical cells, not image pixels."""
    kind = config["field_type"]
    dimension = AUTOMATA[kind]
    width = config.get("field_ca_width", 64)
    height = config.get("field_ca_height", 64)
    depth = config.get("field_ca_depth", 24) if dimension == 3 else 1
    seed_mode = config.get("field_ca_seed_mode", "auto")
    if seed_mode == "auto":
        seed_mode = "single" if dimension == 1 else "cluster"
    return (
        kind, width, height, depth, config.get("field_ca_generation", 48),
        config.get("field_seed", 0),
        seed_mode,
        config.get("field_ca_density", .34),
        config.get("field_ca_boundary", "fixed") == "wrap",
        config.get("field_ca_elementary_rule", 30), config.get("field_ca_neighborhood", "moore"),
        config.get("field_ca_states", 6), config.get("field_ca_threshold", 2),
        config.get("field_ca_birth_mask", -1), config.get("field_ca_survival_mask", -1),
        config.get("field_ca_totalistic_rule", 777),
    )


def validate_ca(config):
    settings = ca_settings(config)
    kind, width, height, depth, _, _, _, _, _, _, neighborhood, _, threshold, birth, survive, _ = settings
    dimension = AUTOMATA[kind]
    if width * height * depth > 524_288:
        raise ValueError("procedural cellular automaton exceeds its 524288 cell budget")
    if kind in LIFE_LIKE:
        maximum = len(_offsets(dimension, neighborhood))
        if birth >= 1 << (maximum + 1) or survive >= 1 << (maximum + 1):
            raise ValueError("cellular automaton rule mask includes impossible neighbor counts")
    if kind in (EXCITABLE | {"ca_cyclic"}) and threshold > len(_offsets(dimension, neighborhood)):
        raise ValueError("cellular automaton threshold exceeds the neighborhood size")


def ca_work_units(config):
    kind, w, h, d, generation, _, _, _, _, _, neighborhood, _, _, _, _, _ = ca_settings(config)
    dimension = AUTOMATA[kind]
    if dimension == 1:
        return w * (h + 4 * (generation + 1))
    return w * h * d * (2 + generation * (1 + len(_offsets(dimension, neighborhood))))


def ca_surface(config):
    import numpy as np

    grid = _simulate(*ca_settings(config))
    kind = config["field_type"]
    if kind == "ca_brians_brain":
        return np.array([0., 1., .36])[grid]
    if kind == "ca_wireworld":
        return np.array([0., 1., .66, .23])[grid]
    if kind == "ca_totalistic":
        return grid.astype(np.float64) / 2
    if kind == "ca_cyclic":
        return grid.astype(np.float64) / (config.get("field_ca_states", 6) - 1)
    if kind in EXCITABLE or kind == "ca_generations_3d":
        states = config.get("field_ca_states", 6)
        levels = np.r_[0., np.linspace(1., .24, states - 1)]
        grid = levels[grid]
    if grid.ndim == 2:
        return grid
    view = config.get("field_ca_view", "oblique")
    if view == "slice":
        return grid[round(config.get("field_ca_slice", .5) * (grid.shape[0] - 1))]
    if view == "density":
        return np.sqrt(grid.mean(axis=0))
    # Orthographic oblique front-to-back depth cue: no hidden layer pokes through.
    depth, height, width = grid.shape
    result = np.zeros((height + (depth - 1) // 3, width + (depth - 1) // 2))
    for z, layer in enumerate(grid):
        x, y = z // 2, (depth - 1 - z) // 3
        window = result[y:y+height, x:x+width]
        visible = layer != 0
        window[visible] = layer[visible] * (.42 + .58 * z / (depth - 1))
    return result


def sample_ca(surface, u, v):
    import numpy as np

    height, width = surface.shape
    # u/v are normalized canvas coordinates before scaling to logical cells.
    x = np.floor((u + .5) * width).astype(np.int64)
    y = np.floor((v + .5) * height).astype(np.int64)
    inside = (x >= 0) & (x < width) & (y >= 0) & (y < height)
    return np.where(inside, surface[y.clip(0, height - 1), x.clip(0, width - 1)], 0.)
