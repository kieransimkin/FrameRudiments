"""Causal model-setting changes on a keyframed RasterMoves zoom."""

from bisect import bisect_right
from hashlib import sha256

from .fractal_camera import CAMERA_CLOCKS
from .io import fields, number
from .raster_depth_generation import depth_settings
from .raster_detail_controls import _merge, detail_profile

BRANCH_KEY = "depth_tree"
MODEL_PATCH = {
    "session", "upscale", "refinement", "model_sha256", "mask_sha256", "residency",
    "seed_scope", "lod_depth_settings", "lod_structure_strength", "lod_detail_strength", "prompt_strength",
}


class RasterDepthTree:
    """Compile sparse, accumulating overrides without depending on render order."""

    def __init__(self, config, camera=None, *, validator=None):
        authored = config[BRANCH_KEY]
        fields(authored, {"clock", "keyframes"}, "RasterMoves depth tree")
        self.clock = authored.get("clock", "beat")
        if not isinstance(self.clock, str) or self.clock not in CAMERA_CLOCKS:
            raise ValueError("invalid RasterMoves depth tree clock")
        self.camera = camera
        if camera is not None and (camera.clock != self.clock or camera.mode != "hold"):
            raise ValueError("RasterMoves depth tree needs a hold-mode camera timeline on the same clock")
        keys = authored.get("keyframes")
        if not isinstance(keys, list) or not 1 <= len(keys) <= 256:
            raise ValueError("RasterMoves depth tree requires 1..256 keyframes")
        config = detail_profile(config)
        self.times, self.configs = [], []
        self.branch_zooms = []
        for row in keys:
            fields(row, {"at", "set"}, "RasterMoves depth-tree keyframe")
            when = number(row.get("at"), "RasterMoves depth-tree key time", minimum=-1e6, maximum=1e6)
            if self.times and when - self.times[-1] < 1e-6:
                raise ValueError("RasterMoves depth-tree key times must strictly increase")
            values = row.get("set")
            fields(values, MODEL_PATCH, "RasterMoves depth-tree model settings")
            if not values:
                raise ValueError("RasterMoves depth-tree key needs nonempty model settings")
            if "upscale" in values and (not isinstance(values["upscale"], dict) or
                                      values["upscale"].keys() & {"scale", "width", "height", "long_edge"}):
                raise ValueError("RasterMoves depth trees cannot change upscale geometry")
            if "prompt_strength" in values:
                if "lod_structure_strength" in values:
                    raise ValueError("Use either prompt_strength or lod_structure_strength on a depth-tree key")
                values = dict(values)
                values["lod_structure_strength"] = number(values.pop("prompt_strength"),
                                                          "depth-tree prompt strength", minimum=0, maximum=1)
            previous = config
            config = _merge(config, values)
            if camera is not None and previous != config:
                self.branch_zooms.append(camera.path_at(when)[1])
            if validator is not None:
                validator(config)
            self.times.append(when)
            self.configs.append(config)

    def at(self, context):
        when = self.camera.time_at(context)
        count = bisect_right(self.times, when)
        branches = []
        for at, config in zip(self.times[:count], self.configs[:count]):
            zoom = self.camera.path_at(at)[1]
            # Zoom is monotonic between camera keys. Preserve a completed
            # reveal on pullback, including after a step/cut.
            peak = max(zoom, self.camera.path_at(when)[1],
                       *(self.camera.path_at(t, left=left)[1]
                         for t in self.camera.times if at < t <= when for left in (False, True)))
            branches.append((zoom, peak, config))
        return branches


class DepthLineage:
    """A branch changes only strict descendants; identity includes every ancestor."""

    def __init__(self, base, branches, depth_at, identity, *, start, normalize=lambda value: value,
                 birth_zoom=None):
        self.base = base
        self.start = start
        self.prefix = {}
        self.identity = identity
        self.rows = []
        previous = base
        for zoom, peak, config in branches:
            config = normalize(config)
            if config == previous:
                continue
            previous = config
            root = depth_at(zoom)
            amount = 1.
            if birth_zoom is not None:
                end = birth_zoom(root + 1)
                t = min(1., max(0., (peak - zoom) / (end - zoom))) if end > zoom else float(peak > zoom)
                amount = t*t*(3.-2.*t)
            self.rows.append((root, amount, config))

    def _resolve(self, depth, version=None):
        count = len(self.rows) if version is None else version
        for root, _, config in reversed(self.rows[:count]):
            if depth > root:
                return config, depth - root - 1
        return self.base, depth - self.start

    def config(self, depth, version=None):
        return self._resolve(depth, version)[0]

    def settings(self, depth, version=None):
        """The first generated child after a model change uses ramp position one."""
        config, position = self._resolve(depth, version)
        return depth_settings(config, depth - self.start, ramp_index=position)

    def key(self, depth, version=None):
        version = len(self.rows) if version is None else version
        for level in range(self.start, depth+1):
            entry = version, level
            if entry not in self.prefix:
                parent = self.prefix.get((version, level-1), "")
                config, position = self._resolve(level, version)
                identity = self.identity(config)
                if position != level - self.start:
                    identity += f":ramp:{position}"
                self.prefix[entry] = sha256((parent + identity).encode("ascii")).hexdigest()
        return self.prefix.get((version, depth), "")

    def visible(self, depth):
        """Return display-only versions; generation always uses unmixed parent pixels."""
        weights = [(0, 1.)]
        for version, (root, amount, _) in enumerate(self.rows, 1):
            if depth > root and amount > 0.:
                weights = [(v, w*(1.-amount)) for v, w in weights if amount < 1.]
                weights.append((version, amount))
        return weights

    def report(self):
        return [{"parent_depth": root, "display_progress": amount} for root, amount, _ in self.rows]
