"""Bounded, deterministic cellular automata for procedural fields."""
from __future__ import annotations

from functools import lru_cache
from itertools import product

from .voxel_fields import view_volume


AUTOMATA = {
    "ca_elementary": 1,
    "ca_totalistic": 1,
    "ca_reversible": 1,
    "ca_reversible_ternary": 1,
    "ca_radius_two": 1,
    "ca_traffic": 1,
    "ca_reaction_diffusion_1d": 1,
    "ca_life": 2,
    "ca_highlife": 2,
    "ca_day_night": 2,
    "ca_life_without_death": 2,
    "ca_seeds": 2,
    "ca_brians_brain": 2,
    "ca_cyclic": 2,
    "ca_wireworld": 2,
    "ca_excitable": 2,
    "ca_margolus": 2,
    "ca_immigration": 2,
    "ca_langton_ant": 2,
    "ca_toom": 2,
    "ca_forest_fire": 2,
    "ca_larger_than_life": 2,
    "ca_reaction_diffusion": 2,
    "ca_life_3d": 3,
    "ca_excitable_3d": 3,
    "ca_generations_3d": 3,
    "ca_immigration_3d": 3,
    "ca_parity_3d": 3,
    "ca_forest_fire_3d": 3,
    "ca_majority_3d": 3,
    "ca_growth_3d": 3,
    "ca_brians_brain_3d": 3,
    "ca_margolus_3d": 3,
    "ca_cyclic_3d": 3,
    "ca_reaction_diffusion_3d": 3,
    "ca_crystal_3d": 3,
}
_DEFAULT_RULES = {
    "ca_life": ((3,), (2, 3)),
    "ca_highlife": ((3, 6), (2, 3)),
    "ca_day_night": ((3, 6, 7, 8), (3, 4, 6, 7, 8)),
    "ca_life_without_death": ((3,), ()),
    "ca_growth_3d": ((4,), ()),
    "ca_seeds": ((2,), ()),
    "ca_life_3d": ((5,), (4, 5)),
    "ca_generations_3d": ((5,), (4, 5)),
    "ca_immigration": ((3,), (2, 3)),
    "ca_immigration_3d": ((5,), (4, 5)),
    "ca_crystal_3d": ((4,), (3, 4, 5)),
}
LIFE_LIKE = frozenset(_DEFAULT_RULES)
EXCITABLE = frozenset({"ca_excitable", "ca_excitable_3d"})
IMMIGRATION = frozenset({"ca_immigration", "ca_immigration_3d"})
FOREST_FIRE = frozenset({"ca_forest_fire", "ca_forest_fire_3d"})
REACTION = frozenset({"ca_reaction_diffusion_1d", "ca_reaction_diffusion", "ca_reaction_diffusion_3d"})
CYCLIC = frozenset({"ca_cyclic", "ca_cyclic_3d"})
BRAINS = frozenset({"ca_brians_brain", "ca_brians_brain_3d"})
GROWTH = frozenset({"ca_life_without_death", "ca_growth_3d"})
TERNARY = frozenset({"ca_totalistic", "ca_reversible_ternary"})
MAX_INITIAL_CELLS = 4096
RADIUS_TWO_PARITY = sum((n.bit_count() & 1) << n for n in range(32))
VARIABLE_STATES = EXCITABLE | CYCLIC | {"ca_generations_3d"}


def timed_rule_fields(kind):
    """Controls that alter a transition without changing its state representation."""
    if kind not in AUTOMATA or kind == "ca_langton_ant":
        return frozenset()
    names = {"boundary"}
    if kind in (LIFE_LIKE | BRAINS | FOREST_FIRE | EXCITABLE | CYCLIC
                | {"ca_majority_3d", "ca_parity_3d", "ca_wireworld"}):
        names.add("neighborhood")
    if kind in LIFE_LIKE:
        names.update({"birth_mask", "survival_mask"})
    if kind in EXCITABLE | CYCLIC:
        names.add("threshold")
    if kind in FOREST_FIRE:
        names.update({"fire_growth", "fire_lightning"})
    if kind in REACTION:
        names.update({"feed", "kill", "diffusion_u", "diffusion_v"})
    if kind == "ca_larger_than_life":
        names.update({"radius", "birth_min", "birth_max", "survive_min", "survive_max"})
    if kind in {"ca_elementary", "ca_reversible"}:
        names.add("elementary_rule")
    if kind in TERNARY:
        names.add("totalistic_rule")
    if kind == "ca_radius_two":
        names.add("radius_two_rule")
    if kind == "ca_traffic":
        names.add("traffic_braking")
    return frozenset("field_ca_" + name for name in names)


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
                where[axis] = slice(-amount, None) if amount > 0 else slice(0, -amount)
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


def radius_two_step(row, rule, wrap):
    """Five-cell rule table, least-significant bit for neighborhood 00000."""
    import numpy as np

    index = np.zeros_like(row)
    for offset in range(-2, 3):
        neighbor = _shift(row, (offset,), wrap) if offset else row
        index = (index << 1) | neighbor
    table = np.asarray([(rule >> n) & 1 for n in range(32)], dtype=np.uint8)
    return table[index]


def margolus_step(grid, phase, wrap, *, inverse=False):
    """Rotate blocks with exactly one or three live cells, toggling the partition."""
    import numpy as np

    h, w = grid.shape
    y = x = phase % 2
    if wrap:
        work = np.roll(grid, (-y, -x), (0, 1))
    else:
        work = grid.copy()
    region = work if wrap else work[y:h-y, x:w-x]
    rh, rw = region.shape
    blocks = region.reshape(rh // 2, 2, rw // 2, 2)
    counts = blocks.sum(axis=(1, 3), keepdims=True)
    rotated = np.rot90(blocks, k=1 if inverse else -1, axes=(1, 3))
    region[:] = np.where((counts % 2) == 1, rotated, blocks).reshape(rh, rw)
    return np.roll(work, (y, x), (0, 1)) if wrap else work


def margolus_volume_step(grid, phase, wrap, *, inverse=False):
    """Rotate odd-population 2×2×2 blocks in successive coordinate planes."""
    import numpy as np

    p = phase % 2
    angles = ((3, 5), (1, 5), (1, 3))
    work = np.roll(grid, (-p,) * 3, (0, 1, 2)) if wrap else grid.copy()
    region = work if wrap or not p else work[1:-1, 1:-1, 1:-1]
    if region.size:
        d, h, w = region.shape
        blocks = region.reshape(d // 2, 2, h // 2, 2, w // 2, 2)
        odd = blocks.sum(axis=(1, 3, 5), keepdims=True) % 2
        rotated = np.rot90(blocks, k=1 if inverse else -1, axes=angles[phase % 3])
        region[:] = np.where(odd, rotated, blocks).reshape(d, h, w)
    return np.roll(work, (p,) * 3, (0, 1, 2)) if wrap else work


def langton_grid(shape, steps, seed, wrap, initial=None, *, inputs=None):
    """One ant: turn right on white, left on black, flip, then move."""
    import numpy as np

    grid = np.zeros(shape, dtype=np.uint8) if initial is None else initial.copy()
    h, w = shape
    y, x = h // 2, w // 2
    heading = seed % 4
    offsets = ((-1, 0), (0, 1), (1, 0), (0, -1))
    alive = True
    for step in range(steps + 1):
        if inputs:
            _inject(grid, inputs.get(step, ()))
        if not alive or step == steps:
            continue
        heading = (heading + (1 if grid[y, x] == 0 else -1)) % 4
        grid[y, x] ^= 1
        dy, dx = offsets[heading]
        ny, nx = y + dy, x + dx
        if not wrap and not (0 <= ny < h and 0 <= nx < w):
            if not inputs:
                return grid
            alive = False
        else:
            y, x = ny % h, nx % w
    if alive:
        grid[y, x] = 2  # Presentation-only marker; never fed back into a transition.
    return grid


def reversible_ternary_step(previous, current, rule, wrap):
    """Modular second-order variant; the same equation recovers the previous row."""
    return (totalistic_step(current, rule, wrap) + 3 - previous) % 3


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


def immigration_step(grid, birth, survive, *, wrap, neighborhood):
    """Binary life occupancy with two competing species, majority on birth only."""
    import numpy as np

    offsets = _offsets(grid.ndim, neighborhood)
    living = (grid != 0).astype(np.uint8)
    counts = _neighbor_count(living, offsets, wrap)
    species_two = _neighbor_count((grid == 2).astype(np.uint8), offsets, wrap)
    live_next = life_step(living, birth, survive, wrap=wrap, neighborhood=neighborhood)
    new_species = np.where(2 * species_two > counts, 2, 1)
    return np.where(live_next, np.where(living, grid, new_species), 0).astype(np.uint8)


def traffic_step(row, speed_limit, braking, rng, wrap):
    """Nagel–Schreckenberg: accelerate, avoid collisions, brake, move."""
    import numpy as np

    cars = np.flatnonzero(row)
    if not cars.size:
        return row.copy()
    w = len(row)
    successor = np.r_[cars[1:], cars[0] + w if wrap else w + speed_limit]
    speed = np.minimum(np.minimum(row[cars].astype(int), speed_limit), successor - cars - 1)
    speed -= (speed > 0) & (rng.random(cars.size) < braking)
    destination = cars + speed
    out = np.zeros_like(row)
    keep = np.ones(cars.shape, dtype=bool) if wrap else destination < w
    out[destination[keep] % w] = speed[keep] + 1
    return out


def forest_step(grid, growth, lightning, rng, *, wrap, neighborhood):
    """Empty -> tree with growth; trees catch from a neighbor or lightning."""
    import numpy as np

    adjacent = _neighbor_count((grid == 2).astype(np.uint8), _offsets(grid.ndim, neighborhood), wrap)
    born = rng.random(grid.shape) < growth
    struck = rng.random(grid.shape) < lightning
    return np.where(grid == 0, born,
                    np.where(grid == 1, 1 + ((adjacent > 0) | struck), 0)).astype(np.uint8)


def toom_step(grid, wrap):
    """Strict majority of the center, north and east cells."""
    return ((grid + _shift(grid, (-1, 0), wrap) + _shift(grid, (0, 1), wrap)) >= 2).astype(grid.dtype)


def larger_life_step(grid, radius, birth, survive, wrap):
    """Count the square neighborhood (minus center) via an integral image."""
    import numpy as np

    width = 2 * radius + 1
    cells = np.pad(grid, radius, mode="wrap" if wrap else "constant")
    sums = np.pad(cells, ((1, 0), (1, 0))).cumsum(0, dtype=np.int32).cumsum(1, dtype=np.int32)
    n = sums[width:, width:] - sums[:-width, width:] - sums[width:, :-width] + sums[:-width, :-width] - grid
    return np.where(grid, (n >= survive[0]) & (n <= survive[1]),
                    (n >= birth[0]) & (n <= birth[1])).astype(np.uint8)


def _laplacian(values, wrap, exterior):
    offsets = _offsets(values.ndim, "orthogonal")
    shifted = values - exterior
    result = -len(offsets) * shifted
    for offset in offsets:
        result += _shift(shifted, offset, wrap)
    return result


def reaction_step(u, v, *, feed, kill, diffusion_u, diffusion_v, wrap):
    """Gray–Scott update; step .6 keeps the diffusion term within its 3D limit."""
    import numpy as np

    transfer = u * v * v
    a = u + .6 * (diffusion_u * _laplacian(u, wrap, 1) - transfer + feed * (1 - u))
    b = v + .6 * (diffusion_v * _laplacian(v, wrap, 0) + transfer - (feed + kill) * v)
    return np.clip(a, 0, 1), np.clip(b, 0, 1)


def reaction_spots(shape, count, seed):
    import numpy as np

    grid = np.zeros(shape, dtype=bool)
    radius = max(2, min(shape) // 8)
    rng = np.random.Generator(np.random.PCG64(seed))
    coordinates = np.ogrid[tuple(slice(n) for n in shape)]
    for _ in range(count):
        center = [rng.integers(n // 5, max(n // 5 + 1, n - n // 5)) for n in shape]
        grid |= sum((axis - c) ** 2 for axis, c in zip(coordinates, center)) <= radius**2
    return grid


def authored_cells(config):
    """Validate cells in author-facing x/y/z order. An empty list is a real seed."""
    if "field_ca_initial" not in config:
        return None
    rows = config["field_ca_initial"]
    if not isinstance(rows, (list, tuple)) or len(rows) > MAX_INITIAL_CELLS:
        raise ValueError("field_ca_initial must be a list of at most 4096 cells")
    kind = config["field_type"]
    dims = AUTOMATA[kind]
    extents = (config.get("field_ca_width", 64), config.get("field_ca_height", 64),
               config.get("field_ca_depth", 24))[:dims]
    if kind in VARIABLE_STATES:
        max_state = config.get("field_ca_states", 6) - 1
    elif kind == "ca_wireworld":
        max_state = 3
    elif kind == "ca_traffic":
        max_state = 1 + config.get("field_ca_traffic_limit", 5)
    elif kind in (BRAINS | FOREST_FIRE | IMMIGRATION | TERNARY):
        max_state = 2
    else:
        max_state = 1
    output, visited = [], set()
    for row in rows:
        if (not isinstance(row, (list, tuple)) or len(row) != dims + 1 or
                any(type(value) is not int for value in row)):
            raise ValueError(f"field_ca_initial cells need {dims} integer coordinates and one integer state")
        *location, state = row
        coord = tuple(location)
        if any(not 0 <= pos < extent for pos, extent in zip(coord, extents)):
            raise ValueError("field_ca_initial cell is outside the lattice")
        if not 0 <= state <= max_state:
            raise ValueError(f"field_ca_initial state must be in [0,{max_state}] for {kind}")
        if coord in visited:
            raise ValueError("field_ca_initial contains duplicate coordinates")
        visited.add(coord)
        output.append((*coord, state))
    return tuple(sorted(output))


def _authored_grid(shape, cells):
    import numpy as np

    result = np.zeros(shape, dtype=np.uint8)
    for *coordinate, state in cells:
        result[tuple(reversed(coordinate))] = state
    return result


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


def _inject(grid, cells, v=None):
    for *coord, state in cells:
        index = tuple(reversed(coord))
        # Gray–Scott takes a concentration stamp rather than discrete cell states.
        grid[index] = state if v is None else 1 - .5 * state
        if v is not None:
            v[index] = .25 * state


@lru_cache(maxsize=8)
def _simulate(kind, width, height, depth, generation, seed, seed_mode, density, wrap,
              rule, neighborhood, states, threshold, birth_mask, survival_mask, totalistic_rule,
              radius_two_rule, ant_speed, traffic_limit, braking, fire_growth, fire_lightning,
              radius, b_min, b_max, s_min, s_max, feed, kill, diffusion_u, diffusion_v, spots, cells,
              injections=(), rule_schedule=()):
    import numpy as np

    inputs = {}
    for tick, stamp in injections:
        inputs.setdefault(tick, []).extend(stamp)
    edits = {tick: dict(values) for tick, values in rule_schedule}
    active = {}
    base_wrap, base_neighborhood = wrap, neighborhood
    dimension = AUTOMATA[kind]
    shape = (width,) if dimension == 1 else (height, width) if dimension == 2 else (depth, height, width)
    stochastic_phases = EXCITABLE | CYCLIC
    seed_states = states if kind in stochastic_phases else 3 if kind in (IMMIGRATION | TERNARY) else 2
    if kind == "ca_langton_ant":
        initial = _authored_grid(shape, cells) if cells is not None else None
        grid = langton_grid(shape, generation * ant_speed, seed, wrap, initial,
                            inputs={tick * ant_speed: stamp for tick, stamp in inputs.items()})
        grid.setflags(write=False)
        return grid
    if cells is not None:
        grid = _authored_grid(shape, cells)
    else:
        grid = (_wire_seed(shape, seed, neighborhood) if kind == "ca_wireworld"
                else _seed(shape, seed_mode, seed, density, seed_states))
    rng = np.random.Generator(np.random.PCG64(seed ^ 0x9E3779B9)) if kind in (FOREST_FIRE | {"ca_traffic"}) else None
    if kind in FOREST_FIRE and cells is None:
        trees = np.flatnonzero(grid)
        if trees.size:
            grid.flat[trees[trees.size // 2]] = 2
    if kind in REACTION:
        if spots and cells is None:
            grid = reaction_spots(shape, spots, seed)
        u, v = 1. - .5 * grid, .25 * grid
        history = np.zeros((height, width), dtype=np.float64) if dimension == 1 else None
        first = max(0, generation - height + 1)
        for tick in range(generation + 1):
            if tick in inputs:
                _inject(u, inputs[tick], v)
            if history is not None and tick >= first:
                history[height - 1 - (generation - tick)] = np.clip(3 * v, 0, 1)
            if tick < generation:
                active = edits.get(tick, active)
                u, v = reaction_step(u, v, feed=active.get("feed", feed), kill=active.get("kill", kill),
                                     diffusion_u=active.get("diffusion_u", diffusion_u),
                                     diffusion_v=active.get("diffusion_v", diffusion_v),
                                     wrap=active.get("boundary", "wrap" if base_wrap else "fixed") == "wrap")
        result = history if history is not None else np.clip(3 * v, 0, 1)
        result.setflags(write=False)
        return result
    if dimension == 1:
        # A scrolling history. Keep only the requested window, newest row at bottom.
        history = np.zeros((height, width), dtype=np.uint8)
        start = max(0, generation - height + 1)
        previous = np.zeros_like(grid)
        for tick in range(generation + 1):
            if tick in inputs:
                _inject(grid, inputs[tick])
            if tick >= start:
                history[height - 1 - (generation - tick)] = grid
            if tick < generation:
                active = edits.get(tick, active)
                wrap = active.get("boundary", "wrap" if base_wrap else "fixed") == "wrap"
                if kind == "ca_totalistic":
                    grid = totalistic_step(grid, active.get("totalistic_rule", totalistic_rule), wrap)
                elif kind == "ca_traffic":
                    grid = traffic_step(grid, traffic_limit, active.get("traffic_braking", braking), rng, wrap)
                elif kind == "ca_radius_two":
                    grid = radius_two_step(grid, active.get("radius_two_rule", radius_two_rule), wrap)
                elif kind == "ca_reversible_ternary":
                    previous, grid = grid, reversible_ternary_step(
                        previous, grid, active.get("totalistic_rule", totalistic_rule), wrap)
                elif kind == "ca_reversible":
                    previous, grid = grid, reversible_step(previous, grid, active.get("elementary_rule", rule), wrap)
                else:
                    grid = elementary_step(grid, active.get("elementary_rule", rule), wrap)
        grid = history
    else:
        def transition_rules(active):
            hood = active.get("neighborhood", base_neighborhood)
            offsets = _offsets(dimension, hood)
            birth, survive = active.get("birth_mask", birth_mask), active.get("survival_mask", survival_mask)
            if kind in LIFE_LIKE:
                default_birth, default_survive = _DEFAULT_RULES[kind]
                if kind in GROWTH:
                    default_survive = range(len(offsets) + 1)
                birth = _rule_mask(default_birth) if birth == -1 else birth
                survive = _rule_mask(default_survive) if survive == -1 else survive
            return hood, offsets, birth, survive

        neighborhood, offsets, birth, survive = transition_rules(active)
        for tick in range(generation + 1):
            if tick in inputs:
                _inject(grid, inputs[tick])
            if tick == generation:
                break
            if tick in edits:
                active = edits[tick]
                wrap = active.get("boundary", "wrap" if base_wrap else "fixed") == "wrap"
                neighborhood, offsets, birth, survive = transition_rules(active)
            if kind == "ca_margolus":
                grid = margolus_step(grid, tick, wrap)
            elif kind == "ca_margolus_3d":
                grid = margolus_volume_step(grid, tick, wrap)
            elif kind in FOREST_FIRE:
                grid = forest_step(grid, active.get("fire_growth", fire_growth),
                                   active.get("fire_lightning", fire_lightning), rng,
                                   wrap=wrap, neighborhood=neighborhood)
            elif kind == "ca_toom":
                grid = toom_step(grid, wrap)
            elif kind == "ca_majority_3d":
                grid = ((grid + _neighbor_count(grid, offsets, wrap)) > len(offsets) // 2).astype(np.uint8)
            elif kind == "ca_parity_3d":
                grid = _neighbor_count(grid, offsets, wrap) & 1
            elif kind in IMMIGRATION:
                grid = immigration_step(grid, birth, survive, wrap=wrap, neighborhood=neighborhood)
            elif kind == "ca_larger_than_life":
                grid = larger_life_step(
                    grid, active.get("radius", radius),
                    (active.get("birth_min", b_min), active.get("birth_max", b_max)),
                    (active.get("survive_min", s_min), active.get("survive_max", s_max)), wrap)
            elif kind in BRAINS:
                count = _neighbor_count((grid == 1).astype(np.uint8), offsets, wrap)
                grid = np.where(grid == 1, 2, (grid == 0) & (count == 2)).astype(np.uint8)
            elif kind == "ca_wireworld":
                grid = wireworld_step(grid, wrap, neighborhood)
            elif kind in EXCITABLE:
                grid = excitable_step(grid, states, active.get("threshold", threshold),
                                      wrap=wrap, neighborhood=neighborhood)
            elif kind == "ca_generations_3d":
                grid = generations_step(grid, states, birth, survive,
                                        wrap=wrap, neighborhood=neighborhood)
            elif kind in CYCLIC:
                target = (grid + 1) % states
                count = _neighbor_count(grid, offsets, wrap, target)
                grid = np.where(count >= active.get("threshold", threshold), target, grid)
            else:
                grid = life_step(grid, birth, survive, wrap=wrap, neighborhood=neighborhood)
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
        config.get("field_ca_radius_two_rule", RADIUS_TWO_PARITY), config.get("field_ca_ant_speed", 32),
        config.get("field_ca_traffic_limit", 5), config.get("field_ca_traffic_braking", .28),
        config.get("field_ca_fire_growth", .016), config.get("field_ca_fire_lightning", .001),
        config.get("field_ca_radius", 2), config.get("field_ca_birth_min", 7), config.get("field_ca_birth_max", 8),
        config.get("field_ca_survive_min", 5), config.get("field_ca_survive_max", 9),
        config.get("field_ca_feed", .035), config.get("field_ca_kill", .059),
        config.get("field_ca_diffusion_u", .16), config.get("field_ca_diffusion_v", .08),
        config.get("field_ca_reaction_spots", 0), authored_cells(config),
    )


def validate_ca(config):
    settings = ca_settings(config)
    kind, width, height, depth, *_ = settings
    dimension = AUTOMATA[kind]
    if kind in {"ca_margolus", "ca_margolus_3d"} and (width % 2 or height % 2 or (dimension == 3 and depth % 2)):
        raise ValueError("Margolus block automata require even width and height, and even depth in 3D")
    if width * height * depth > 524_288:
        raise ValueError("procedural cellular automaton exceeds its 524288 cell budget")
    _validate_rule_parameters(config)
    if "_field_ca_rule_changes" in config:
        compile_rule_schedule(config)


def _validate_rule_parameters(config):
    kind = config["field_type"]
    dimension = AUTOMATA[kind]
    neighborhood = config.get("field_ca_neighborhood", "moore")
    if kind == "ca_larger_than_life":
        radius = config.get("field_ca_radius", 2)
        b0, b1 = config.get("field_ca_birth_min", 7), config.get("field_ca_birth_max", 8)
        s0, s1 = config.get("field_ca_survive_min", 5), config.get("field_ca_survive_max", 9)
        maximum = (2 * radius + 1)**2 - 1
        if not (0 <= b0 <= b1 <= maximum and 0 <= s0 <= s1 <= maximum):
            raise ValueError("Larger-than-Life intervals must be ordered and fit their neighborhood")
    if kind in LIFE_LIKE:
        birth, survive = config.get("field_ca_birth_mask", -1), config.get("field_ca_survival_mask", -1)
        if birth == survive == -1:
            return
        maximum = len(_offsets(dimension, neighborhood))
        if birth >= 1 << (maximum + 1) or survive >= 1 << (maximum + 1):
            raise ValueError("cellular automaton rule mask includes impossible neighbor counts")
    if kind in (EXCITABLE | CYCLIC) and config.get("field_ca_threshold", 2) > len(_offsets(dimension, neighborhood)):
        raise ValueError("cellular automaton threshold exceeds the neighborhood size")


def compile_rule_schedule(config):
    """Collapse same-tick writes and validate each full transition state."""
    from .effect_graph_fields import field_control_apply

    kind = config["field_type"]
    allowed = timed_rule_fields(kind)
    by_tick = {}
    for tick, writes in config.get("_field_ca_rule_changes", ()):
        by_tick.setdefault(tick, {}).update(writes)
    active, compiled = {}, []
    for tick, writes in sorted(by_tick.items()):
        if writes.keys() - allowed:
            raise ValueError("rule changes require transition properties compatible with the resolved automaton")
        for name, value in writes.items():
            if value is None:
                active.pop(name, None)
            else:
                active[name] = field_control_apply(config, name, value)[name]
        _validate_rule_parameters({**config, **active})
        compiled.append((tick, tuple((name.removeprefix("field_ca_"), value) for name, value in sorted(active.items()))))
    return tuple(compiled)


def ca_work_units(config):
    settings = ca_settings(config)
    kind, w, h, d, generation, _, _, _, _, _, neighborhood, *_ = settings
    dimension = AUTOMATA[kind]
    input_work = 8 * sum(len(cells) for _, cells in config.get("_field_ca_injections", ()))
    if dimension == 1:
        weight = 36 if kind in REACTION else 12 if kind in {"ca_radius_two", "ca_traffic"} else 4
        return input_work + w * (h + weight * (generation + 1))
    if kind == "ca_langton_ant":
        return input_work + w * h + 8 * generation * config.get("field_ca_ant_speed", 32)
    if kind in REACTION or kind == "ca_larger_than_life":
        return input_work + w * h * d * (8 + generation * 36 + 4 * config.get("field_ca_reaction_spots", 0))
    if any(name == "field_ca_neighborhood" and value == "moore"
           for _, row in config.get("_field_ca_rule_changes", ()) for name, value in row):
        neighborhood = "moore"  # Admit work against the largest scheduled stencil.
    multiplier = 3 if kind in (IMMIGRATION | FOREST_FIRE) else 1
    return input_work + w * h * d * (2 + generation * (1 + multiplier * len(_offsets(dimension, neighborhood))))


def ca_surface(config):
    import numpy as np

    cfg = ca_settings(config)
    schedule = compile_rule_schedule(config) if config.get("_field_ca_rule_changes") else ()
    grid = _simulate(*cfg, config.get("_field_ca_injections", ()),
                     tuple((tick, params) for tick, params in schedule if tick < cfg[4]))
    kind = config["field_type"]
    if kind in BRAINS:
        grid = np.array([0., 1., .36])[grid]
    if kind == "ca_wireworld":
        return np.array([0., 1., .66, .23])[grid]
    if kind == "ca_langton_ant":
        return np.array([0., .58, 1.])[grid]
    if kind in IMMIGRATION:
        grid = np.array([0., 1., .48])[grid]
    if kind in TERNARY:
        return grid.astype(np.float64) / 2
    if kind == "ca_traffic":
        return np.where(grid > 0, .2 + .8 * grid / (1 + config.get("field_ca_traffic_limit", 5)), 0.)
    if kind in FOREST_FIRE:
        grid = np.array([0., .46, 1.])[grid]
    if kind in CYCLIC:
        grid = grid.astype(np.float64) / (config.get("field_ca_states", 6) - 1)
    if kind in EXCITABLE or kind == "ca_generations_3d":
        states = config.get("field_ca_states", 6)
        levels = np.r_[0., np.linspace(1., .24, states - 1)]
        grid = levels[grid]
    if grid.ndim == 2:
        return grid
    return view_volume(grid, config, view_key="field_ca_view", slice_key="field_ca_slice")


def sample_ca(surface, u, v):
    import numpy as np

    height, width = surface.shape
    # u/v are normalized canvas coordinates before scaling to logical cells.
    x = np.floor((u + .5) * width).astype(np.int64)
    y = np.floor((v + .5) * height).astype(np.int64)
    inside = (x >= 0) & (x < width) & (y >= 0) & (y < height)
    return np.where(inside, surface[y.clip(0, height - 1), x.clip(0, width - 1)], 0.)
