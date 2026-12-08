"""Bounded, replayable particle event graphs using the native emitter rasterizer."""
from bisect import bisect_left, bisect_right
from collections import Counter, OrderedDict
from colorsys import hsv_to_rgb, rgb_to_hsv
from dataclasses import dataclass, replace
import math
from random import Random
import re

from PIL import Image, ImageDraw

from .effects import alpha_scaled, transformed_bounds
from .io import fields, integer, number
from .modulation import RudimentModulations
from .particle_timing import EPSILON, schedule_particle_targets
from .sprite_animation import SpriteSheet
from .visual_style import VisualStyle

EVENTS = frozenset({"birth", "apex", "impact", "death"})
MAX_NODES = 16
MAX_GRAPH_DEPTH = 5
MAX_EVENT_TREE = 4096
MAX_WORK = 24_000


def _apex_age(vy, gravity, drag, life):
    if vy >= 0 or gravity <= 0 or gravity*life+vy*math.exp(-drag*life) < 0:
        return None
    if drag == 0:
        return -vy/gravity
    low, high = 0., life
    for _ in range(45):
        t = (low+high)/2
        if gravity*t+vy*math.exp(-drag*t) < 0:
            low = t
        else:
            high = t
    return (low+high)/2


def _pos(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} needs [x, y]")
    return tuple(number(x, label, minimum=-2, maximum=3) for x in value)


@dataclass(frozen=True)
class Child:
    event: str
    node: str
    inheritance: float


@dataclass(frozen=True)
class Node:
    name: str
    style: dict
    region: tuple
    motion: str
    centre: tuple
    turns: float
    contraction: float
    points: tuple
    arrival: float
    trail: tuple
    impact: float | None
    children: tuple
    mods: RudimentModulations
    live: object
    count_limit: int
    life_limit: float
    sprite: object
    sheet: SpriteSheet | None


@dataclass(frozen=True, slots=True)
class Particle:
    node: Node
    birth: float
    seed: int
    ordinal: int
    slot_birth: int
    style: dict
    position: tuple
    velocity: tuple
    point: tuple | None
    size: float
    angle: float
    phase: float
    colour: tuple
    pigment: tuple
    end: float

    def at(self, age, aspect):
        age = max(0., age)
        style, node = self.style, self.node
        drag = style["drag"]
        step = -math.expm1(-drag * age)/drag if drag else age
        acceleration_step = age * age / 2
        x, y = self.position
        vx, vy = self.velocity
        if node.motion in {"orbit", "vortex"}:
            cx, cy = node.centre
            angle = math.tau * node.turns * age
            falloff = math.exp(-node.contraction * age)
            c, s = math.cos(angle), math.sin(angle)
            dx, dy = (x-cx)/aspect, y-cy
            x = cx + aspect*falloff*(c*dx - s*dy)
            y = cy + falloff*(s*dx + c*dy)
        x += vx*step + style["wind"]*acceleration_step*aspect
        y += vy*step + style["gravity"]*acceleration_step
        if style["turbulence"]:
            t = style["turbulence_frequency"]*age
            delta = style["turbulence"]*min(age, 1.5)*.04
            x += aspect*delta*math.sin(t+self.phase)
            y += delta*math.cos(t+self.phase*1.3)
        if self.point is not None:
            u = min(1., age / (style["lifetime"]*node.arrival))
            u = u*u*(3-2*u)
            x += u*(self.point[0]-x)
            y += u*(self.point[1]-y)
        return x, y


class ParticleProgram:
    """Authored effect DAG. The cache only memoizes independent root trees."""

    def __init__(self, owner, config):
        from .particle_engine import MAX_ACTIVE, PARAMETERS, _validated_style

        self.owner, self.project = owner, owner.project
        self.aspect = owner.size[1]/owner.size[0]
        fields(config, {"root", "nodes", "schedule", "max_active"}, "particle program")
        self.maximum = integer(config.get("max_active", MAX_ACTIVE), "program maximum active",
                               minimum=1, maximum=MAX_ACTIVE)
        self.root = config.get("root", "root")
        definitions = config.get("nodes")
        if (not isinstance(self.root, str) or not isinstance(definitions, dict) or self.root not in definitions
                or not 1 <= len(definitions) <= MAX_NODES or any(
                    not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name)
                    for name in definitions)):
            raise ValueError("Particle program needs a root and 1–16 named nodes")
        self.nodes = {}
        self._cache = OrderedDict()
        self._cache_weight = 0
        assets = []
        asset_pixels = 0
        for name, spec in definitions.items():
            fields(spec, {"style", "region", "motion", "trail", "impact_y", "children", "modulations",
                          "particle_sprite", "sprite_animation", "live_modulations"}, "particle program node")
            raw_style = spec.get("style", {})
            if not isinstance(raw_style, dict):
                raise ValueError("Particle node style must be an object")
            validated = _validated_style(raw_style)
            style = {key: validated[key] for key in raw_style}
            region = spec.get("region", {})
            fields(region, {"shape", "radius", "radius_y"}, "particle birth region")
            shape = region.get("shape", "point")
            if shape not in ("point", "disc", "ring", "line", "box"):
                raise ValueError("Particle region shape must be point, disc, ring, line or box")
            rx = number(region.get("radius", 0), "particle region radius", minimum=0, maximum=2)
            ry = number(region.get("radius_y", rx*self.aspect if shape in ("disc", "ring") else rx),
                        "particle region y radius", minimum=0, maximum=2)
            # Circular defaults express their radius in viewport-height units.
            if "radius_y" not in region and shape in ("ring", "disc"):
                ry = rx
                rx *= self.aspect
            motion = spec.get("motion", {})
            fields(motion, {"kind", "centre", "turns", "contraction", "points", "arrival"}, "particle path")
            motion_kind = motion.get("kind", "ballistic")
            if motion_kind not in ("ballistic", "orbit", "vortex", "target"):
                raise ValueError("Particle path must be ballistic, orbit, vortex or target")
            centre = _pos(motion.get("centre", [.5, .5]), "orbit centre")
            turns = number(motion.get("turns", 1), "orbit turns per second", minimum=-12, maximum=12)
            contraction = number(motion.get("contraction", .4 if motion_kind == "vortex" else 0),
                                 "orbit contraction", minimum=-1, maximum=12)
            points = motion.get("points", [])
            if (not isinstance(points, list) or len(points) > 4096 or
                    (motion_kind == "target") != bool(points)):
                raise ValueError("A target path needs 1–4096 ordered positions")
            points = tuple(_pos(pt, "target position") for pt in points)
            arrival = number(motion.get("arrival", .8), "target arrival", minimum=.01, maximum=1)
            trail = spec.get("trail", {})
            fields(trail, {"seconds", "samples", "opacity", "width"}, "particle path trail")
            trail_style = (number(trail.get("seconds", 0), "trail seconds", minimum=0, maximum=3),
                           integer(trail.get("samples", 6), "trail samples", minimum=2, maximum=20),
                           number(trail.get("opacity", .5), "trail opacity", minimum=0, maximum=1),
                           number(trail.get("width", .45), "trail width", minimum=.05, maximum=8))
            impact = (number(spec["impact_y"], "particle impact plane", minimum=0, maximum=1)
                      if "impact_y" in spec else None)
            if impact is not None and motion_kind != "ballistic":
                raise ValueError("Impact planes require a ballistic path")
            children = spec.get("children", [])
            if not isinstance(children, list) or len(children) > 8:
                raise ValueError("A particle node supports up to eight child links")
            links = []
            for child in children:
                fields(child, {"event", "node", "inherit_velocity"}, "particle event link")
                event, target = child.get("event"), child.get("node")
                if not isinstance(event, str) or event not in EVENTS or not isinstance(target, str) or target not in definitions:
                    raise ValueError("Particle child link needs a valid event and declared node")
                if event in {"apex", "impact"} and motion_kind != "ballistic":
                    raise ValueError("Apex and impact events require ballistic motion")
                if event == "impact" and impact is None:
                    raise ValueError("Impact event requires impact_y")
                links.append(Child(event, target, number(child.get("inherit_velocity", 0),
                                                         "inherited velocity", minimum=-2, maximum=2)))
            mods = RudimentModulations(self.project, spec.get("modulations", []), owner.context_at)
            for driver in mods.drivers:
                if driver.scope != "style" or driver.property not in PARAMETERS:
                    raise ValueError("Particle node modulation needs an existing numeric style target")
            self.project.inputs.extend(mods.files)
            live = None
            if "live_modulations" in spec:
                from .particle_live_controls import LiveParticleControls

                live = LiveParticleControls(self.project, spec["live_modulations"], owner.context_at)
                self.project.inputs.extend(live.files)
                if not live.enabled:
                    live = None
                if impact is not None and any(isinstance(row.get("target"), str) and
                        row["target"] in {"style.path_y", "style.path_rotation", "style.path_scale"}
                        for row in spec["live_modulations"]):
                    raise ValueError("Impact-plane particles cannot move vertically off the physical plane via live pose")
            count_limit = self._upper("burst_count", style, mods, PARAMETERS["burst_count"][1])
            life_limit = self._upper("lifetime", style, mods, PARAMETERS["lifetime"][1])
            sprite = sheet = None
            if "particle_sprite" in spec:
                ref = self.project.ref(spec["particle_sprite"])
                assets.append(ref)
                with Image.open(ref["path"]) as image:
                    asset_pixels += image.width*image.height
                    if asset_pixels > 33_554_432:
                        raise ValueError("Particle node artwork exceeds the shared 32-megapixel budget")
                    if "sprite_animation" in spec:
                        sheet = SpriteSheet(image, spec["sprite_animation"], min_cell=2, max_cell=1024)
                    elif any(not 2 <= side <= 1024 for side in image.size):
                        raise ValueError("Particle node sprite must be between 2 and 1024 px per side")
                    else:
                        sprite = image.convert("RGBA")
                        if not sprite.getchannel("A").getbbox():
                            raise ValueError("Particle node sprite has no visible pixels")
            elif "sprite_animation" in spec:
                raise ValueError("Particle node sprite_animation needs particle_sprite")
            self.nodes[name] = Node(name, style, (shape, rx, ry), motion_kind, centre, turns, contraction,
                                    points, arrival, trail_style, impact, tuple(links), mods, live,
                                    round(count_limit), life_limit, sprite, sheet)

        schedule = config.get("schedule")
        fields(schedule, {"beats", "rate", "cue_labels", "grid", "signal", "clock", "lead_seconds", "quantize",
                          "align_event"}, "particle program schedule")
        sources = [k for k in ("beats", "rate", "cue_labels", "grid", "signal") if k in schedule]
        if len(sources) != 1:
            raise ValueError("Choose one particle schedule: beats, grid, signal, rate or cue_labels")
        if sources[0] == "rate" and set(schedule) != {"rate"}:
            raise ValueError("Continuous particle schedules use rate only")
        self.rate = number(schedule["rate"], "program rate", minimum=.01, maximum=240) if "rate" in schedule else None
        if self.rate is not None:
            # A native numeric modulator must combine against the authored schedule rate.
            owner.base["rate"] = self.rate
        self.rate_modulated = self.rate is not None and any(
            driver.target == "style.rate" for driver in (*owner.mods.drivers, *self.nodes[self.root].mods.drivers))
        if schedule.get("align_event") in ("apex", "death"):
            self._validate_alignment(schedule["align_event"])
        self.root_marks = schedule_particle_targets(schedule, owner, self._event_lead) if self.rate is None else ()
        self.roots = tuple(mark.launch for mark in self.root_marks)
        self.target_marks = tuple(sorted(self.root_marks,key=lambda mark: mark.target))
        self.target_times = tuple(mark.target for mark in self.target_marks)
        cost, horizon, seen = self._audit(self.root, (), force_one=self.rate is not None)
        if seen != self.nodes.keys():
            raise ValueError("Particle program contains nodes unreachable from root")
        if cost > MAX_EVENT_TREE or horizon > 30:
            raise ValueError("Particle program exceeds the per-event tree or 30-second history budget")
        self.horizon = horizon
        if self.rate is not None:
            roots_in_window = math.ceil(horizon * (240 if self.rate_modulated else self.rate))+2
        else:
            roots_in_window = max((i-bisect_left(self.roots, t-horizon)+1
                                   for i, t in enumerate(self.roots)), default=0)
        if cost * roots_in_window > MAX_WORK:
            raise ValueError("Particle program could exceed its bounded active-history budget")
        self.evidence = dict(nodes=list(self.nodes), root=self.root, schedule=schedule,
                             max_program_particles=cost, history_seconds=horizon, assets=assets,
                             node_modulations={name: node.mods.evidence for name, node in self.nodes.items()
                                               if node.mods.drivers},
                             live_modulations={name: node.live.evidence for name, node in self.nodes.items()
                                               if node.live is not None},
                             scheduled_targets=len(self.target_marks),
                             policy="exact-clock scheduled roots, seeded analytic trajectories, bounded child DAG")

    def _upper(self, key, style, mods, maximum):
        # A modulator's bound may combine with a base value. Validation below
        # supplies the safe, public limit, not an optimistic authored average.
        drivers = [driver for driver in mods.drivers if driver.target == f"style.{key}"]
        if drivers:
            return maximum
        if key in style:
            return style[key]
        if any(driver.target == f"style.{key}" for driver in self.owner.mods.drivers):
            return maximum
        return self.owner.base[key]

    def _audit(self, name, stack, *, force_one=False):
        if name in stack or len(stack) >= MAX_GRAPH_DEPTH:
            raise ValueError("Particle program child graph must be acyclic and at most five nodes deep")
        node = self.nodes[name]
        count, span, seen = 1, 0., {name}
        for link in node.children:
            cost, horizon, downstream = self._audit(link.node, (*stack, name))
            count += cost
            span = max(span, horizon)
            seen |= downstream
            if count > MAX_EVENT_TREE:
                raise ValueError("Particle program exceeds the per-event tree budget")
        return count * (1 if force_one else node.count_limit), node.life_limit+span, seen

    def _validate_alignment(self, kind):
        node = self.nodes[self.root]
        if not any(link.event == kind for link in node.children):
            raise ValueError(f"align_event {kind!r} needs a matching root child link")
        if node.impact is not None:
            raise ValueError("Impact planes can end flight early and cannot be used with align_event")
        if kind == "apex":
            if node.motion != "ballistic":
                raise ValueError("Apex alignment needs ballistic motion")
            if node.live and any(row.get("target") in {"style.path_y", "style.path_rotation", "style.path_scale"}
                                 for row in node.live.evidence):
                raise ValueError("Live vertical pose can move the visible apex away from the beat")

    def _event_lead(self, kind, target):
        style = self._style(self.nodes[self.root], target)
        if kind == "death":
            return style["lifetime"]
        if any(style[key] for key in ("spread", "speed_variance", "turbulence")):
            raise ValueError("Apex alignment needs an unperturbed ballistic launch with no spread or speed variance")
        vy = style["speed"]*math.sin(math.radians(style["direction"]))
        age = _apex_age(vy, style["gravity"], style["drag"], style["lifetime"])
        if age is None:
            raise ValueError("Apex alignment needs a rising particle that reaches its apex during its lifetime")
        return age

    @staticmethod
    def _seed(seed, event, ordinal):
        from .particle_engine import _hash_seed
        return _hash_seed(seed, event, ordinal)

    def _ctx(self, when):
        p = self.project
        frame = max(0, min(p.frame_count-1, math.floor(when*p.fps+EPSILON)))
        return frame, self.owner.context_at(frame)

    def _style(self, node, when):
        from .particle_engine import INTEGER_PARAMETERS, PARAMETERS
        frame, ctx = self._ctx(when)
        base, _, _ = self.owner._parameters_at(frame)
        style, _, _ = node.mods.apply(ctx, {**base, **node.style}, {})
        for key, (lo, hi, _) in PARAMETERS.items():
            value = number(style[key], f"particle program {key}", minimum=lo, maximum=hi)
            style[key] = round(value) if key in INTEGER_PARAMETERS else value
        return style

    def _root_events(self, low, high):
        if self.rate is None:
            a, b = bisect_left(self.roots, low-EPSILON), bisect_right(self.roots, high)
            return [(n, self.roots[n]) for n in range(a, b)]
        if not self.rate_modulated:
            a, b = math.ceil(low*self.rate-EPSILON), math.floor(high*self.rate+EPSILON)
            return [(n, n/self.rate) for n in range(a, b+1)]
        # Fixed time lattice keeps stochastic-rate sampling independent of video FPS.
        a, b = math.ceil(low*120-EPSILON), math.floor(high*120+EPSILON)
        result = []
        for tick in range(a, b+1):
            when = tick/120
            style = self._style(self.nodes[self.root], when)
            expectation = min(240, style["rate"])/120
            whole = int(expectation)
            count = whole + int(Random(self._seed(style["seed"], tick, 0)).random() < expectation-whole)
            result.extend((tick*3+i, when) for i in range(count))
        return result

    def _new_particle(self, node, when, seed, ordinal, root_id, style, parent, inherited):
        rng = Random(seed)
        position = parent if parent is not None else (style["emitter_x"], style["emitter_y"])
        x, y = position
        shape, rx, ry = node.region
        phase = math.tau*rng.random()
        if shape in ("ring", "disc"):
            r = math.sqrt(rng.random()) if shape == "disc" else 1.
            x += rx*r*math.cos(phase)
            y += ry*r*math.sin(phase)
        elif shape == "line":
            delta = rng.uniform(-1, 1)
            x, y = x+rx*delta, y+ry*delta
        elif shape == "box":
            x, y = x+rx*rng.uniform(-1, 1), y+ry*rng.uniform(-1, 1)
        theta = math.radians(style["direction"]+rng.uniform(-.5, .5)*style["spread"])
        speed = style["speed"]*(1+rng.uniform(-1, 1)*style["speed_variance"])
        vx, vy = speed*math.cos(theta)*self.aspect+inherited[0], speed*math.sin(theta)+inherited[1]
        base_rgb = style["colour"] if rng.random() >= .25 else style["secondary_colour"]
        h, s, v = rgb_to_hsv(*(x/255 for x in base_rgb[:3]))
        rgb = tuple(round(c*255) for c in hsv_to_rgb((h+style["hue"]/360)%1,
                         min(1, s*style["saturation"]), min(1, v*style["brightness"])))
        return Particle(node, when, seed, ordinal, root_id, style, (x, y), (vx, vy),
                        node.points[ordinal % len(node.points)] if node.points else None,
                        style["size"]*rng.uniform(.7, 1.3),
                        style["rotation"]+style["rotation_randomness"]*rng.random(), phase,
                        (*rgb, base_rgb[3]), base_rgb, style["lifetime"])

    def _ballistic_events(self, particle):
        life = particle.end
        node = particle.node
        vy = particle.velocity[1]
        gravity, drag = particle.style["gravity"], particle.style["drag"]
        apex = _apex_age(vy, gravity, drag, life)
        impact = None
        if node.impact is not None:
            low = apex or 0.
            # Bracket the first downward crossing, including visibly turbulent arcs.
            prev_y = particle.at(low, self.aspect)[1]
            for k in range(1, 17):
                high = low+(life-low)*k/16
                y = particle.at(high, self.aspect)[1]
                if prev_y <= node.impact < y:
                    left, right = low+(life-low)*(k-1)/16, high
                    for _ in range(40):
                        mid = (left+right)/2
                        if particle.at(mid, self.aspect)[1] <= node.impact:
                            left = mid
                        else:
                            right = mid
                    impact = (left+right)/2
                    break
                prev_y = y
        return apex, impact

    def _tree(self, root_id, when):
        if root_id in self._cache:
            self._cache.move_to_end(root_id)
            return self._cache[root_id]
        particles, events = [], []
        root_count = 0

        def spawn(name, when, seed, origin=None, inherited=(0., 0.), *, single=False, is_root=False):
            nonlocal root_count
            node = self.nodes[name]
            mark = self.root_marks[root_id] if is_root and self.root_marks else None
            style = self._style(node, mark.target if mark is not None and mark.event else when)
            count = 1 if single else style["burst_count"]
            if mark is not None and count:
                count = max(1, round(count*mark.accent))
            if is_root:
                root_count = count
            for ordinal in range(count):
                actor = self._new_particle(node, when, self._seed(seed, ordinal, style["seed"]),
                                           ordinal, root_id, style, origin, inherited)
                apex, impact = self._ballistic_events(actor) if (
                    node.impact is not None or any(link.event == "apex" for link in node.children)) else (None, None)
                if impact is not None:
                    actor = replace(actor, end=impact)
                particles.append(actor)
                for i, link in enumerate(node.children):
                    age = {"birth": 0., "apex": apex, "impact": impact,
                           "death": actor.end if impact is None else None}[link.event]
                    if age is None or age > actor.end+EPSILON:
                        continue
                    pose = self._live(actor, age)[1] if actor.node.live is not None else None
                    point = self._position(actor, age, pose)
                    before_age, after_age = max(0., age-1e-4), age+1e-4
                    # Do not convert a frame-addressed pose discontinuity into an
                    # unbounded velocity impulse. Inherit the physical tangent.
                    prev = self._position(actor, before_age, pose)
                    later = self._position(actor, after_age, pose)
                    inherit = tuple((b-a)*link.inheritance/(after_age-before_age) for a,b in zip(prev, later))
                    events.append((when+age, link.event))
                    spawn(link.node, when+age, self._seed(actor.seed, i, ordinal), point, inherit)

        spawn(self.root, when, self._seed(self.owner.base["seed"], root_id, 0),
              single=self.rate is not None, is_root=True)
        result = tuple(particles), tuple(events), root_count
        cost = max(1, len(particles)+len(events))
        self._cache[root_id] = result
        self._cache_weight += cost
        while self._cache_weight > MAX_WORK:
            _, (popped_particles, popped_events, _) = self._cache.popitem(last=False)
            self._cache_weight -= max(1, len(popped_particles)+len(popped_events))
        return result

    def _live(self, actor, age, frame=None):
        live = actor.node.live
        if live is None:
            return actor.style, None, {}
        if frame is None:
            frame = self._ctx(actor.birth+age)[0]
        # The live controls combine against the authored trail's own neutral values.
        return live.sample(frame, {**actor.style, "trail_opacity": actor.node.trail[2],
                                   "trail_width": actor.node.trail[3]})

    def _position(self, actor, age, pose=None):
        point = actor.at(age, self.aspect)
        if pose is not None:
            from .particle_live_controls import transform_position

            centre = actor.node.centre if actor.node.motion in {"orbit","vortex"} else actor.position
            return transform_position(point, centre, pose, self.aspect)
        return point

    def _appearance(self, actor, age, st, pose):
        u = age/st["lifetime"]
        alpha = st["opacity"]*actor.colour[3]/255
        if st["fade_in"]:
            alpha *= min(1, (age+.5/self.project.fps)/(st["fade_in"]*st["lifetime"]))
        if st["fade_out"]:
            alpha *= min(1, (1-u)/st["fade_out"])
        if st["pulse_frequency"]:
            alpha *= 1-st["pulse_amount"]*(.5-.5*math.cos(math.tau*st["pulse_frequency"]*age))
        size = min(256, max(1, actor.size*(st["size"]/actor.style["size"])*max(.15, 1+age*st["size_growth"])))
        angle = actor.angle+(st["rotation"]-actor.style["rotation"])+st["spin"]*age
        colour = actor.colour[:3]
        if any(st[x] != actor.style[x] for x in ("hue","saturation","brightness")):
            h,s,v = rgb_to_hsv(*(x/255 for x in actor.pigment[:3]))
            colour = tuple(round(c*255) for c in hsv_to_rgb((h+st["hue"]/360)%1,
                           min(1,s*st["saturation"]),min(1,v*st["brightness"])))
        return (*self._position(actor, age, pose), size, angle, alpha, colour, age)

    def _trail(self, draw, actor, age, info, style):
        span, samples, strength, scale = actor.node.trail
        strength, scale = style.get("trail_opacity", strength), style.get("trail_width", scale)
        opacity, size, colour = info[4], info[2], info[5]
        if not span or not age or not opacity or not strength:
            return
        a = max(0., age-span)
        w, h = self.owner.size
        pts = []
        for i in range(samples+1):
            t = a+(age-a)*i/samples
            pose = self._live(actor,t)[1] if actor.node.live is not None else None
            x,y = self._position(actor,t,pose)
            pts.append((round(x*(w-1)),round(y*(h-1))))
        for i, (p, q) in enumerate(zip(pts, pts[1:]), start=1):
            z = i/samples
            draw.line((p,q), fill=(*colour, round(255*opacity*strength*z)),
                      width=max(1, round(size*scale*z*self.owner.raster_scale)))

    def draw(self, canvas, ctx):
        owner = self.owner
        now = ctx.output_seconds
        previous = now-1/self.project.fps
        viewport = Image.new("RGBA", owner.size)
        trail_plane = Image.new("RGBA", owner.size)
        ink = ImageDraw.Draw(trail_plane)
        events, cells, active = Counter(), Counter(), Counter()
        dropped = births = total = 0
        pending = []
        live_reports = {}
        # Evaluate one extra frame's worth so reports include events between video samples.
        for root, when in self._root_events(max(0., now-self.horizon-1/self.project.fps), now+EPSILON):
            if self.rate is not None:
                p = self.project
                source = p.start_sample/p.sample_rate + when % float(p.slice_duration)
                if not owner.start <= source < owner.end:
                    continue
            particles, triggers, count = self._tree(root, when)
            if previous+EPSILON < when <= now+EPSILON:
                births += count
            events.update(event for t,event in triggers if previous+EPSILON < t <= now+EPSILON)
            for actor in particles:
                age = now-actor.birth
                if age < -EPSILON or age >= actor.end-EPSILON:
                    continue
                if total >= self.maximum:
                    dropped += 1
                    continue
                age = max(0., age)
                style, pose, report = self._live(actor, age, ctx.frame)
                if report:
                    live_reports.setdefault(actor.node.name, report)
                info = self._appearance(actor, age, style, pose)
                self._trail(ink, actor, age, info, style)
                pending.append((actor, info, style))
                active[actor.node.motion] += 1
                total += 1
        viewport.alpha_composite(trail_plane)
        for actor, info, style in pending:
            sprite = actor.node.sprite
            offset = style.get("sprite_frame_offset", 0)
            if actor.node.sheet is not None:
                loop = actor.node.sheet.loop
                index = loop.index(loop.beat(ctx, self.project.clock), slot=actor.ordinal, birth=actor.slot_birth, seed=actor.seed, offset=offset)
                cells[str(index)] += 1
                sprite = actor.node.sheet.cell(index)
            parent_cell = None
            if sprite is None and owner.sprite_loop:
                loop = owner.sprite_loop
                parent_cell = loop.index(loop.beat(ctx, self.project.clock), slot=actor.ordinal, birth=actor.slot_birth, seed=actor.seed, offset=offset)
                cells[str(parent_cell)] += 1
            owner._stamp(viewport, info, style, cell=parent_cell, sprite_override=sprite)
        _, visual, mods = owner._parameters_at(ctx.frame)
        if visual:
            viewport = VisualStyle(visual).apply(viewport)
        if owner.opacity != 1:
            viewport = alpha_scaled(viewport, owner.opacity)
        canvas.alpha_composite(viewport, owner.bounds[:2])
        a = bisect_right(self.target_times, previous+EPSILON)
        b = bisect_right(self.target_times, now+EPSILON)
        owner.frame_report = dict(kind="particle-emitter", program=True, type=owner.kind, frame=ctx.frame,
                                  births=births, active=total, active_paths=dict(active), events=dict(events),
                                  beat_targets=[mark.report() for mark in self.target_marks[a:b]],
                                  live_modulations=live_reports,
                                  animation_cells=dict(cells), dropped_due_to_cap=dropped, modulations=mods,
                                  viewport=list(owner.bounds), raster_scale=owner.raster_scale)
        if viewport.getchannel("A").getbbox():
            return transformed_bounds(viewport, *owner.bounds[:2])
        return None

    def close(self):
        self._cache.clear()
        self._cache_weight = 0
        for node in self.nodes.values():
            if node.live is not None:
                node.live.clear()
            if node.sprite is not None:
                node.sprite.close()
            if node.sheet is not None:
                node.sheet.close()
