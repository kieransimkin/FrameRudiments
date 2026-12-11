"""Composable, bounded animation steering laws; see docs/sprite-behaviours.md."""

from collections import defaultdict
from dataclasses import dataclass
import math

from .io import number


BASE_PROFILES = {
    "swarm": (.21, .045, 1.25, .03, .75, .8),
    "flock": (.29, .070, .78, 1.45, 1.1, .27),
    "shoal": (.32, .062, 1.65, .18, 1.0, .40),
    "school": (.36, .085, .82, 2.75, 1.6, .075),
}
# A recipe starts from a legacy profile but only changes its listed controls.
# Algorithms remain independently weighted; preset names are not solver branches.
RECIPES = {
    "murmuration": ("flock", dict(neighbour_mode="topological", neighbours=7, field_of_view=270,
                                  vicsek_strength=1.1, wander=.5)),
    "zonal-school": ("school", dict(zone_weight=1, zone_align_radius=.20, field_of_view=300)),
    "polar-flock": ("flock", dict(vicsek_strength=4, vicsek_noise=.12, alignment=0, wander=.08)),
    "morse-mill": ("shoal", dict(morse_strength=2.8, cohesion=0, alignment=.05, target_orbit=1.2,
                                 target_radius=.29, wander=.08)),
    "compact-cluster": ("shoal", dict(morse_strength=4, cohesion=0, wander=.04, morse_distance=.085)),
    "scatter-burst": ("swarm", dict(target_flee=2.7, target_radius=.9, cohesion=.08, speed=.52)),
    "beacon-gather": ("shoal", dict(target_seek=2.3, target_radius=.22, wander=.12)),
    "ring-orbit": ("school", dict(target_orbit=2.8, target_radius=.36, cohesion=.05)),
    "counter-ring": ("school", dict(target_orbit=2.8, target_radius=.36, cohesion=.05, turn_direction=-1)),
    "vortex": ("flock", dict(field_mode="vortex", field_strength=3.1, target_seek=.42, cohesion=.14)),
    "double-eddy": ("shoal", dict(field_mode="eddies", field_strength=3.3, cohesion=.15)),
    "cross-current": ("flock", dict(field_mode="saddle", field_strength=2.3, boundary="wrap", cohesion=.15)),
    "travelling-wave": ("flock", dict(field_mode="wave", field_strength=2.6, field_rate=.25, boundary="wrap")),
    "braided-stream": ("school", dict(field_mode="channels", field_strength=2.6, boundary="wrap", cohesion=.15)),
    "pulse-swarm": ("swarm", dict(phase_sync=5, beat_lock=4, phase_speed=.56, phase_attraction=1.2,
                                  phase_scale=.3)),
    "leader-follow": ("flock", dict(leader_strength=2.2, leader_distance=.16, cohesion=.3,
                                    formation_strength=0)),
    "procession": ("flock", dict(leader_strength=.5, route_strength=3.7, route_leader_only=True,
                                 formation="column", formation_strength=4, formation_spacing=.058)),
    "flight-vee": ("flock", dict(formation="vee", formation_strength=4, formation_spacing=.066,
                                 route_strength=2.4, route_leader_only=True)),
    "grid-formation": ("school", dict(formation="grid", formation_strength=4, formation_spacing=.075,
                                       route_strength=2.5, route_leader_only=True)),
    "diamond-formation": ("school", dict(formation="diamond", formation_strength=4, formation_spacing=.065,
                                          route_strength=2.5, route_leader_only=True)),
    "spiral-formation": ("school", dict(formation="spiral", formation_strength=4, formation_spacing=.052,
                                         route_strength=2.3, route_leader_only=True)),
    "follow-the-chain": ("flock", dict(chain_strength=3.5, route_strength=3, route_leader_only=True,
                                       leader_distance=.07, cohesion=.15)),
    "figure-eight": ("flock", dict(route_strength=3.4, route_speed=.16, route_mode="timed", cohesion=.35)),
    "ribbon-follow": ("school", dict(route_strength=3.4, route_mode="ribbon", route_lookahead=.19, cohesion=.35)),
    "crowd-flow": ("flock", dict(target_seek=2.1, target_x=.89, target_y=.2, collision_strength=4,
                                 collision_horizon=.7, cohesion=.15, field_of_view=330)),
    "herd": ("shoal", dict(neighbour_mode="hybrid", neighbours=12, separation=.48, alignment=.38,
                           target_seek=.85, response="flee", reaction_cohesion=1.15)),
    "wall-slide": ("flock", dict(field_mode="shear", field_strength=2.7, boundary="slide", edge_force=.3)),
    "orbit-ring-formation": ("school", dict(formation="ring", formation_strength=4, target_orbit=2.1,
                                            target_radius=.32, cohesion=.2)),
}
MODES = (*BASE_PROFILES, *RECIPES)
FORMATIONS = ("none", "line", "column", "vee", "wedge", "echelon", "ring", "grid", "diamond", "spiral")
FIELDS = ("uniform", "vortex", "radial", "shear", "wave", "saddle", "eddies", "channels")


def unit(x, y):
    length = math.hypot(x, y)
    return (x/length, y/length) if length else (0., 0.)


def preset(mode):
    base, changes = RECIPES.get(mode, (mode, {}))
    radius, personal, cohesion, alignment, separation, wander = BASE_PROFILES[base]
    return dict(mode=mode, perception_radius=radius, separation_radius=personal, cohesion=cohesion,
                alignment=alignment, separation=separation, wander=wander,
                birth_spread=.19 if base in ("shoal", "school") else .42,
                heading_spread=math.degrees(.15) if base == "school" else 180) | changes


def minimum_image(d, limit):
    return (d + limit/2) % limit - limit/2


class Neighborhood:
    """Metric cell search by default; opt-in nearest-N uses a bounded full scan."""

    def __init__(self, active, cell, extent):
        self.active, self.cell, self.extent = active, cell, extent
        self.grid = defaultdict(list)
        for index, body in active:
            self.grid[int(body.x/cell), int(body.y/cell)].append((index, body))

    def near(self, index, body, style, cohorts):
        radius = style["perception_radius"]
        mode, view = style["neighbour_mode"], style["field_of_view"]
        wrapped = style["boundary"] == "wrap"
        relation = style["social_scope"]
        if mode == "topological" or wrapped:
            candidates = self.active
        else:
            x, y = int(body.x/self.cell), int(body.y/self.cell)
            candidates = (item for i in range(x-1, x+2) for j in range(y-1, y+2)
                          for item in self.grid.get((i, j), ()))
        heading = unit(body.vx, body.vy) if view < 360 else (0., 0.)
        cutoff = math.cos(math.radians(view/2)) if view < 360 else -1.
        selected = []
        r2 = radius*radius
        for j, other in candidates:
            if j == index:
                continue
            if relation != "all" and (cohorts[index] == cohorts[j]) != (relation == "same"):
                continue
            dx, dy = other.x-body.x, other.y-body.y
            if wrapped:
                dx, dy = minimum_image(dx, self.extent[0]), minimum_image(dy, self.extent[1])
            d2 = dx*dx+dy*dy
            if mode != "topological" and d2 >= r2:
                continue
            if view < 360 and d2 and heading != (0., 0.) and (
                    dx*heading[0]+dy*heading[1] < cutoff*math.sqrt(d2)):
                continue
            selected.append((j, other, dx, dy, d2))
        if mode != "metric":
            selected.sort(key=lambda row: (row[4], row[0]))
            del selected[style["neighbours"]:]
        return selected

    def collisions(self, index, body, wrapped):
        # Independent of social cohorts, FOV and the perceptual nearest-N cap.
        for j, other in self.active:
            if j == index:
                continue
            dx, dy = other.x-body.x, other.y-body.y
            if wrapped:
                dx, dy = minimum_image(dx, self.extent[0]), minimum_image(dy, self.extent[1])
            yield j, other, dx, dy, dx*dx+dy*dy


def social_force(body, near, st, threat):
    """Combine zonal boids and independent heading/alignment/potential forces."""
    if not near:
        return 0., 0.
    radius = st["perception_radius"]
    personal = min(st["separation_radius"], radius)
    sx = sy = cx = cy = vx = vy = zx = zy = hx = hy = mx = my = 0.
    or_count = at_count = 0
    close = False
    extra = st["zone_weight"] or st["morse_strength"] or st["vicsek_strength"] or st["phase_attraction"]
    for _, other, dx, dy, d2 in near:
        cx += dx
        cy += dy
        vx += other.vx
        vy += other.vy
        d = math.sqrt(d2) if d2 else 0.
        if 0 < d < personal:
            factor = (1-d/personal)/d
            sx -= dx*factor
            sy -= dy*factor
            close = True
        if not extra:
            continue
        if st["vicsek_strength"]:
            ox, oy = unit(other.vx, other.vy)
            hx += ox
            hy += oy
        if st["zone_weight"] and d >= personal:
            if d <= st["zone_align_radius"]:
                zx += other.vx
                zy += other.vy
                or_count += 1
            else:
                # Attraction uses the same direction, normalized per neighbour.
                denom = max(radius, d)
                mx += dx/denom
                my += dy/denom
                at_count += 1
    n = len(near)
    cohesion = st["cohesion"]*max(0, 1+st["reaction_cohesion"]*min(1, threat))
    space_x = st["separation"]*max(-2., min(2., sx))
    space_y = st["separation"]*max(-2., min(2., sy))
    denominator = max(n*radius, math.hypot(cx, cy))
    ax = cohesion*cx/denominator + st["alignment"]*(vx/n-body.vx) + space_x
    ay = cohesion*cy/denominator + st["alignment"]*(vy/n-body.vy) + space_y
    if st["zone_weight"]:
        # The near repulsion zone has priority over alignment/attraction.
        zonal = (space_x, space_y) if close else (
            (st["alignment"]*(zx/or_count-body.vx) if or_count else 0)
            + (cohesion*mx/at_count if at_count else 0),
            (st["alignment"]*(zy/or_count-body.vy) if or_count else 0)
            + (cohesion*my/at_count if at_count else 0))
        z = st["zone_weight"]
        ax, ay = ax*(1-z)+z*zonal[0], ay*(1-z)+z*zonal[1]
    if st["vicsek_strength"]:
        # Discrete angular noise is a pure function of slot seed and tick,
        # supplied separately by the integrator; no random stream is consumed.
        ux, uy = unit(hx, hy)
        ax += st["vicsek_strength"]*(ux*st["speed"]-body.vx)
        ay += st["vicsek_strength"]*(uy*st["speed"]-body.vy)
    if st["morse_strength"] or st["phase_attraction"]:
        for _, other, dx, dy, d2 in near:
            if not d2:
                continue
            d = math.sqrt(d2)
            # Derivative of a two-scale exponential pair potential; bounded
            # normalization is for artistic mixing, not a physical calibration.
            t = d/st["morse_distance"]
            force = st["morse_strength"]*(math.exp(-t/2)-2*math.exp(-2*t))
            force += st["phase_attraction"]*math.cos(other.oscillator-body.oscillator)
            ax += dx*force/(d*n)
            ay += dy*force/(d*n)
    return ax, ay


def vicsek_noise(seed, index, tick):
    word = ((seed + 1)*0x9E3779B9 ^ (index + 1)*0x85EBCA6B ^ tick*0xC2B2AE35) & 0xffffffff
    word = ((word ^ (word >> 16))*0x7FEB352D) & 0xffffffff
    word = ((word ^ (word >> 15))*0x846CA68B) & 0xffffffff
    return 2*(word ^ (word >> 16))/0xffffffff - 1


def phase_step(body, near, st, beat, dt):
    phase = body.oscillator
    synced = (st["phase_sync"] * sum(math.sin(o.oscillator-phase) for _, o, *_ in near)
              / len(near)) if near and st["phase_sync"] else 0.
    clock = st["beat_lock"]*math.sin(math.tau*(beat/st["phase_beats"])-phase)
    return (phase + dt*(math.tau*st["phase_rate"]+synced+clock)) % math.tau


def _seek(x, y, tx, ty, radius):
    dx, dy = tx-x, ty-y
    denom = max(radius, math.hypot(dx, dy))
    return dx/denom, dy/denom


def target_force(body, st, extent):
    x, y = body.x-extent[0]*st["target_x"], body.y-extent[1]*st["target_y"]
    radius = st["target_radius"]
    inward = _seek(x, y, 0, 0, radius)
    distance = math.hypot(x, y)
    # Flee fades to zero at twice the target radius.
    flee = st["target_flee"]*max(0, 1-distance/(2*radius))
    ox, oy = unit(x, y)
    corrective = max(-1, min(1, (distance-radius)/radius))
    orbit_x, orbit_y = (-oy*st["turn_direction"]-ox*corrective,
                         ox*st["turn_direction"]-oy*corrective)
    return ((st["target_seek"]-flee)*inward[0]+st["target_orbit"]*orbit_x,
            (st["target_seek"]-flee)*inward[1]+st["target_orbit"]*orbit_y)


def field_force(body, st, beat, extent):
    x, y = (body.x-extent[0]*st["target_x"], body.y-extent[1]*st["target_y"])
    mode = st["field_mode"]
    s, p = st["field_scale"], st["field_phase"] + math.tau*beat*st["field_rate"]
    if mode == "vortex":
        dx, dy = unit(-y, x)
        dx, dy = dx*st["turn_direction"], dy*st["turn_direction"]
    elif mode == "radial":
        dx, dy = unit(x, y)
    elif mode == "saddle":
        dx, dy = unit(x, -y)
    elif mode == "shear":
        dx, dy = math.tanh(y*s), 0.
    elif mode == "eddies":
        dx, dy = math.sin(s*x+p)*math.cos(s*y), -math.cos(s*x+p)*math.sin(s*y)
    elif mode == "wave":
        dx, dy = .7, math.sin(x*s+p)
    elif mode == "channels":
        dx, dy = math.tanh(math.sin(y*s+p)*3), .32*math.sin(x*s-p)
    else:
        dx, dy = math.cos(p), math.sin(p)
    return st["field_strength"]*dx, st["field_strength"]*dy


def formation_offset(shape, rank, size):
    """Return (forward, lateral) in units of authored slot spacing."""
    if shape == "column":
        return -(rank+1), 0.
    if shape == "line":
        return 0., ((rank//2)+1)*(1 if rank % 2 else -1)
    if shape == "echelon":
        return -(rank+1), rank+1
    if shape in ("vee", "wedge"):
        if shape == "vee":
            row, column = rank//2+1, (-1 if rank % 2 == 0 else 1)*(rank//2+1)
        else:
            row = math.isqrt(rank+1)
            column = rank+1-row*row-row
        return -row, column
    if shape in ("grid", "diamond"):
        cols = max(2, math.ceil(math.sqrt(size+1)))
        q, r = divmod(rank, cols)
        x, y = -(q+1), r-(cols-1)/2
        return ((x-y)/math.sqrt(2), (x+y)/math.sqrt(2)) if shape == "diamond" else (x, y)
    if shape == "ring":
        a = math.tau*rank/max(1, size)
        radius = max(1., size/math.tau)
        return radius*math.cos(a), radius*math.sin(a)
    if shape == "spiral":
        a = rank * math.pi*(3-math.sqrt(5))
        return math.sqrt(rank+1)*math.cos(a), math.sqrt(rank+1)*math.sin(a)
    return 0., 0.


def leader_force(index, body, st, active, active_order, ranks):
    leader_index = st["leader_slot"]
    if index == leader_index or not active:
        return 0., 0.
    ax = ay = 0.
    leader = active.get(leader_index)
    shape = st["formation"]
    if leader is not None and (st["leader_strength"] or (shape != "none" and st["formation_strength"])):
        hx, hy = unit(leader.vx, leader.vy)
        if hx == hy == 0:
            hx = 1.
        if st["leader_strength"]:
            d = st["leader_distance"]
            dx, dy = _seek(body.x, body.y, leader.x-d*hx, leader.y-d*hy, st["arrival_radius"])
            ax += st["leader_strength"]*dx
            ay += st["leader_strength"]*dy
        if shape != "none" and st["formation_strength"]:
            rank = ranks[index] - (ranks[index] > ranks[leader_index])
            x, y = formation_offset(shape, rank, len(active)-1)
            scale = st["formation_spacing"]
            dx, dy = _seek(body.x, body.y, leader.x + scale*(x*hx-y*hy),
                          leader.y + scale*(x*hy+y*hx), st["arrival_radius"])
            ax += st["formation_strength"]*dx
            ay += st["formation_strength"]*dy
    rank = ranks[index]
    if st["chain_strength"] and rank:
        predecessor = active[active_order[rank-1]]
        hx, hy = unit(predecessor.vx, predecessor.vy)
        d = st["leader_distance"]
        dx, dy = _seek(body.x, body.y, predecessor.x-hx*d, predecessor.y-hy*d, st["arrival_radius"])
        ax += st["chain_strength"]*dx
        ay += st["chain_strength"]*dy
    return ax, ay


DEFAULT_ROUTE = ((.5,.50), (.25,.25), (.10,.50), (.25,.75), (.5,.50),
                 (.75,.25), (.90,.50), (.75,.75))


def pair(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} must be [x, y]")
    return tuple(number(v, label, minimum=0, maximum=1) for v in value)


class Route:
    def __init__(self, points, extent):
        if not isinstance(points, (list, tuple)) or not 2 <= len(points) <= 64:
            raise ValueError("sprite-group route needs 2..64 waypoints")
        points = [pair(p, "route point") for p in points]
        self.points = [(a*extent[0], b*extent[1]) for a, b in points]
        self.track = {}
        for loop in (False, True):
            ordered = self.points + (self.points[:1] if loop else [])
            total, edges = 0., []
            for (x, y), (tx, ty) in zip(ordered, ordered[1:]):
                length = math.hypot(tx-x, ty-y)
                if length:
                    edges.append((total, length, x, y, tx-x, ty-y))
                    total += length
            if not total:
                raise ValueError("sprite-group route must have nonzero length")
            self.track[loop] = (total, edges)

    def target(self, body, st, beat):
        loop = st["route_loop"]
        total, edges = self.track[loop]
        if st["route_mode"] == "ribbon":
            def nearest(e):
                start, length, x, y, dx, dy = e
                u = max(0, min(1, ((body.x-x)*dx+(body.y-y)*dy)/length**2))
                return (body.x-x-u*dx)**2+(body.y-y-u*dy)**2, start+length*u

            _, distance = min(map(nearest, edges))
            distance += st["route_lookahead"]
        else:
            distance = (beat*st["route_speed"]+st["route_phase"])*total
        distance = distance % total if loop else max(0, min(total, distance))
        for start, length, x, y, dx, dy in edges:
            if distance <= start+length:
                return x + dx*(distance-start)/length, y + dy*(distance-start)/length
        _, _, x, y, dx, dy = edges[-1]
        return x+dx, y+dy

    def force(self, body, st, beat):
        x, y = self.target(body, st, beat)
        ax, ay = _seek(body.x, body.y, x, y, st["arrival_radius"])
        return ax*st["route_strength"], ay*st["route_strength"]


@dataclass(frozen=True, slots=True)
class Obstacle:
    x: float
    y: float
    radius: float


def obstacles_from_config(rows, extent):
    if not isinstance(rows, list) or len(rows) > 40:
        raise ValueError("sprite-group obstacles must contain up to 40 circles")
    obs = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"center", "radius"}:
            raise ValueError("sprite-group obstacle needs center and radius")
        x, y = pair(row["center"], "obstacle center")
        radius = number(row["radius"], "obstacle radius", minimum=.005, maximum=2)
        obs.append(Obstacle(x*extent[0], y*extent[1], radius))
    return tuple(obs)


def avoidance_force(body, near, st, obstacles, index):
    ax = ay = 0.
    horizon, clearance = st["collision_horizon"], st["collision_radius"]
    if st["collision_strength"]:
        for _, other, dx, dy, _ in near:
            vx, vy = other.vx-body.vx, other.vy-body.vy
            v2 = vx*vx+vy*vy
            time = max(0, min(horizon, -(dx*vx+dy*vy)/v2)) if v2 else 0
            x, y = dx+time*vx, dy+time*vy
            distance = math.hypot(x, y)
            if distance < clearance:
                ox, oy = unit(-x, -y) if distance else unit(-vy, vx)
                if ox == oy == 0:
                    ox = 1 if index % 2 else -1
                force = st["collision_strength"]*(1-distance/clearance)*(1-time/(2*horizon))
                ax += force*ox
                ay += force*oy
    if st["obstacle_strength"]:
        for obs in obstacles:
            x, y = body.x-obs.x, body.y-obs.y
            vx, vy = body.vx, body.vy
            v2 = vx*vx+vy*vy
            t = max(0, min(st["obstacle_horizon"], -(x*vx+y*vy)/v2)) if v2 else 0
            x, y = x+vx*t, y+vy*t
            d = math.hypot(x, y)
            radius = obs.radius+st["obstacle_clearance"]
            if d < radius:
                ox, oy = unit(x, y) if d else unit(-vy, vx)
                if ox == oy == 0:
                    ox = 1 if index % 2 else -1
                v = st["obstacle_strength"]*(1-d/radius)
                ax += v*ox
                ay += v*oy
    return ax, ay


def mix_forces(steer, safety, maximum, mode):
    ax, ay = steer
    sx, sy = safety
    if not maximum:
        return ax+sx, ay+sy
    if mode == "priority":
        # Reserve budget for avoidance; general steering cannot cancel it.
        safety_norm = math.hypot(sx, sy)
        if safety_norm >= maximum:
            return sx*maximum/safety_norm, sy*maximum/safety_norm
        if safety_norm:
            dot = (ax*sx+ay*sy)/(safety_norm*safety_norm)
            if dot < 0:
                ax, ay = ax-dot*sx, ay-dot*sy
        steering_norm = math.hypot(ax, ay)
        if steering_norm > maximum-safety_norm:
            scale = (maximum-safety_norm)/steering_norm
            ax, ay = ax*scale, ay*scale
    ax, ay = ax+sx, ay+sy
    length = math.hypot(ax, ay)
    return (ax*maximum/length, ay*maximum/length) if length > maximum else (ax, ay)
