"""Seeded local-neighbour sprite motion evaluated on a fixed output-time grid."""

from bisect import bisect_right
from collections import defaultdict, OrderedDict
from dataclasses import dataclass
from fractions import Fraction
import math
from random import Random

from PIL import Image

from .effects import alpha_scaled
from .io import fields, integer, number, rectangle
from .modulation import RudimentModulations
from .transforms import place_rgba


STEP_HZ = 60
DT = 1 / STEP_HZ
# perception radius, tight-space radius, cohesion, alignment, separation, wander
PROFILES = {
    "swarm": (.21, .045, 1.25, .03, .75, .8),
    "flock": (.29, .070, .78, 1.45, 1.1, .27),
    "shoal": (.32, .062, 1.65, .18, 1.0, .40),
    "school": (.36, .085, .82, 2.75, 1.6, .075),
}
# motion units are short viewport sides per second (acceleration: per second squared).
CONTROLS = {
    "speed": (.01, 3, .28),
    "cohesion": (0, 8, None),
    "alignment": (0, 8, None),
    "separation": (0, 8, None),
    "wander": (0, 8, None),
    "flow_x": (-4, 4, 0),
    "flow_y": (-4, 4, 0),
    "predator_speed": (.01, 3, .48),
    "avoidance": (0, 12, 2.7),
}


@dataclass(frozen=True, slots=True)
class Body:
    x: float
    y: float
    vx: float
    vy: float
    phase: float = 0


@dataclass(frozen=True, slots=True)
class Predator:
    event: int
    birth: float
    body: Body


@dataclass(frozen=True, slots=True)
class State:
    bodies: tuple[Body, ...]
    predators: tuple[Predator, ...]
    beat: float


def _unit(x, y):
    length = math.hypot(x, y)
    return (x / length, y / length) if length else (0., 0.)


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
        fields(cfg, {"id", "type", "mode", "asset", "bounds", "count", "width",
                     "seed", "opacity", "orient_to_motion", "heading_offset", "perception_radius",
                     "separation_radius", "controls", "modulations", "predator",
                     "start_seconds", "end_seconds", "cue_labels"}, "sprite-group")
        self.cfg, self.id, self.project, self.context_at = cfg, cfg["id"], project, context_at
        self.frame_report = None
        self.mode = cfg.get("mode", "flock")
        if not isinstance(self.mode, str) or self.mode not in PROFILES:
            raise ValueError("sprite-group mode must be swarm, flock, shoal or school")
        perception, personal, *profile = PROFILES[self.mode]
        self.seed = integer(cfg.get("seed", 0), "sprite-group seed")
        self.count = integer(cfg.get("count", 36), "sprite-group count", minimum=1, maximum=160)
        self.bounds = rectangle(cfg.get("bounds", [0, 0, project.width, project.height]),
                                "sprite-group bounds", project.width, project.height)
        span_x, span_y = self.bounds[2] - self.bounds[0], self.bounds[3] - self.bounds[1]
        self.unit_size = min(span_x, span_y)
        self.extent = (span_x / self.unit_size, span_y / self.unit_size)
        self.radius = number(cfg.get("perception_radius", perception), "perception_radius",
                             minimum=.02, maximum=2)
        self.personal = number(cfg.get("separation_radius", min(personal, self.radius)), "separation_radius",
                               minimum=.005, maximum=self.radius)
        self.opacity = number(cfg.get("opacity", 1), "sprite-group opacity", minimum=0, maximum=1)
        self.orient = cfg.get("orient_to_motion", True)
        if type(self.orient) is not bool:
            raise ValueError("orient_to_motion must be boolean")
        self.offset = number(cfg.get("heading_offset", 0), "heading_offset", minimum=-360, maximum=360)
        self.start = number(cfg.get("start_seconds", 0), "sprite-group start_seconds", minimum=0)
        self.end = number(cfg["end_seconds"], "sprite-group end_seconds",
                          minimum=self.start) if "end_seconds" in cfg else math.inf
        cues = cfg.get("cue_labels")
        if "cue_labels" in cfg and (not isinstance(cues, list) or any(type(x) is not str for x in cues)):
            raise ValueError("sprite-group cue_labels must be a list of strings")
        self.cues = frozenset(cues) if cues is not None else None
        settings = cfg.get("controls", {})
        fields(settings, set(CONTROLS), "sprite-group controls")
        self.controls = {}
        preset = dict(zip(("cohesion", "alignment", "separation", "wander"), profile))
        for key, (lo, hi, default) in CONTROLS.items():
            self.controls[key] = number(settings.get(key, preset.get(key, default)), key, minimum=lo, maximum=hi)
        mods = cfg.get("modulations", [])
        targets = {f"style.{key}" for key in CONTROLS}
        if (not isinstance(mods, list) or any(
                not isinstance(row, dict) or not isinstance(row.get("target"), str)
                or row["target"] not in targets for row in mods)):
            raise ValueError("sprite-group modulations must target a supported style.* motion control")
        self.modulations = RudimentModulations(project, mods, context_at)
        for ref in self.modulations.files:
            if ref not in project.inputs:
                project.inputs.append(ref)

        self.predator = None
        self.pred_sprite = None
        self.pred_asset = None
        if "predator" in cfg:
            pred = cfg["predator"]
            fields(pred, {"asset", "width", "heading_offset", "every_beats", "phase_beat",
                          "lifetime_beats", "max_active", "avoid_radius", "pulse", "movement"},
                   "sprite-group predator")
            movement = pred.get("movement", "chase")
            if movement not in ("chase", "patrol"):
                raise ValueError("predator movement must be chase or patrol")
            self.predator = dict(
                every=number(pred.get("every_beats", 4), "predator every_beats", minimum=.25, maximum=4096),
                phase=number(pred.get("phase_beat", 0), "predator phase_beat",
                             minimum=-10000000, maximum=10000000),
                lifetime=number(pred.get("lifetime_beats", 3), "predator lifetime_beats", minimum=.25,
                                maximum=64),
                maximum=integer(pred.get("max_active", 2), "predator max_active", minimum=1, maximum=8),
                radius=number(pred.get("avoid_radius", .32), "predator avoid_radius", minimum=.01, maximum=2),
                pulse=number(pred.get("pulse", .65), "predator pulse", minimum=0, maximum=2),
                offset=number(pred.get("heading_offset", self.offset), "predator heading_offset",
                              minimum=-360, maximum=360),
                movement=movement,
            )
        width = number(cfg.get("width", 24), "sprite-group width", minimum=1, maximum=512)
        self.asset = project.ref(cfg["asset"])
        self.sprite = self._load(self.asset, width)
        self.pred_width = None
        if self.predator is not None and "asset" in pred:
            self.pred_width = number(pred.get("width", min(width * 1.75, 512)), "predator width",
                                     minimum=1, maximum=512)
            self.pred_asset = project.ref(pred["asset"])
            self.pred_sprite = self._load(self.pred_asset, self.pred_width)
        elif self.predator is not None and ("width" in pred or "heading_offset" in pred):
            raise ValueError("Predator width/heading_offset requires a predator asset")
        self.width = width
        self._initial = self._start_state()
        self._latest = (0, self._initial)
        self._checkpoints = OrderedDict()
        self._checkpoint_ticks = []

    @staticmethod
    def _load(ref, width):
        with Image.open(ref["path"]) as source:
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

    def _beat(self, tick):
        # Reuse the programme's measured/variable clock and repeat stitching, at
        # exact fractional frame time so the integrator doesn't depend on FPS.
        return self.project.continuous_beat(Fraction(tick * self.project.fps, STEP_HZ))

    def _style(self, tick):
        if not self.modulations.drivers:
            return self.controls, {}
        frame = tick * self.project.fps // STEP_HZ
        style, _, report = self.modulations.apply(self.context_at(frame), self.controls, {})
        for key, (lo, hi, _) in CONTROLS.items():
            style[key] = max(lo, min(hi, style[key]))
        for entry in report.values():
            entry["consumed_value"] = style[entry["target"][6:]]
        return style, report

    def _start_state(self):
        rng = Random(self.seed)
        theta = rng.random() * math.tau
        w, h = self.extent
        style, _ = self._style(0)
        bodies = []
        for i in range(self.count):
            # Shoals and schools start closer together, without copying the
            # strongly aligned initial heading of a school into a shoal.
            spread = .19 if self.mode in ("shoal", "school") else .42
            x = w * (.5 + rng.uniform(-spread, spread))
            y = h * (.5 + rng.uniform(-spread, spread))
            angle = (theta + rng.uniform(-.15, .15) if self.mode == "school"
                     else rng.random() * math.tau)
            v = style["speed"] * (.8 + .4 * (i % 7) / 6)
            bodies.append(Body(x, y, v * math.cos(angle), v * math.sin(angle), rng.random() * math.tau))
        beat = self._beat(0)
        return State(tuple(bodies), self._spawn((), beat - 1e-9, beat), beat)

    def _spawn(self, predators, previous, beat):
        cfg = self.predator
        if cfg is None:
            return ()
        active = [p for p in predators if beat - p.birth < cfg["lifetime"]]
        first = math.floor((previous - cfg["phase"]) / cfg["every"]) + 1
        last = math.floor((beat - cfg["phase"]) / cfg["every"])
        # Large beat-grid steps cannot allocate an unbounded number of events.
        for event in range(max(first, last - cfg["maximum"] + 1), last + 1):
            birth = cfg["phase"] + event * cfg["every"]
            if beat - birth >= cfg["lifetime"]:
                continue
            rng = Random((self.seed << 32) ^ event ^ 0xDA77)
            edge = rng.randrange(4)
            u = rng.uniform(.1, .9)
            w, h = self.extent
            x, y = ((.001*w, u*h), (.999*w, u*h), (u*w, .001*h), (u*w, .999*h))[edge]
            dx, dy = _unit(w/2-x, h/2-y)
            active.append(Predator(event, birth, Body(x, y, dx, dy)))
        return tuple(active[-cfg["maximum"]:])

    def _advance(self, body, vx, vy, dt=DT):
        x, vx = _reflect(body.x + vx * dt, vx, self.extent[0])
        y, vy = _reflect(body.y + vy * dt, vy, self.extent[1])
        return Body(x, y, vx, vy, body.phase)

    def _step(self, state, tick):
        style, _ = self._style(tick)
        bodies = state.bodies
        radius, personal = self.radius, self.personal
        grid = defaultdict(list)
        for b in bodies:
            grid[int(b.x / radius), int(b.y / radius)].append(b)

        updated = []
        for b in bodies:
            cell_x, cell_y = int(b.x / radius), int(b.y / radius)
            ax = ay = sx = sy = cx = cy = avx = avy = 0.
            neighbours = 0
            for i in range(cell_x - 1, cell_x + 2):
                for j in range(cell_y - 1, cell_y + 2):
                    for other in grid.get((i, j), ()):
                        if other is b:
                            continue
                        dx, dy = other.x - b.x, other.y - b.y
                        d2 = dx*dx + dy*dy
                        if d2 >= radius*radius:
                            continue
                        cx += dx
                        cy += dy
                        avx += other.vx
                        avy += other.vy
                        neighbours += 1
                        if 0 < d2 < personal*personal:
                            d = math.sqrt(d2)
                            factor = (1 - d/personal) / d
                            sx -= dx * factor
                            sy -= dy * factor
            if neighbours:
                ax = (style["cohesion"] * cx / (neighbours * radius)
                      + style["alignment"] * (avx / neighbours - b.vx)
                      + style["separation"] * max(-2., min(2., sx)))
                ay = (style["cohesion"] * cy / (neighbours * radius)
                      + style["alignment"] * (avy / neighbours - b.vy)
                      + style["separation"] * max(-2., min(2., sy)))
            if self.predator:
                avoidance = self.predator["radius"]
                for pred in state.predators:
                    dx, dy = b.x - pred.body.x, b.y - pred.body.y
                    distance = math.hypot(dx, dy)
                    if 0 < distance < avoidance:
                        force = style["avoidance"] * (1 - distance / avoidance)**2 / distance
                        ax += dx * force
                        ay += dy * force
            wander = b.phase + tick * DT * (1.7 + b.phase * .25)
            ax += style["flow_x"] + style["wander"] * math.cos(wander)
            ay += style["flow_y"] + style["wander"] * math.sin(wander)
            # Soft inward steering prevents the group from hugging frame edges.
            w, h = self.extent
            ax += 2 * (max(0, .12-b.x) - max(0, b.x-w+.12))
            ay += 2 * (max(0, .12-b.y) - max(0, b.y-h+.12))
            vx, vy = b.vx + DT*ax, b.vy + DT*ay
            nx, ny = _unit(vx, vy)
            cruise = style["speed"]
            v = min(cruise*1.7, max(cruise*.35, math.hypot(vx, vy)*.94 + cruise*.06))
            updated.append(self._advance(b, nx*v, ny*v))
        beat = self._beat(tick + 1)
        moving = []
        if self.predator:
            phase = state.beat % 1
            velocity = style["predator_speed"] * (1 + self.predator["pulse"] * (1-phase)**3)
            for pred in state.predators:
                b = pred.body
                dx, dy = _unit(b.vx, b.vy)
                if self.predator["movement"] == "chase":
                    target = min(bodies, key=lambda a: (a.x-b.x)**2+(a.y-b.y)**2)
                    tx, ty = _unit(target.x-b.x, target.y-b.y)
                    dx, dy = _unit(dx + DT*4*tx, dy + DT*4*ty)
                moving.append(Predator(pred.event, pred.birth, self._advance(b, dx*velocity, dy*velocity)))
        return State(tuple(updated), self._spawn(moving, state.beat, beat), beat)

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
        if not self.start <= ctx.source_seconds < self.end or (
                self.cues is not None and (not ctx.cue or ctx.cue["text"] not in self.cues)):
            return None
        tick, remainder = divmod(ctx.frame * STEP_HZ, self.project.fps)
        substep = remainder / (self.project.fps * STEP_HZ)
        state = self._state(tick)
        union = None
        for sprite, width, offset, bodies in (
            (self.sprite, self.width, self.offset, state.bodies),
            (self.pred_sprite, self.pred_width, self.predator["offset"] if self.predator else 0,
             tuple(p.body for p in state.predators)),
        ):
            if sprite is None or not self.opacity:
                continue
            raster = alpha_scaled(sprite, self.opacity) if self.opacity < 1 else sprite
            for body in bodies:
                body = self._advance(body, body.vx, body.vy, dt=substep) if substep else body
                position = (self.bounds[0] + self.unit_size * body.x, self.bounds[1] + self.unit_size * body.y)
                tile = place_rgba(image, raster, position, scale=width / sprite.width,
                                  rotation=_facing(body, offset, self.orient),
                                  anchor=(sprite.width / 2, sprite.height / 2), clip=self.bounds)
                if tile is not None:
                    union = tile if union is None else (min(union[0], tile[0]), min(union[1], tile[1]),
                                                        max(union[2], tile[2]), max(union[3], tile[3]))
        style, modulations = self._style(tick)
        self.frame_report = dict(type="sprite-group", mode=self.mode, tick=tick, count=self.count,
                                 beat=state.beat, bounds=union, controls=style, modulations=modulations,
                                 predators=[{"event": p.event, "birth_beat": p.birth} for p in state.predators])
        return union

    def close(self):
        self.sprite.close()
        if self.pred_sprite is not None:
            self.pred_sprite.close()
        self._checkpoints.clear()
        self._checkpoint_ticks.clear()

    @property
    def evidence(self):
        return dict(type="sprite-group", mode=self.mode, seed=self.seed, asset=self.asset, width=self.width,
                    bounds=self.bounds, count=self.count, orient_to_motion=self.orient, heading_offset=self.offset,
                    controls=self.controls, modulations=self.modulations.evidence, predator=self.predator,
                    predator_asset=self.pred_asset, step_hz=STEP_HZ, clock="continuous source-aligned beat",
                    history="fixed-step replay, in-memory checkpoints", transform_sampling="subpixel")
