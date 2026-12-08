"""Seeded local-neighbour sprite motion evaluated on a fixed output-time grid."""

from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass, replace
from fractions import Fraction
import math
from random import Random
from types import SimpleNamespace

from PIL import Image

from .effects import alpha_scaled
from .io import fields, integer, number, rectangle
from .sprite_behaviours import (
    BASE_PROFILES, DEFAULT_ROUTE, MODES, Neighborhood, RECIPES, Route, avoidance_force, field_force,
    leader_force, mix_forces, obstacles_from_config, phase_step, preset, social_force, target_force,
    unit as _unit, vicsek_noise,
)
from .sprite_group_controls import (
    Controls, PREY, PREDATOR, SCHEDULER, defaults, individual_bindings, overrides, with_assets,
)
from .sprite_cues import SpriteCues
from .sprite_animation import SpriteSheet
from .transforms import place_rgba


STEP_HZ = 60
DT = 1 / STEP_HZ
@dataclass(frozen=True, slots=True)
class Body:
    x: float
    y: float
    vx: float
    vy: float
    phase: float = 0
    spin: float = 0
    oscillator: float = 0


@dataclass(frozen=True, slots=True)
class Predator:
    event: int
    birth: float
    body: Body
    lifetime: float | None = None
    slot: int = 0


@dataclass(frozen=True, slots=True)
class State:
    bodies: tuple[Body, ...]
    predators: tuple[Predator, ...]
    beat: float
    cadence: float | None = None
    trigger: bool = False
    last_spawn: float = -math.inf
    next_event: int = 0
    cadence_origin: float | None = None
    grid_watermark: int | None = None


def _reflect(x, v, limit):
    # Reflect overshoot as well as velocity, even for extremely narrow viewports.
    phase = x % (2 * limit)
    if phase == 0:
        return 0., abs(v)
    if phase == limit:
        return limit, -abs(v)
    return (phase, v) if phase < limit else (2 * limit - phase, -v)


def _facing(body, offset, enabled):
    # Canvas y increases downwards; place_rgba takes CCW-positive angles.
    return math.degrees(-math.atan2(body.vy, body.vx)) - offset if enabled else 0.


class SpriteGroupLayer:
    """A bounded boid simulation. Checkpoints only accelerate exact replay."""

    motion = None

    def __init__(self, project, cfg, context_at):
        fields(cfg, {"id", "type", "mode", "asset", "variants", "bounds", "count", "width",
                     "seed", "opacity", "orient_to_motion", "heading_offset", "perception_radius",
                     "separation_radius", "controls", "modulations", "individuals", "predator",
                     "start_seconds", "end_seconds", "cue_labels", "route", "obstacles",
                     "cue_file", "cue_actions", "sprite_animation"}, "sprite-group")
        self.cfg, self.id, self.project = cfg, cfg["id"], project
        self.frame_report = None
        self.mode = cfg.get("mode", "flock")
        if not isinstance(self.mode, str) or self.mode not in MODES:
            raise ValueError(f"Unknown sprite-group mode: {self.mode}. Choose one of {MODES}")
        self.seed = integer(cfg.get("seed", 0), "sprite-group seed")
        self.bounds = rectangle(cfg.get("bounds", [0, 0, project.width, project.height]),
                                "sprite-group bounds", project.width, project.height)
        span_x, span_y = self.bounds[2] - self.bounds[0], self.bounds[3] - self.bounds[1]
        self.unit_size = min(span_x, span_y)
        if self.unit_size < 1:
            raise ValueError("sprite-group bounds must span at least one pixel on each axis")
        self.extent = (span_x / self.unit_size, span_y / self.unit_size)
        self.route = Route(cfg.get("route", DEFAULT_ROUTE), self.extent)
        self.obstacles = obstacles_from_config(cfg.get("obstacles", []), self.extent)
        self.start = number(cfg.get("start_seconds", 0), "sprite-group start_seconds", minimum=0)
        self.end = number(cfg["end_seconds"], "sprite-group end_seconds", minimum=self.start) if (
            "end_seconds" in cfg) else math.inf
        cues = cfg.get("cue_labels")
        if "cue_labels" in cfg and (not isinstance(cues, list) or any(type(x) is not str for x in cues)):
            raise ValueError("sprite-group cue_labels must be a list of strings")
        self.cues = frozenset(cues) if cues is not None else None

        variants = self._references(project, cfg["asset"], cfg.get("variants", []))
        prey = with_assets(PREY, len(variants))
        authored = cfg.get("controls", {})
        verified = overrides(authored, prey, "group")
        styles = {**defaults(prey), **self._preset(verified.get("mode", self.mode))}
        legacy = {k: cfg[k] for k in ("count", "width", "opacity", "orient_to_motion", "heading_offset",
                                      "perception_radius", "separation_radius") if k in cfg}
        styles.update(overrides(legacy, prey, "group"))
        styles.update(verified)
        self.authored = set(legacy) | set(verified)
        if "separation_radius" not in self.authored:
            styles["separation_radius"] = min(styles["separation_radius"], styles["perception_radius"])
        if styles["separation_radius"] > styles["perception_radius"]:
            raise ValueError("separation_radius must not exceed perception_radius")
        self.controls = styles
        self.asset = variants[0]
        self.variants = variants[1:]
        self.sprites = [self._load(ref, styles["width"], cfg.get("sprite_animation")) for ref in variants]
        self.modulations = Controls(project, cfg.get("modulations", []), self._context, prey, "style.")
        self.individuals = individual_bindings(project, cfg.get("individuals", []), self._context,
                                               {k: v for k, v in prey.items() if k != "count"},
                                               "style.", 160)
        self.predator = None
        pg = None
        self.pred_sprites = []
        self.pred_assets = []
        self.pred_parts = {}
        self.pred_controls = None
        self.variable_cadence = False
        self.legacy_pred_speed = True
        self.stable_grid_ids = True
        if "predator" in cfg:
            pred = cfg["predator"]
            fields(pred, {*PREDATOR, "asset", "variants", "modulations", "individuals", "sprite_animation"}, "sprite-group predator")
            self.pred_assets = self._references(project, pred.get("asset"), pred.get("variants", []))
            pg = with_assets(PREDATOR, len(self.pred_assets))
            styles = defaults(pg)
            styles.update(width=min(self.controls["width"] * 1.75, 512),
                          heading_offset=self.controls["heading_offset"],
                          opacity=self.controls["opacity"], orient_to_motion=self.controls["orient_to_motion"])
            styles.update(overrides({k: v for k, v in pred.items() if k in pg}, pg, "predator"))
            self.predator = styles
            rows = pred.get("modulations", [])
            self.pred_controls = Controls(project, rows, self._context, pg, "predator.")
            targets = {row["target"] for row in rows}
            self.variable_cadence = bool(targets & {"predator.every_beats", "predator.phase_beat"})
            self.stable_grid_ids = (styles["spawn_mode"] == "beat" and styles["spawn_count"] == 1
                                    and not targets & {"predator.spawn_mode", "predator.spawn_count"})
            self.legacy_pred_speed = "speed" not in pred and "predator.speed" not in targets
            self.pred_parts = individual_bindings(project, pred.get("individuals", []), self._context,
                                                  {k: v for k, v in pg.items() if k not in SCHEDULER},
                                                  "predator.", 8)
            if "sprite_animation" in pred and not self.pred_assets:
                raise ValueError("Predator sprite animation needs an asset")
            self.pred_sprites = [
                self._load(ref, styles["width"], pred.get("sprite_animation")) for ref in self.pred_assets
            ]
        self.cue_program = SpriteCues(project, cfg, prey, pg)
        self.variable_cadence |= self.cue_program.uses_cadence
        self.stable_grid_ids &= not (self.cue_program.uses_spawn or self.cue_program.switches_spawn)
        theta = Random(self.seed).random() * math.tau
        rng = Random(self.seed)
        rng.random()
        self.birth_noise = []
        base_mode = self.mode if self.mode in BASE_PROFILES else RECIPES[self.mode][0]
        for _ in range(160):
            x, y = rng.uniform(-1, 1), rng.uniform(-1, 1)
            heading = rng.uniform(-1, 1) if base_mode == "school" else rng.random() * 2 - 1
            phase = rng.random() * math.tau
            self.birth_noise.append((x, y, heading, phase))
        self.school_heading = theta
        self._control_tick = None
        self._rasters = OrderedDict()
        self._initial = self._start_state()
        self._latest = (0, self._initial)
        self._checkpoints = OrderedDict()
        self._checkpoint_ticks = []

    @staticmethod
    def _references(project, main, variants):
        if not isinstance(variants, list) or len(variants) > 7:
            raise ValueError("sprite-group variants must be a list of up to seven pinned sprites")
        return [project.ref(ref) for ref in ([main] if main is not None else []) + variants]

    @staticmethod
    def _load(ref, width, animation):
        with Image.open(ref["path"]) as source:
            if animation is not None:
                return SpriteSheet(source, animation, max_cell=1024)
            # place_rgba rotates about the centre; constrain output, not just x.
            height = source.height * width / source.width
            if width * width + height * height > 1024**2:
                raise ValueError("sprite-group sprite exceeds the rotated sample budget")
            raster = source.convert("RGBA")
            if not raster.getchannel("A").getbbox():
                raise ValueError("sprite-group asset is fully transparent")
            # Work from small, aspect-preserving sprites instead of resampling
            # an arbitrarily large image for every individual on every frame.
            return raster.resize(
                (max(1, round(width)), max(1, round(height))), Image.Resampling.LANCZOS)

    _preset = staticmethod(preset)

    @classmethod
    def _profile(cls, style, before, protected):
        if "mode" not in style or style["mode"] == before:
            return style
        # Reset old recipe-only defaults as well as applying new ones. Do
        # not touch parameters explicitly set by the author or a driver.
        old, new = cls._preset(before), cls._preset(style["mode"])
        result = dict(style)
        for key in old.keys() | new.keys():
            if key not in protected:
                result[key] = new[key] if key in new else PREY[key]["default"]
        return result

    def _context(self, tick):
        frame = Fraction(tick * self.project.fps, STEP_HZ)
        seconds = self.project.source_time(frame)
        cue, enters = None, False
        if self.cue_program.events:
            t = Fraction(tick, STEP_HZ)
            old = Fraction(tick-1, STEP_HZ)
            elapsed = self.project.slice_duration
            starts = not tick or t // elapsed != old // elapsed
            previous = (self.project.start_sample/self.project.sample_rate if starts else
                        self.project.source_time(frame-Fraction(self.project.fps, STEP_HZ)))
            cue, enters = self.cue_program.at(seconds, previous, restarted=starts)
        return SimpleNamespace(frame=tick, source_seconds=seconds, output_seconds=tick/STEP_HZ,
                               beat=self.project.continuous_beat(frame), cue=cue, cue_enters=enters)

    def _style(self, tick):
        return self._at(tick)[0:2]

    def _at(self, tick):
        if tick == self._control_tick:
            return self._control_value
        context = self._context(tick)
        cue = context.cue
        cue_group = cue.style if cue is not None else {}
        before = self._profile({**self.controls, **cue_group}, self.controls["mode"],
                               self.authored | set(cue_group)) if cue_group else self.controls
        group, report = self.modulations.sample(context, before)
        group = self._profile(group, before["mode"], self.authored | set(cue_group) | {key[6:] for key in report})
        predator = None
        if self.pred_controls is not None:
            cue_predator = cue.predator if cue is not None else {}
            before = {**self.predator, **cue_predator} if cue_predator else self.predator
            predator, notes = self.pred_controls.sample(context, before)
            report = {**report, **notes}
            if self.legacy_pred_speed and "speed" not in cue_predator:
                predator = {**predator, "speed": group["predator_speed"]}
        self._control_tick = tick
        self._control_value = group, report, predator, context
        return self._control_value

    def _individual(self, index, base, bank, context):
        cue = context.cue
        cue_parts = (cue.individuals if bank is self.individuals else cue.predator_individuals) if cue else {}
        timed = cue_parts.get(index)
        if index not in bank and timed is None:
            return base, {}
        changes, drivers = bank.get(index, ({}, None))
        changes = {**changes, **timed} if timed is not None else changes
        style = {**base, **changes}
        style, report = drivers.sample(context, style) if drivers is not None else (style, {})
        if "mode" in base and style["mode"] != base["mode"]:
            # Keep explicit shared controls/drivers when changing only the
            # individual's preset rather than its authored coefficients.
            group_keys = {key[6:] for key in self._control_value[1] if key.startswith("style.")}
            style = self._profile(style, base["mode"],
                                  self.authored | set(changes) | group_keys | {key[6:] for key in report}
                                  | (set(cue.style) if cue is not None else set()))
        return style, report

    def _birth(self, i, style):
        w, h = self.extent
        x, y, jitter, phase = self.birth_noise[i]
        spread = style["birth_spread"]
        x = max(0, min(1, style["birth_x"] + x*spread)) * w
        y = max(0, min(1, style["birth_y"] + y*spread)) * h
        mode = style["mode"]
        base = RECIPES[mode][0] if mode in RECIPES else mode
        heading = self.school_heading if base == "school" else math.pi
        angle = heading + math.radians(style["birth_heading"] + jitter*style["heading_spread"])
        speed = style["speed"] * (1 + style["speed_variation"] * (2*(i % 7)/6 - 1))
        return Body(x, y, speed * math.cos(angle), speed * math.sin(angle), phase, oscillator=phase)

    def _start_state(self):
        group, _, predator, context = self._at(0)
        bodies = tuple(self._birth(i, self._individual(i, group, self.individuals, context)[0])
                       for i in range(group["count"]))
        initial = State(bodies, (), context.beat - 1e-9)
        return self._spawn(initial, (), context.beat, predator, context)

    def _make_predator(self, event, slot, birth, cfg):
        rng = Random((self.seed << 32) ^ event ^ 0xDA77)
        random_edge = ("left", "right", "top", "bottom")[rng.randrange(4)]
        jitter = rng.uniform(-1, 1)
        edge = random_edge if cfg["spawn_edge"] == "random" else cfg["spawn_edge"]
        w, h = self.extent
        x, y = cfg["spawn_x"], cfg["spawn_y"]
        spread = cfg["spawn_spread"]
        def offset(n, j):
            return max(0, min(1, n + j*spread))
        coordinates = {
            "left": (.001, offset(y, jitter)), "right": (.999, offset(y, jitter)),
            "top": (offset(x, jitter), .001), "bottom": (offset(x, jitter), .999),
            "point": (offset(x, jitter), offset(y, rng.uniform(-1, 1))),
        }
        x, y = coordinates[edge]
        x, y = x*w, y*h
        toward = math.atan2(h/2-y, w/2-x)
        theta = toward + math.radians(cfg["spawn_heading"] + rng.uniform(-1, 1)*cfg["heading_spread"])
        return Predator(event, birth, Body(x, y, math.cos(theta), math.sin(theta)), cfg["lifetime_beats"], slot)

    def _spawn(self, state, moved, beat, cfg, context):
        if cfg is None:
            return State(state.bodies, (), beat)
        cap = cfg["max_active"]
        # Lifetime is a birth parameter, so a subsequent control change cannot
        # resurrect expired predators. The cap can retire the oldest at any tick.
        active = [p for p in moved if beat - p.birth < (
            p.lifetime if p.lifetime is not None else cfg["lifetime_beats"])][-cap:]
        period, origin = cfg["every_beats"], cfg["phase_beat"]
        previous = state.beat
        cadence = state.cadence
        last, counter = state.last_spawn, state.next_event
        watermark = state.grid_watermark
        if self.variable_cadence:
            # Integrate changing period and phase; don't re-index against the start of a
            # long song when a modulator moves this tick's interval.
            shift = 0 if state.cadence_origin is None else origin-state.cadence_origin
            increment = (max(0, beat - previous) - shift) / period
            if cadence is None:
                cadence = (previous - origin) / period
            old_phase = cadence
            cadence = old_phase + increment
            first, end = math.floor(old_phase)+1, math.floor(cadence)
            if watermark is not None:
                first = max(first, watermark+1)
            births = [(i, previous + (beat-previous)*(i-old_phase)/increment)
                      for i in range(max(first, end-cap+1), end+1)] if increment > 0 else []
            watermark = end if watermark is None else max(watermark, end)
        else:
            first = math.floor((previous-origin)/period) + 1
            end = math.floor((beat-origin)/period)
            births = [(i, origin+i*period) for i in range(max(first, end-cap+1), end+1)]
        existing_trigger = state.trigger
        level, threshold = cfg["trigger_level"], cfg["trigger_threshold"]
        trigger = (level > max(0, threshold-cfg["trigger_hysteresis"])
                   if existing_trigger else level > 0 and level >= threshold)
        fired = trigger and not existing_trigger
        mode = cfg["spawn_mode"]
        if mode == "cue":
            births = []
        elif mode == "signal":
            births = [(None, beat)] if fired else []
        elif mode == "beat-gated" and not trigger:
            births = []
        elif mode == "beat-or-signal" and fired and not births:
            births = [(None, beat)]
        if context.cue_enters and context.cue.spawn_predator and not births:
            births = [(None, beat)]
        if not cfg["spawn_enabled"]:
            births = []
        for event, birth in births:
            if birth-last+1e-9 < cfg["cooldown_beats"]:
                continue
            if beat-birth >= 64:
                continue
            batch = []
            for _ in range(min(cfg["spawn_count"], cap)):
                used = {p.slot for p in active+batch}
                if len(used) >= cap:
                    if cfg["overflow"] == "skip-new" or not active:
                        break
                    active.pop(0)
                used = {p.slot for p in active+batch}
                slot = next(i for i in range(8) if i not in used)
                individual, _ = self._individual(slot, cfg, self.pred_parts, context)
                if beat-birth >= individual["lifetime_beats"]:
                    continue
                event_id = event if self.stable_grid_ids else counter
                batch.append(self._make_predator(event_id, slot, birth, individual))
                counter += 1
            if batch:
                active.extend(batch)
                last = birth
        return State(state.bodies, tuple(active[-cap:]), beat, cadence, trigger, last, counter,
                     origin, watermark)

    def _advance(self, body, vx, vy, dt=DT, spin=0, boundary="bounce"):
        def edge_pos(position, speed, limit):
            value = position + speed*dt
            if boundary == "wrap":
                return value % limit, speed
            if boundary in ("slide", "clamp"):
                clipped = max(0., min(limit, value))
                return clipped, speed if clipped == value else 0.
            return _reflect(value, speed, limit)
        x, vx = edge_pos(body.x, vx, self.extent[0])
        y, vy = edge_pos(body.y, vy, self.extent[1])
        if boundary == "clamp" and (vx == 0 and x in (0, self.extent[0])
                                    or vy == 0 and y in (0, self.extent[1])):
            vx = vy = 0.
        return replace(body, x=x, y=y, vx=vx, vy=vy, spin=(body.spin+spin*dt) % 360)

    def _controlled_step(self, body, vx, vy, style):
        vm = style["velocity_weight"]
        vx, vy = (vx*(1-vm) + style["velocity_x"]*vm, vy*(1-vm) + style["velocity_y"]*vm)
        result = self._advance(body, vx, vy, spin=style["spin"], boundary=style["boundary"])
        weight = style["position_weight"]
        if weight:
            x = result.x*(1-weight) + self.extent[0]*style["position_x"]*weight
            y = result.y*(1-weight) + self.extent[1]*style["position_y"]*weight
            result = replace(result, x=x, y=y, vx=(x-body.x)/DT, vy=(y-body.y)/DT)
        return result

    def _step(self, state, tick):
        group, _, predator, context = self._at(tick)
        bodies = state.bodies
        styles = [self._individual(i, group, self.individuals, context)[0] for i in range(len(bodies))]
        active = {i: b for i, (b, st) in enumerate(zip(bodies, styles)) if st["enabled"]}
        active_order = tuple(active)
        ranks = {i: rank for rank, i in enumerate(active_order)}
        active_bodies = tuple(active.values())
        cohorts = [st["cohort"] for st in styles]
        predators = [(p, self._individual(p.slot, predator, self.pred_parts, context)[0])
                     for p in state.predators] if predator is not None else []
        cell = max((st["perception_radius"] for st in styles), default=group["perception_radius"])
        neighbours = Neighborhood(tuple(active.items()), cell, self.extent)
        updated = []
        w, h = self.extent
        for i, (b, style) in enumerate(zip(bodies, styles)):
            if not style["enabled"]:
                updated.append(b)
                continue
            nearby = neighbours.near(i, b, style, cohorts)
            ax = ay = threat = 0.
            if style["response"] != "ignore":
                direction = 1 if style["response"] == "flee" else -1
                for pred, prop in predators:
                    reach = prop["avoid_radius"] * style["reaction_radius"]
                    look = style["reaction_lookahead"]
                    dx = b.x - pred.body.x - pred.body.vx*look
                    dy = b.y - pred.body.y - pred.body.vy*look
                    distance = math.hypot(dx, dy)
                    if 0 < distance < reach:
                        intensity = prop["threat"] * (1 - distance/reach)**style["reaction_power"]
                        threat = max(threat, intensity)
                        force = direction * style["avoidance"] * intensity / distance
                        ax += dx * force
                        ay += dy * force
            collision_candidates = neighbours.collisions(i, b, style["boundary"] == "wrap")
            cx, cy = avoidance_force(b, collision_candidates, style, self.obstacles, i)
            safety = ax+cx, ay+cy
            ax, ay = social_force(b, nearby, style, threat)
            if style["target_seek"] or style["target_flee"] or style["target_orbit"]:
                tx, ty = target_force(b, style, self.extent)
                ax += tx
                ay += ty
            if style["leader_strength"] or style["formation_strength"] or style["chain_strength"]:
                lx, ly = leader_force(i, b, style, active, active_order, ranks)
                ax += lx
                ay += ly
            if style["route_strength"] and (not style["route_leader_only"] or i == style["leader_slot"]):
                rx, ry = self.route.force(b, style, state.beat)
                ax += rx
                ay += ry
            if style["field_strength"]:
                fx, fy = field_force(b, style, state.beat, self.extent)
                ax += fx
                ay += fy
            wander = b.phase + tick*DT*(style["wander_rate"] + b.phase*style["wander_variation"])
            ax += style["flow_x"] + style["wander"] * math.cos(wander)
            ay += style["flow_y"] + style["wander"] * math.sin(wander)
            if style["boundary"] != "wrap":
                margin, edge = style["edge_margin"], style["edge_force"]
                ax += edge*(max(0, margin-b.x)-max(0, b.x-w+margin))
                ay += edge*(max(0, margin-b.y)-max(0, b.y-h+margin))
            ax, ay = mix_forces((ax, ay), safety, style["acceleration_limit"], style["rule_mix"])
            vx, vy = b.vx + DT*ax, b.vy + DT*ay
            nx, ny = _unit(vx, vy)
            if style["vicsek_noise"] and style["vicsek_strength"]:
                angle = style["vicsek_noise"]*vicsek_noise(self.seed, i, tick)*math.sqrt(DT)
                c, s = math.cos(angle), math.sin(angle)
                nx, ny = nx*c-ny*s, nx*s+ny*c
            phase = phase_step(b, nearby, style, state.beat, DT)
            phase_gain = 1+style["phase_speed"]*math.cos(phase)
            cruise = style["speed"] * (1 + style["reaction_speed"] * min(1, threat)) * phase_gain
            response = style["speed_response"]
            v = min(cruise*style["max_speed_ratio"], max(cruise*style["min_speed_ratio"],
                    math.hypot(vx, vy)*(1-response) + cruise*response))
            updated.append(replace(self._controlled_step(b, nx*v, ny*v, style), oscillator=phase))
        centroid = None
        if active_bodies and any(prop["chase_target"] == "centroid" for _, prop in predators):
            count = len(active_bodies)
            centroid = Body(*(sum(getattr(b, key) for b in active_bodies)/count
                              for key in ("x", "y", "vx", "vy")))
        moved = [self._move_predator(pred, prop, active_bodies, centroid, state.beat)
                 for pred, prop in predators]
        group, _, next_predator, next_context = self._at(tick+1)
        updated = updated[:group["count"]]
        for i in range(len(updated), group["count"]):
            style, _ = self._individual(i, group, self.individuals, next_context)
            updated.append(self._birth(i, style))
        return self._spawn(replace(state, bodies=tuple(updated)), moved, next_context.beat,
                           next_predator, next_context)

    def _move_predator(self, pred, cfg, bodies, centroid, beat):
        b = pred.body
        dx, dy = _unit(b.vx, b.vy)
        movement = cfg["movement"]
        tx = ty = 0.
        if movement == "chase" and bodies:
            target = centroid if cfg["chase_target"] == "centroid" else min(
                bodies, key=lambda a: (a.x-b.x)**2+(a.y-b.y)**2)
            look = cfg["lookahead"]
            tx, ty = _unit(target.x + target.vx*look-b.x, target.y + target.vy*look-b.y)
        elif movement == "orbit":
            w, h = self.extent
            x, y = b.x-w*cfg["orbit_x"], b.y-h*cfg["orbit_y"]
            nx, ny = _unit(x, y) if x or y else (1., 0.)
            correction = (math.hypot(x, y)-cfg["orbit_radius"]) / cfg["orbit_radius"]
            spin = 1 if cfg["orbit_direction"] == "clockwise" else -1
            tx, ty = _unit(-ny*spin-nx*correction, nx*spin-ny*correction)
        turn = cfg["turn_strength"]
        dx, dy = _unit(dx + DT*(turn*tx+cfg["flow_x"]), dy + DT*(turn*ty+cfg["flow_y"]))
        elapsed = beat - (pred.birth if cfg["pulse_clock"] == "birth" else 0)
        phase = ((elapsed-cfg["pulse_phase"])/cfg["pulse_every_beats"]) % 1
        velocity = cfg["speed"] * (1 + cfg["pulse"] * (1-phase)**cfg["pulse_decay"])
        return replace(pred, body=self._controlled_step(b, dx*velocity, dy*velocity, cfg))

    def _state(self, tick):
        if tick == self._latest[0]:
            return self._latest[1]
        if tick < 0:
            raise ValueError("sprite-group sample cannot precede the programme")
        i = bisect_right(self._checkpoint_ticks, tick)
        start = self._checkpoint_ticks[i-1] if i else 0
        state = self._checkpoints[start] if start else self._initial
        if start <= self._latest[0] <= tick:
            start, state = self._latest
        for t in range(start, tick):
            state = self._step(state, t)
            n = t + 1
            if n % (2 * STEP_HZ) == 0 and n not in self._checkpoints:
                self._checkpoints[n] = state
                self._checkpoint_ticks.insert(bisect_right(self._checkpoint_ticks, n), n)
                if len(self._checkpoints) > 64:
                    key, _ = self._checkpoints.popitem(last=False)
                    self._checkpoint_ticks.remove(key)
        self._latest = tick, state
        return state

    def draw(self, image, ctx):
        self.frame_report = None
        if not self.start <= ctx.source_seconds < self.end:
            return None
        tick, remainder = divmod(ctx.frame * STEP_HZ, self.project.fps)
        substep = remainder / (self.project.fps * STEP_HZ)
        group, report, predator, context = self._at(tick)
        if self.cues is not None:
            visible_label = (context.cue.label if context.cue is not None else None) if "cue_file" in self.cfg else (
                ctx.cue["text"] if ctx.cue else None)
            if visible_label not in self.cues:
                return None
        state = self._state(tick)
        group, report, predator, context = self._at(tick)
        union = None

        animation_cells = {}

        def paint(body, style, sprites, slot, scope):
            nonlocal union
            if not sprites or not style["visible"] or not style["opacity"]:
                return
            sprite = sprites[style["asset_index"]]
            if isinstance(sprite, SpriteSheet):
                loop = sprite.loop
                index = loop.index(loop.beat(ctx, self.project.clock), slot=slot, seed=self.seed,
                                   offset=style["animation_frame_offset"])
                animation_cells[f"{scope}.{slot}"] = index
                sprite = sprite.cell(index)
            body = self._advance(body, body.vx, body.vy, dt=substep, spin=style["spin"],
                                 boundary=style["boundary"]) if substep else body
            position = (self.bounds[0]+self.unit_size*body.x, self.bounds[1]+self.unit_size*body.y)
            gain = 1+style.get("phase_scale", 0)*math.cos(body.oscillator)
            factor = style["width"]*gain / sprite.width
            sx, sy = factor*style["scale_x"], factor*style["scale_y"]
            budget = min(1, 1024 / math.hypot(sx*sprite.width, sy*sprite.height))
            rotation = (_facing(body, style["heading_offset"], style["orient_to_motion"])
                        + style["rotation"] + body.spin)
            raster = self._raster(sprite, style)
            tile = place_rgba(image, raster, position, scale=(sx*budget, sy*budget), rotation=rotation,
                              anchor=(sprite.width*style["anchor_x"], sprite.height*style["anchor_y"]),
                              clip=self.bounds)
            if tile is not None:
                union = tile if union is None else (min(union[0], tile[0]), min(union[1], tile[1]),
                                                    max(union[2], tile[2]), max(union[3], tile[3]))

        individually = {}
        for i, body in enumerate(state.bodies):
            style, notes = self._individual(i, group, self.individuals, context)
            if style["enabled"]:
                paint(body, style, self.sprites, i, "style")
            if i in self.individuals or (context.cue is not None and i in context.cue.individuals):
                individually[f"style.{i}"] = dict(controls=style, modulations=notes)
        for actor in state.predators:
            style, notes = self._individual(actor.slot, predator, self.pred_parts, context)
            paint(actor.body, style, self.pred_sprites, actor.slot, "predator")
            if actor.slot in self.pred_parts or (
                    context.cue is not None and actor.slot in context.cue.predator_individuals):
                individually[f"predator.{actor.slot}"] = dict(controls=style, modulations=notes)
        self.frame_report = dict(type="sprite-group", mode=group["mode"], tick=tick, count=len(state.bodies),
                                 beat=state.beat, bounds=union, controls=group, modulations=report,
                                 predator_controls=predator, individuals=individually,
                                 cue=({"label": context.cue.label, "source_seconds": context.cue.source_seconds,
                                       "entered": context.cue_enters} if context.cue is not None else None),
                                 predators=[{"event": p.event, "birth_beat": p.birth} for p in state.predators])
        if animation_cells:
            self.frame_report["animation_cells"] = animation_cells
        return union

    def _raster(self, sprite, style):
        gains = tuple(style[x] for x in ("red", "green", "blue", "opacity"))
        if gains == (1, 1, 1, 1):
            return sprite
        key = (id(sprite), gains)
        if key in self._rasters:
            self._rasters.move_to_end(key)
            return self._rasters[key][1]
        if gains[:3] == (1, 1, 1):
            raster = alpha_scaled(sprite, gains[3])
        else:
            table = [min(255, round(i*gain)) for gain in gains for i in range(256)]
            raster = sprite.point(table)
        self._rasters[key] = (sprite, raster)
        if len(self._rasters) > 8:
            _, dropped = self._rasters.popitem(last=False)
            dropped[1].close()
        return raster

    def close(self):
        for _, raster in self._rasters.values():
            raster.close()
        self._rasters.clear()
        for sprite in self.sprites + self.pred_sprites:
            sprite.close()
        self._checkpoints.clear()
        self._checkpoint_ticks.clear()

    @property
    def evidence(self):
        return dict(type="sprite-group", mode=self.mode, seed=self.seed, asset=self.asset,
                    variants=self.variants, sprite_animation=self.cfg.get("sprite_animation"),
                    predator_sprite_animation=self.cfg.get("predator", {}).get("sprite_animation"),
                    bounds=self.bounds, count=self.controls["count"], controls=self.controls,
                    route=self.cfg.get("route", DEFAULT_ROUTE), obstacles=self.cfg.get("obstacles", []),
                    cue_file=self.cue_program.ref, cue_events=len(self.cue_program.events),
                    modulations=self.modulations.evidence, predator=self.predator,
                    predator_assets=self.pred_assets,
                    predator_modulations=self.pred_controls.evidence if self.pred_controls else [],
                    individuals={f"style.{i}": {"controls": st, "modulations": drv.evidence}
                                 for i, (st, drv) in self.individuals.items()} | {
                                 f"predator.{i}": {"controls": st, "modulations": drv.evidence}
                                 for i, (st, drv) in self.pred_parts.items()},
                    step_hz=STEP_HZ, clock="continuous source-aligned beat",
                    history="fixed-step replay, in-memory checkpoints", transform_sampling="subpixel")
