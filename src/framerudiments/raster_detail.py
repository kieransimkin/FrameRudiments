"""Opt-in RasterMoves detail beyond the last source pixel of an RGBA camera."""

from __future__ import annotations

from collections import Counter, OrderedDict
from copy import deepcopy
from dataclasses import replace
from functools import partial
from hashlib import sha256 as digest
from math import ceil, floor, isclose
import os
import json
from pathlib import Path

from PIL import Image, ImageFilter

from .bitmap_camera import DeepZoomBitmap, TileWindow
from .io import fields, integer, number, sha256
from .raster_lod_fade import (
    DEFAULT_DEPTH_STEP, MAX_DEPTH_STEP, MAX_LOD_BLEND_FRAMES, MIN_DEPTH_STEP,
    blend_depth_views, depth_fade_weight, depth_for_zoom, frame_depth_weights,
)
from .raster_detail_controls import MAX_SEED, META, detail_profile, validate_detail_motion
from .raster_conditioning import normalize_source_controlnets, source_controlnets
from .raster_depth_tree import BRANCH_KEY, DepthLineage, RasterDepthTree
from .raster_detail_composite import add_detail, detail_plane, overlay_colour
from .raster_locked_zoom import crop_view, distance_fallback, first_handoff, layer_for_zoom
from .raster_parent_exact import exact_parent_detail
from .raster_timeline_plan import compile_timeline_depth_plan
from .raster_coverage import RasterCoverage
from .raster_depth_generation import DETAIL_RAMP, STRUCTURE_RAMP, depth_settings, validate_depth_settings, make_zoom_depth
from .raster_pan import (
    PAN_KEYS, Footprint, PanCanvas, crop_box, main_footprints, plan_pan, planned_depth,
    validate_pan_options, view_origin,
)

DETAIL_KEY = "rastermoves_zoom"
SESSION = frozenset(
    {
        "model",
        "model_file",
        "native_scale",
        "cache_dir",
        "device",
        "backend",
        "precision",
        "offline",
        "strict_checksums",
        "extra_arches",
        "model_dirs",
        "external_plugins",
    }
)
UPSCALE = frozenset(
    {
        "tile",
        "overlap",
        "tile_pad",
        "scale",
        "width",
        "height",
        "long_edge",
        "alpha",
        "max_output_mp",
        "force_tiling",
        "record_report",
        "seed",
    }
)
REFINER = frozenset(
    {
        "refiner",
        "cache_dir",
        "offline",
        "device",
        "precision",
        "offload",
        "vae_tiling",
        "scheduler",
        "strict_checksums",
        "external_plugins",
        "protect_mask",
        "options",
    }
)
REF_OPTIONS = frozenset(
    {
        "strength",
        "steps",
        "guidance",
        "control_scale",
        "controlnets",
        "seed",
        "prompt",
        "negative_prompt",
        "prompt_to",
        "negative_prompt_to",
        "prompt_mix",
        "prompt_strength",
        "prompt_to_strength",
        "tile",
        "overlap",
        "blend",
        "color_match",
        "mask_feather",
        "max_output_mp",
    }
)
TOP = frozenset(
    {
        "session",
        "upscale",
        "refinement",
        "strategy",
        "lod_prebuild",
        "lod_first_zoom",
        "lod_reveal",
        "lod_depth_targets",
        "lod_target_zoom",
        "lod_pan_window",
        "lod_depth_count",
        "lod_depth_settings",
        "lod_structure_strength",
        "lod_detail_strength",
        "lod_generated_size",
        "lod_generation",
        "lod_new_detail_gain",
        "tile_size",
        "context_pad",
        "seam_blend",
        "cache_tiles",
        "lod_blend",
        "lod_blend_frames",
        "lod_blend_mode",
        "lod_region_pixels",
        "depth_step",
        "lod_feedback_mode",
        "lod_composite",
        "lod_detail_gain",
        "lod_overlay_opacity",
        "lod_overlay_detail",
        "residency",
        "model_sha256",
        "mask_sha256",
        "mix",
        "seed_scope",
        "structure_lock",
        "structure_radius",
    }
)


def _path(value):
    if not isinstance(value, str) or not value or "\0" in value or "://" in value:
        raise ValueError("RasterMoves paths must be nonempty local paths")


def validate_detail(config):
    fields(config, TOP | META, DETAIL_KEY)
    validate = partial(_validate_effective, branching=BRANCH_KEY in config)
    validate({k: v for k, v in config.items() if k not in META})
    if META & config.keys():
        validate_detail_motion(config, validate)
    if BRANCH_KEY in config:
        raster_depth_tree(config)


def raster_depth_tree(config, camera=None):
    if "timeline" in config:
        raise ValueError("RasterMoves depth_tree replaces the per-frame model timeline on this camera")
    effective = detail_profile(config)
    if effective.get("lod_prebuild") or effective.keys() & {"lod_pan_window", "lod_region_pixels"}:
        raise ValueError("RasterMoves depth_tree uses on-demand timeline tiles, not fixed pan or regional reveal")
    return RasterDepthTree(config, camera, validator=partial(_validate_effective, branching=True))


def _validate_effective(config, *, branching=False):
    fields(config, TOP, DETAIL_KEY)
    if config.get("strategy", "auto") not in ("auto", "exact", "tiled", "timeline"):
        raise ValueError("RasterMoves strategy must be auto, exact, tiled or timeline")
    if "lod_prebuild" in config and type(config["lod_prebuild"]) is not bool:
        raise ValueError("RasterMoves lod_prebuild must be a boolean")
    if config.get("lod_reveal", "coverage") not in ("integrated", "coverage", "cadence"):
        raise ValueError("RasterMoves lod_reveal must be integrated, coverage or cadence")
    if "lod_depth_count" in config:
        integer(config["lod_depth_count"], "RasterMoves lod_depth_count", minimum=1)
    if config.get("lod_reveal") == "integrated" and (
            config.get("depth_step", DEFAULT_DEPTH_STEP) != 2 or config.get("lod_first_zoom", 2) != 2
            or config.get("lod_generation", "structure_detail") != "structure_detail"
            or config.keys() & {"lod_depth_targets", "lod_pan_window"}
            or not 2 <= config.get("lod_depth_count", 2) <= 41):
        raise ValueError("RasterMoves integrated reveal requires a fixed 2× structure_detail stack")
    if config.get("lod_generation", "structure_detail") not in ("structure_detail", "exact_parent"):
        raise ValueError("RasterMoves lod_generation must be structure_detail or exact_parent")
    if "lod_generated_size" in config:
        dims = config["lod_generated_size"]
        if not isinstance(dims, (list, tuple)) or len(dims) != 2:
            raise ValueError("RasterMoves lod_generated_size needs a width and height")
        for dimension in dims:
            integer(dimension, "RasterMoves generated dimension", minimum=2)
    for key in ("lod_structure_strength", "lod_detail_strength"):
        if key in config:
            number(config[key], key, minimum=0, maximum=1)
    validate_depth_settings(config.get("lod_depth_settings", {}), MAX_SEED)
    validate_pan_options(config)
    if PAN_KEYS & config.keys() and (
            config.get("strategy") == "tiled" or config.get("lod_reveal") == "cadence"
            or config.get("lod_generation", "structure_detail") != "structure_detail"):
        raise ValueError("RasterMoves depth targets and pan windows require structure_detail with coverage")
    if "lod_target_zoom" in config and "lod_depth_count" in config:
        raise ValueError("RasterMoves lod_target_zoom replaces lod_depth_count")
    if config.get("strategy") == "tiled":
        locked = {"lod_reveal", "lod_depth_count", "lod_generated_size"}
        if not branching or config.get("lod_generation") != "structure_detail":
            locked.update({"lod_generation", "lod_depth_settings", "lod_structure_strength", "lod_detail_strength"})
        if config.keys() & locked:
            raise ValueError("RasterMoves locked depth options require a locked camera")
    if "lod_first_zoom" in config:
        first = number(config["lod_first_zoom"], "RasterMoves lod_first_zoom", minimum=1)
        if first == 1 and config.get("lod_reveal") != "cadence":
            raise ValueError("RasterMoves coverage requires lod_first_zoom above one")
    if "lod_new_detail_gain" in config:
        number(config["lod_new_detail_gain"], "RasterMoves lod_new_detail_gain", minimum=0, maximum=4)
    number(config.get("mix", 1), "RasterMoves contribution", minimum=0, maximum=1)
    number(config.get("structure_lock", 0), "RasterMoves structure lock", minimum=0, maximum=1)
    number(config.get("structure_radius", 3), "RasterMoves structure radius", minimum=0.25, maximum=64)
    if config.get("seed_scope", "shared") not in ("shared", "spatial"):
        raise ValueError("RasterMoves seed_scope must be shared or spatial")
    opts = config.get("session", {})
    fields(opts, SESSION, "RasterMoves session")
    image = config.get("upscale", {})
    fields(image, UPSCALE, "RasterMoves upscale")
    if "seed" in image:
        integer(image["seed"], "RasterMoves upscaler seed", maximum=MAX_SEED)
    refiner = config.get("refinement")
    if refiner is not None:
        fields(refiner, REFINER, "RasterMoves refinement")
        if not refiner.get("refiner"):
            raise ValueError("RasterMoves refinement requires a refiner ID")
        fields(refiner.get("options", {}), REF_OPTIONS, "RasterMoves refinement options")
        ref_opts = refiner.get("options", {})
        source_controlnets(refiner)
        for key in ("prompt", "negative_prompt", "prompt_to", "negative_prompt_to"):
            if key in ref_opts and not isinstance(ref_opts[key], str):
                raise ValueError(f"RasterMoves {key} must be text")
        for key in ("prompt_mix", "prompt_strength", "prompt_to_strength"):
            if key in ref_opts:
                number(ref_opts[key], f"RasterMoves {key}", minimum=0, maximum=1)
        if "seed" in refiner.get("options", {}):
            integer(refiner["options"]["seed"], "RasterMoves refiner seed", maximum=MAX_SEED)
    for group in (opts, refiner or {}):
        for key in group.keys() & {"model_file", "cache_dir", "protect_mask"}:
            _path(group[key])
        for key in group.keys() & {
            "offline",
            "strict_checksums",
            "extra_arches",
            "external_plugins",
            "vae_tiling",
        }:
            if type(group[key]) is not bool:
                raise ValueError(f"RasterMoves {key} must be boolean")
    for name in ("model_sha256", "mask_sha256"):
        if name in config:
            value = config[name]
            if (
                not isinstance(value, str)
                or len(value) != 64
                or any(c not in "abcdef0123456789" for c in value)
            ):
                raise ValueError(f"{name} must be a lowercase SHA-256 digest")
    if "model_sha256" in config and "model_file" not in opts:
        raise ValueError("model_sha256 requires session.model_file")
    if "mask_sha256" in config and "protect_mask" not in (refiner or {}):
        raise ValueError("mask_sha256 requires refinement.protect_mask")
    if "model_dirs" in opts:
        if not isinstance(opts["model_dirs"], list):
            raise ValueError("RasterMoves model_dirs must be a list of paths")
        for path in opts["model_dirs"]:
            _path(path)
    step = number(config.get("depth_step", DEFAULT_DEPTH_STEP), "RasterMoves depth_step",
                  minimum=MIN_DEPTH_STEP, maximum=MAX_DEPTH_STEP)
    composite = config.get("lod_composite", "replace")
    if composite not in ("replace", "detail_only", "overlay"):
        raise ValueError("RasterMoves lod_composite must be replace, detail_only or overlay")
    if composite != "replace" and config.get("lod_feedback_mode") != "full":
        raise ValueError(f"RasterMoves {composite} requires lod_feedback_mode: full")
    number(config.get("lod_detail_gain", 1.65), "RasterMoves lod_detail_gain", minimum=0, maximum=4)
    overlay_detail = config.get("lod_overlay_detail", False)
    if type(overlay_detail) is not bool or ("lod_overlay_detail" in config and composite != "overlay"):
        raise ValueError("RasterMoves lod_overlay_detail must be boolean and requires lod_composite: overlay")
    if "lod_detail_gain" in config and composite != "detail_only" and not overlay_detail:
        raise ValueError("RasterMoves lod_detail_gain requires detail_only or a detail-only Overlay source")
    number(config.get("lod_overlay_opacity", 1), "RasterMoves lod_overlay_opacity", minimum=0, maximum=1)
    if "lod_overlay_opacity" in config and composite != "overlay":
        raise ValueError("RasterMoves lod_overlay_opacity requires lod_composite: overlay")
    if config.get("lod_feedback_mode", "visible") not in ("visible", "full"):
        raise ValueError("RasterMoves lod_feedback_mode must be visible or full")
    t = integer(config.get("tile_size", 256), "raster detail tile size", minimum=32, maximum=4096)
    if t % 2:
        raise ValueError("raster detail tile size must be even")
    integer(config.get("context_pad", 16), "raster detail parent halo", maximum=t)
    integer(config.get("seam_blend", min(8, t // 4)), "raster detail seam blend", maximum=t // 4)
    integer(config.get("cache_tiles", 128), "raster detail cached tile count", minimum=1, maximum=65536)
    number(config.get("lod_blend", 0.4), "raster detail level blend octaves", minimum=0.001, maximum=1)
    integer(config.get("lod_blend_frames", 0), "RasterMoves lod_blend_frames", maximum=MAX_LOD_BLEND_FRAMES)
    if config.get("lod_blend_mode", "frames") not in ("frames", "hybrid"):
        raise ValueError("RasterMoves lod_blend_mode must be frames or hybrid")
    if "lod_region_pixels" in config:
        integer(config["lod_region_pixels"], "RasterMoves lod_region_pixels", minimum=64, maximum=4096)
    if config.get("residency", "sequential") not in ("sequential", "resident"):
        raise ValueError("raster detail residency must be sequential or resident")
    keys = image.keys() & {"scale", "width", "height", "long_edge"}
    if len(keys) > 1:
        raise ValueError("choose one RasterMoves output sizing control")
    for key in keys:
        if key == "scale":
            number(image[key], key, minimum=step)
        else:
            integer(image[key], key, minimum=1)
    for key in image.keys() & {"force_tiling", "record_report"}:
        if type(image[key]) is not bool:
            raise ValueError(f"RasterMoves {key} must be boolean")


def _resolve(value, base):
    p = Path(value).expanduser()
    if not p.is_absolute() and base is None:
        raise ValueError("relative RasterMoves paths require the project directory")
    return str(p.resolve() if p.is_absolute() else (base / p).resolve())


class RasterMovesSession:
    """Lazily delegate native options to the installed RasterMoves API."""

    def __init__(self, config, base):
        validate_detail(config)
        self.config, self.base = detail_profile(config), base
        self.up = None
        self.refiner = None
        self.mask = None
        self.initialized = False
        self.generated_tiles = 0
        self.last_report = {}
        self._session_identity = self._refiner_identity = self._mask_identity = None
        self._verified = set()

    def configure(self, config):
        config = {
            k: v
            for k, v in config.items()
            if k
            in {"session", "upscale", "refinement", "residency", "model_sha256", "mask_sha256", "seed_scope", "depth_step"}
        }
        if self.config != config:
            self.config = deepcopy(config)
            self.initialized = False

    def _initialize(self):
        if self.initialized:
            return
        try:
            from rastermoves.pipeline import Upscaler
            from rastermoves.refinement.api import config_refiner, read_mask
        except ImportError as exc:
            raise ValueError(
                "Raster detail requires RasterMoves and its selected backend in this runtime"
            ) from exc
        self.make_up = Upscaler
        self.make_refiner = config_refiner
        self.session = dict(self.config.get("session", {}))
        self.session.setdefault("offline", True)
        self.refinement = normalize_source_controlnets(deepcopy(self.config.get("refinement") or {}))
        self.depth_step = self.config.get("depth_step", DEFAULT_DEPTH_STEP)
        self.options = dict(self.config.get("upscale", {}))
        if not self.options.keys() & {"scale", "width", "height", "long_edge"}:
            self.options["scale"] = self.depth_step
        # Saved projects cannot activate third-party Python entry points on
        # their own. The owner of the renderer explicitly trusts its plugins.
        if (self.session.get("external_plugins") or self.refinement.get("external_plugins")) and (
            os.environ.get("FRAMERUDIMENTS_TRUST_RASTERMOVES_PLUGINS") != "1"
        ):
            raise ValueError("RasterMoves Python plugins require FRAMERUDIMENTS_TRUST_RASTERMOVES_PLUGINS=1")
        for group in (self.session, self.refinement):
            for name in group.keys() & {"model_file", "cache_dir", "protect_mask"}:
                group[name] = _resolve(group[name], self.base)
        if "model_dirs" in self.session:
            self.session["model_dirs"] = [_resolve(p, self.base) for p in self.session["model_dirs"]]
        for key, path in (
            ("model_sha256", self.session.get("model_file")),
            ("mask_sha256", self.refinement.get("protect_mask")),
        ):
            if key in self.config:
                expected = self.config[key]
                identity_pin = key, path, expected
                if identity_pin not in self._verified:
                    if sha256(path) != expected:
                        raise ValueError(f"RasterMoves {key} mismatch")
                    self._verified.add(identity_pin)
        identity = self.session, self.config.get("model_sha256")
        if identity != self._session_identity:
            if self.up is not None:
                self.up.close()
                self.up = None
            self.last_report.pop("upscale", None)
            self._session_identity = identity
        if self.refinement:
            for key in ("cache_dir", "offline", "strict_checksums", "external_plugins"):
                if key in self.session:
                    self.refinement.setdefault(key, self.session[key])
            mask_path = self.refinement.pop("protect_mask", None)
            mask_identity = mask_path, self.config.get("mask_sha256")
            if mask_identity != self._mask_identity:
                self.mask = read_mask(mask_path)
                self._mask_identity = mask_identity
            # A different ordered model stack requires new resident weights.
            # Scale, guidance windows and preprocessing still reuse those weights.
            controls = self.refinement.get("options", {}).get("controlnets", ())
            refiner_identity = (
                {k: v for k, v in self.refinement.items() if k != "options"},
                tuple(selection["model"] for selection in controls),
            )
            if self.refiner is not None and refiner_identity == self._refiner_identity:
                # Native options are validated against the chosen spec without
                # discarding resident weights when only strength/seed etc move.
                from rastermoves.refinement.specs import RefineOptions

                self.refiner.options = RefineOptions(**self.refinement.get("options", {})).validate(
                    self.refiner.spec
                )
            else:
                if self.refiner is not None:
                    self.refiner.close()
                self.refiner = self.make_refiner(self.refinement)
                self._refiner_identity = refiner_identity
        elif self.refiner is not None:
            self.refiner.close()
            self.refiner = self.mask = None
            self._refiner_identity = self._mask_identity = None
            self.last_report.pop("refinement", None)
        self.initialized = True

    def tile(self, parent, source_mask=None, *, coordinates=None, refine=True, exact_gain=None, full_frame=False):
        self._initialize()
        sequential = self.refiner is not None and self.config.get("residency", "sequential") == "sequential"
        if sequential:
            self.refiner.close()
        if self.up is None:
            self.up = self.make_up(**self.session)
        try:
            loaded = self.up.load()
            if loaded.scale < 2 and self.refiner is None:
                raise ValueError(
                    "a 1× RasterMoves model needs diffusion refinement to create a scale-changing level"
                )
            if loaded.scale < self.depth_step and (self.refiner is None or full_frame):
                raise ValueError(
                    "RasterMoves depth_step exceeds the native model scale for this stage; "
                    "choose a smaller step or a native upscaler for the whole-frame prepass"
                )
            options = dict(self.options)
            if (exact_gain is not None or full_frame) and "max_output_mp" not in options:
                # Size this job for its actual native pass, honouring any
                # explicitly authored backend budget instead of a fixed cap.
                factor = max(float(loaded.scale), self.depth_step)
                required = round(parent.width*factor)*round(parent.height*factor)
                options["max_output_mp"] = (required+1)/1_000_000
            options.setdefault("record_report", "upscale" not in self.last_report)
            if "seed" in options:
                from inspect import signature

                if "seed" not in signature(self.up.upscale_image).parameters:
                    raise ValueError("Upscaler seed requires the RasterMoves seed-capable update")
                if coordinates is not None:
                    options["seed"] = spatial_seed(options["seed"], "upscale", *coordinates)
            image = self.up.upscale_image(parent, **options)
            if self.up.last_report:
                self.last_report["upscale"] = self.up.last_report
        finally:
            if sequential:
                self.up.close()
                self.up = None
        target = tuple(round(n * self.depth_step) for n in parent.size)
        if any(actual < required for actual, required in zip(image.size, target)):
            raise ValueError(f"RasterMoves output sizing must supply at least {self.depth_step:g}× each crop dimension")
        if (full_frame or exact_gain is not None) and image.size != target:
            raise ValueError("RasterMoves exact strategy requires the requested integer output dimensions")
        baseline = image.copy() if exact_gain is not None else None
        if self.refiner is not None and refine:
            image = self.refine_stage(image, source_mask, coordinates=coordinates)
        if exact_gain is not None:
            image = exact_parent_detail(parent, baseline, image, gain=exact_gain)
        self.generated_tiles += 1
        return image

    def refine_stage(self, image, source_mask, *, coordinates=None):
        """Refine an existing raster without running a second native upscale."""
        self._initialize()
        if self.refiner is None:
            return image
        if self.config.get("residency", "sequential") == "sequential" and self.up is not None:
            self.up.close()
            self.up = None
        mask = source_mask(image.size, self.mask) if self.mask is not None else None
        authored = self.refiner.options if coordinates is not None else None
        if coordinates is not None:
            self.refiner.options = replace(authored, seed=spatial_seed(authored.seed, "refinement", *coordinates))
        try:
            result = self.refiner.refine_image(image, protect_mask=mask)
            self.last_report["refinement"] = self.refiner.last_report
        finally:
            if coordinates is not None:
                self.refiner.options = authored
        if result.size != image.size:
            raise ValueError("RasterMoves refinement changed the generated raster size")
        return result

    def close(self):
        try:
            if self.up is not None:
                self.up.close()
        finally:
            self.up = None
            if self.refiner is not None:
                self.refiner.close()
                self.refiner = None
            self.initialized = False


def spatial_seed(root, stage, level, column, row):
    key = f"framerudiments-raster-detail-v1:{stage}:{root}:{level}:{column}:{row}".encode("ascii")
    return int.from_bytes(digest(key).digest()[:8], "big") & MAX_SEED


def lock_structure(generated, baseline, amount, radius):
    """Anchor broad colour and shape, keeping high-frequency generated residuals."""
    import numpy as np

    current = generated.convert("RGBA").convert("RGBa")
    anchor = baseline.convert("RGBA").convert("RGBa")
    blur = ImageFilter.GaussianBlur(radius)
    corrected = np.asarray(current, dtype=np.float32).copy()
    for i, (actual, original) in enumerate(zip(current.split()[:3], anchor.split()[:3])):
        model_low = np.asarray(actual.filter(blur), dtype=np.float32)
        source_low = np.asarray(original.filter(blur), dtype=np.float32)
        corrected[..., i] += amount * (source_low - model_low)
    # Only correct premultiplied colour; RasterMoves still owns alpha.
    corrected[..., :3] = np.clip(corrected[..., :3], 0, corrected[..., 3:4])
    return Image.fromarray(np.rint(corrected).astype(np.uint8), "RGBa").convert("RGBA")


class DetailPyramid(DeepZoomBitmap):
    """Infinite-by-construction (coordinate precision bounded) virtual tiles with geometric depth spacing."""

    def __init__(self, source, config, session, cache, stack, feedback=None, anchor=(0, 0), trees=None):
        self.source = source
        self.session = session
        self.config = config
        self.timeline_structure = config.get("_timeline_structure", False)
        self.stack = stack
        self.trees = trees
        self.structure = config.get("structure_lock", 0)
        self.structure_radius = config.get("structure_radius", 3)
        self.hits = self.built = 0
        self.built_by_depth = Counter()
        self.refined_by_depth = Counter()
        self.shared_cache = cache
        if isinstance(source, Image.Image):
            self.width, self.height = source.size
            # Hold the actual image while a frame evaluates. Exact pixel hashes
            # separate changing content in different frames and seek order.
            self.source_key = (source.size, digest(source.tobytes()).digest())
        else:
            self.width, self.height = source.width, source.height
            self.source_key = (source.manifest, source.width, source.height)
        self.max_level = 0  # Level zero here is the original bitmap's finest level.
        self.tile_size = config.get("tile_size", 256)
        self.halo = config.get("context_pad", 16)
        self.blend = config.get("seam_blend", min(8, self.tile_size // 4))
        self.cache_tiles = config.get("cache_tiles", 128)
        self.fade = config.get("lod_blend", 0.4)
        self.depth_step = config.get("depth_step", DEFAULT_DEPTH_STEP)
        self.full_feedback = config.get("lod_feedback_mode", "visible") == "full"
        self.composite = config.get("lod_composite", "replace")
        self.detail_only = self.composite == "detail_only"
        self.overlay_detail = config.get("lod_overlay_detail", False)
        self.detail_source = self.detail_only or self.overlay_detail
        self.detail_gain = config.get("lod_detail_gain", 1.65)
        self.overlay_opacity = config.get("lod_overlay_opacity", 1)
        self.feedback = {} if self.full_feedback else (feedback or {})
        self.region = config.get("lod_region_pixels")
        self.anchor = tuple(anchor)

        # Include only causal changes in each cache key. New depths must not
        # invalidate tiles already generated at coarser depths.
        self.lineage = {0: ()}
        for level, weights in sorted(self.feedback.items()):
            previous = self.lineage.get(level - 1, ())
            change = () if not self.region and weights == {level - 1: 1.0} else ((level, tuple(sorted(weights.items()))),)
            self.lineage[level] = previous + change

    def _level_divisor(self, level):
        return 1 / self.depth_step ** level

    def level_size(self, level):
        if isinstance(self.depth_step, int) or self.depth_step.is_integer():
            factor = int(self.depth_step) ** level
            return self.width * factor, self.height * factor
        factor = self.depth_step ** level
        return ceil(self.width * factor), ceil(self.height * factor)

    def _check_precision(self, level):
        if max(self.level_size(level)).bit_length() > 53:
            raise ValueError("raster detail exceeded addressable pixel precision; rebase on a deeper crop")

    def region_tiles(self, level, box):
        left, top, right, bottom = box
        w,h = self.level_size(level)
        t,pad = self.tile_size,self.blend
        for y in range(max(0,top-pad)//t,min(h-1,bottom-1+pad)//t+1):
            for x in range(max(0,left-pad)//t,min(w-1,right-1+pad)//t+1):
                yield level,x,y

    def parent_box(self, level, x, y):
        t,b = self.tile_size,self.blend
        w,h = self.level_size(level)
        x0,y0 = max(0,x*t-b),max(0,y*t-b)
        x1,y1 = min(w,(x+1)*t+b),min(h,(y+1)*t+b)
        pw,ph = self.level_size(level-1)
        pad = max(self.halo,ceil(2*self.structure_radius)) if self.structure else self.halo
        step = self.depth_step
        return (max(0,floor(x0/step)-pad),max(0,floor(y0/step)-pad),
                min(pw,ceil(x1/step)+pad),min(ph,ceil(y1/step)+pad))

    def prebuild_timeline(self, plan):
        """Build the planned grid and its parent inputs once in causal order."""
        keys = set()
        # Close over padded parent dependencies before inference. Regional
        # display fades aren't baked into this world-space asset cache.
        for depth,_ in reversed(plan.boxes_by_depth):
            self._check_precision(depth)
            for box in plan.pixel_regions(depth,self.level_size(depth),filter_halo=8 if self.detail_source else 2):
                keys.update(self.region_tiles(depth,box))
        pending = list(keys)
        while pending:
            level,x,y = pending.pop()
            if level <= 1:
                continue
            for dep in self.region_tiles(level-1,self.parent_box(level,x,y)):
                if dep not in keys:
                    keys.add(dep)
                    pending.append(dep)
        # Eager generation explicitly keeps the finite shot resident even
        # when the normal on-demand tile LRU is smaller than the shot.
        self.cache_tiles = max(self.cache_tiles,len(keys))
        for level,x,y in sorted(keys):
            self.cached(level,x,y)
        return len(keys)

    def read_region(self, level, box):
        left, top, right, bottom = box
        w, h = self.level_size(level)
        if not (0 <= left < right <= w and 0 <= top < bottom <= h):
            raise ValueError(f"RasterMoves region outside the depth-{level} pixel grid: {box!r}")
        if level == 0:
            if isinstance(self.source, Image.Image):
                return self.source.crop(box)
            return self.source.read_region(self.source.max_level, box)
        import numpy as np

        t = self.tile_size
        span = np.zeros((bottom - top, right - left, 4), dtype=np.float32)
        total = np.zeros(span.shape[:2], dtype=np.float32)
        for _, x, y in self.region_tiles(level, box):
            tile, (tx, ty) = self.cached(level, x, y)
            lx, ly, rx, ry = (
                max(left, tx),
                max(top, ty),
                min(right, tx + tile.width),
                min(bottom, ty + tile.height),
            )
            if rx <= lx or ry <= ly:
                continue
            rgba = np.asarray(
                tile.crop((lx - tx, ly - ty, rx - tx, ry - ty)).convert("RGBa"), dtype=np.float32
            )
            wx = self._weight(lx, rx, x * t, min((x + 1) * t, w), w)
            wy = self._weight(ly, ry, y * t, min((y + 1) * t, h), h)
            mask = wy[:, None] * wx[None, :]
            ys, xs = slice(ly - top, ry - top), slice(lx - left, rx - left)
            span[ys, xs] += rgba * mask[..., None]
            total[ys, xs] += mask
        # Coverage is geometric, not the colour or alpha of the tile. A
        # transparent generated pixel is valid; an absent in-bounds pixel
        # may not be sampled as black and fed into a deeper model pass.
        if not np.all(total > 0):
            raise ValueError(f"RasterMoves generated pixel coverage incomplete at depth {level}: {box!r}")
        return Image.fromarray(np.uint8(np.rint(span / total[..., None])), "RGBa").convert("RGBA")

    def _weight(self, start, end, c0, c1, length):
        import numpy as np

        if not self.blend:
            return np.ones(end - start, dtype=np.float32)
        x = np.arange(start - c0, end - c0, dtype=np.float32) + 0.5
        b = self.blend
        a = np.clip((x + b) / (2 * b), 0, 1) if c0 > 0 else 1
        z = np.clip(((c1 - c0) - x + b) / (2 * b), 0, 1) if c1 < length else 1
        return np.broadcast_to(a * z, (end - start,))

    def _detail_window(self, size, window):
        """Apply the detail filter in layer pixels, before camera sampling."""
        w, h = self.level_size(window.level)
        left, top, right, bottom = window.roi
        halo = 6
        extended = replace(window, roi=(max(0, left-halo), max(0, top-halo),
                                        min(w, right+halo), min(h, bottom+halo)))
        return self._render_window(
            size, extended, prepare=lambda image: detail_plane(image, gain=self.detail_gain if self.overlay_detail else 1)
        )

    def region_view(self, level, size, left, top, step, opacity=1.0, *, detail=False):
        """Project only this layer's available footprint, with feathered edges."""
        import numpy as np

        w, h = self.level_size(level)
        rw, rh = (min(self.region, dim) if level else dim for dim in (w, h))
        lx, ly = ((dim - r) * (.5 + anchor) for dim, r, anchor in zip((w, h), (rw, rh), self.anchor))
        rx, ry = lx + rw, ly + rh
        x0, x1 = (max(0, min(size[0], ceil((x - left) / step - .5))) for x in (lx, rx))
        y0, y1 = (max(0, min(size[1], ceil((y - top) / step - .5))) for y in (ly, ry))
        if x1 <= x0 or y1 <= y0:
            return Image.new("RGBA", size)
        roi = (max(0, floor(left+x0*step)-2), max(0, floor(top+y0*step)-2),
               min(w, ceil(left+x1*step)+2), min(h, ceil(top+y1*step)+2))
        window = TileWindow(level, (x0, y0, x1, y1), left, top, step, roi)
        rgba = self._detail_window(size, window) if detail else self._render_window(size, window)
        if level:
            xs = left + (np.arange(x0, x1) + .5) * step
            ys = top + (np.arange(y0, y1) + .5) * step
            edge = np.minimum(np.minimum(xs-lx, rx-xs)[None, :], np.minimum(ys-ly, ry-ys)[:, None])
            a = np.clip(edge / max(1, min(rw, rh) * .07), 0, 1)
            pixels = np.asarray(rgba.getchannel("A").crop(window.destination), dtype=np.float64)
            feather = np.rint(pixels * opacity * a * a * (3-2*a)).astype("uint8")
            alpha = Image.new("L", size)
            alpha.paste(Image.fromarray(feather), (x0, y0))
            rgba.putalpha(alpha)
        return rgba

    def visible_parent(self, level, box):
        previous = level - 1
        if self.full_feedback:
            return self.read_region(previous, box)
        if self.region:
            left, top, right, bottom = box
            size = right-left, bottom-top
            parts = {0: 1.0, **self.feedback.get(level, {})}
            result = Image.new("RGBA", size)
            for depth, opacity in sorted(parts.items()):
                step = self.depth_step ** (depth - previous)
                result.alpha_composite(self.region_view(depth, size, left*step, top*step, step, opacity))
            return result
        weights = self.feedback.get(level, {previous: 1.0})
        if weights == {previous: 1.0}:
            return self.read_region(previous, box)
        left, top, right, bottom = box
        size = right - left, bottom - top

        def source_at(depth):
            if depth == previous:
                return self.read_region(depth, box).convert("RGBa")
            step = self.depth_step ** (depth - previous)
            w, h = self.level_size(depth)
            x0, y0 = max(0, int(left * step) - 2), max(0, int(top * step) - 2)
            x1, y1 = min(w, ceil(right * step) + 2), min(h, ceil(bottom * step) + 2)
            base = self.read_region(depth, (x0, y0, x1, y1)).convert("RGBa")
            return base.transform(size, Image.Transform.AFFINE,
                                  (step, 0, left * step - x0, 0, step, top * step - y0),
                                  Image.Resampling.BICUBIC)

        return blend_depth_views(weights, source_at, premultiplied=True)

    def cached(self, level, x, y):
        lineage = self.stack if self.trees is None else self.trees.key(level)
        key = lineage, self.source_key, level, x, y, self.region, self.anchor if self.region else (), self.lineage.get(level, ())
        if key in self.shared_cache:
            self.hits += 1
            self.shared_cache.move_to_end(key)
            return self.shared_cache[key]
        t, b = self.tile_size, self.blend
        width, height = self.level_size(level)
        x0, y0 = max(0, x * t - b), max(0, y * t - b)
        x1, y1 = min(width, (x + 1) * t + b), min(height, (y + 1) * t + b)
        step = self.depth_step
        left,top,right,bottom = self.parent_box(level,x,y)
        parent = self.visible_parent(level, (left, top, right, bottom))

        def source_mask(size, mask):
            if mask.size != (self.width, self.height):
                raise ValueError("RasterMoves protection mask must match the original source dimensions")
            div = step ** (level - 1)
            return mask.transform(
                size,
                Image.Transform.AFFINE,
                ((right - left) / div / size[0], 0, left / div, 0, (bottom - top) / div / size[1], top / div),
                Image.Resampling.BILINEAR,
            )

        cfg = self.config if self.trees is None else self.trees.config(level)
        if self.trees is not None:
            # Ancestor reads above can recursively select a different session.
            self.session.configure(cfg)
        mix, structure = cfg.get("mix", 1.), cfg.get("structure_lock", 0.)
        expected = tuple(round(n * step) for n in parent.size)
        baseline = parent.resize(expected, Image.Resampling.BICUBIC) if mix < 1 or structure else None
        spatial = cfg.get("seed_scope", "shared") == "spatial"
        coordinates = {"coordinates": (level, x, y)} if spatial else {}
        if self.timeline_structure and mix > 0:
            settings = self.trees.settings(level) if self.trees is not None else depth_settings(cfg, level-1)
            seed = None if "seed" in settings else coordinates.get("coordinates")
            gen = make_zoom_depth(self.session, parent, cfg, settings, source_mask, seed,
                                 gain=cfg.get("lod_new_detail_gain", 1.35))
            refined = bool(cfg.get("refinement") and (settings["structure_strength"] or settings["detail_strength"]))
        elif mix > 0:
            gen = self.session.tile(parent,source_mask,**coordinates)
            refined = bool((self.session.last_report.get("refinement") or {}).get("generative"))
        else:
            gen,refined = baseline,False
        self.built_by_depth[level] += 1
        if refined:
            self.refined_by_depth[level] += 1
        if gen.size != expected:
            gen = gen.resize(expected, Image.Resampling.LANCZOS)
        if structure and mix > 0:
            gen = lock_structure(gen, baseline, structure, cfg.get("structure_radius", 3))
        if 0 < mix < 1:
            gen = Image.blend(
                baseline.convert("RGBa"), gen.convert("RGBA").convert("RGBa"), mix
            ).convert("RGBA")
        self.built += 1
        # Align every padded inference result to the same global child
        # grid. Fractional steps can place a parent edge between child pixels.
        ox, oy = x0 - step * left, y0 - step * top
        if float(step).is_integer():
            tile_image = gen.convert("RGBA").crop((int(ox), int(oy), int(ox) + x1-x0, int(oy) + y1-y0))
        else:
            import numpy as np

            sx, sy = (out / (n * step) for out, n in zip(gen.size, parent.size))
            # An odd source size can leave a partial pixel on a child edge.
            # Extend the edge samples for filtering; plan() still clips the
            # rendered image to the true, unrounded source extent.
            pixels = np.pad(np.asarray(gen.convert("RGBa")), ((2, 2), (2, 2), (0, 0)), mode="edge")
            grid = Image.fromarray(pixels, "RGBa")
            tile_image = grid.transform(
                (x1-x0, y1-y0), Image.Transform.AFFINE, (sx, 0, 2 + ox*sx, 0, sy, 2 + oy*sy),
                Image.Resampling.BICUBIC,
            ).convert("RGBA")
        tile = tile_image, (x0, y0)
        self.shared_cache[key] = tile
        while len(self.shared_cache) > self.cache_tiles:
            self.shared_cache.popitem(last=False)
        return tile

    def _composite_depths(self, size, camera, original_render, opacities):
        result = original_render()
        if self.detail_source and self.detail_gain == 0:
            return result
        for level, opacity in sorted(opacities.items()):
            if self.composite == "overlay":
                opacity *= self.overlay_opacity
            if opacity <= 0:
                continue
            self._check_precision(level)
            window = self.plan(size, camera, level=level)
            if window is None:
                continue
            if self.region:
                patch = self.region_view(level, size, window.left, window.top, window.step, opacity, detail=self.detail_source)
            else:
                patch = (self._detail_window(size, window) if self.detail_source
                         else self._render_window(size, window))
                if opacity < 1:
                    patch.putalpha(patch.getchannel("A").point(lambda v: round(v * opacity)))
            if self.detail_only:
                result = add_detail(result, patch, self.detail_gain)
            else:
                result = overlay_colour(result, patch)
        return result

    def generate(self, size, camera, original_render, *, depth_weights=None, regional_opacity=None):
        ratio = camera.get("field_camera_zoom", 1) / self.native_zoom(size)
        if ratio <= 1:
            return original_render()
        if self.composite != "replace":
            if self.region:
                opacities = regional_opacity or {}
            elif depth_weights is not None:
                # A conventional fade blends complete views. Detail-only is
                # cumulative: a deeper requested view also carries forward the earlier layers.
                opacities = {i: sum(w for level, w in depth_weights.items() if level >= i)
                             for i in range(1, max(depth_weights) + 1)}
            else:
                level = depth_for_zoom(ratio, 1, self.depth_step)
                opacities = dict.fromkeys(range(1, level), 1.)
                opacities[level] = depth_fade_weight(ratio, level, self.depth_step, self.fade)
            return self._composite_depths(size, camera, original_render, opacities)
        if self.region:
            result = original_render()
            for level, opacity in sorted((regional_opacity or {}).items()):
                self._check_precision(level)
                window = self.plan(size, camera, level=level)
                if window is not None:
                    result.alpha_composite(self.region_view(level, size, window.left, window.top, window.step, opacity))
            return result
        level = depth_for_zoom(ratio, 1, self.depth_step)
        self._check_precision(level)
        if depth_weights is not None:
            def source_at(depth):
                self._check_precision(depth)
                if depth == 0:
                    return original_render()
                window = self.plan(size, camera, level=depth)
                return self._render_window(size, window) if window is not None else Image.new("RGBA", size)
            return blend_depth_views(depth_weights, source_at)
        fin = self.plan(size, camera, level=level)
        if fin is None:
            return Image.new("RGBA", size)
        weight = depth_fade_weight(ratio, level, self.depth_step, self.fade)
        high = self._render_window(size, fin)
        if weight >= 1:
            return high
        if level == 1:
            low = original_render()
        else:
            coarse = self.plan(size, camera, level=level - 1)
            low = self._render_window(size, coarse) if coarse is not None else Image.new("RGBA", size)
        return Image.blend(low.convert("RGBa"), high.convert("RGBa"), weight).convert("RGBA")


def _stack_identity(config):
    """Canonical authored inference settings (frame time and diagnostics excluded)."""
    geometry = {k: config[k] for k in config.keys() & {"tile_size", "context_pad", "seam_blend"}}
    geometry.setdefault("tile_size", 256)
    geometry.setdefault("context_pad", 16)
    geometry.setdefault("seam_blend", min(8, geometry["tile_size"] // 4))
    session = dict(
        device="auto",
        backend="auto",
        precision="fp32",
        offline=True,
        strict_checksums=False,
        extra_arches=False,
        model_dirs=[],
        external_plugins=False,
    )
    session.update(config.get("session", {}))
    upscale = dict(tile=256, overlap=32, tile_pad=16, alpha="lanczos", max_output_mp=64, force_tiling=False)
    upscale.update(config.get("upscale", {}))
    upscale.pop("record_report", None)
    if (
        "seed" in upscale
        and not session["external_plugins"]
        and session["backend"] in {"auto", "onnx", "spandrel"}
    ):
        # Built-in transports do not apply a stochastic seed. Distinguish
        # opting into the seed API, but not two equivalent requested values.
        upscale["seed"] = "not-applicable"
    if not upscale.keys() & {"scale", "width", "height", "long_edge"}:
        upscale["scale"] = config.get("depth_step", DEFAULT_DEPTH_STEP)
    refinement = deepcopy(config.get("refinement"))
    if refinement:
        normalize_source_controlnets(refinement)
        options = dict(
            strength=0.22,
            steps=40,
            guidance=5,
            control_scale=1,
            seed=0,
            prompt="",
            negative_prompt="",
            prompt_to=None,
            negative_prompt_to=None,
            prompt_mix=0,
            prompt_strength=None,
            prompt_to_strength=None,
            tile=None,
            overlap=64,
            blend=1,
            color_match=False,
            mask_feather=0,
            max_output_mp=64,
        )
        options.update(refinement.get("options", {}))
        if options["tile"] is None and refinement.get("refiner") in {"sd15-tile", "sdxl-tile"}:
            options["tile"] = 1024 if refinement["refiner"] == "sdxl-tile" else 512
        refinement["options"] = options
        for k in ("cache_dir", "offline", "strict_checksums", "external_plugins"):
            if k in session:
                refinement.setdefault(k, session[k])
        for k, v in dict(
            device="auto", precision="auto", offload="none", vae_tiling=True, scheduler="ddim"
        ).items():
            refinement.setdefault(k, v)
    values = dict(
        session=session,
        upscale=upscale,
        refinement=refinement,
        mix=config.get("mix", 1),
        geometry=geometry,
        depth_step=config.get("depth_step", DEFAULT_DEPTH_STEP),
        lod_feedback_mode=config.get("lod_feedback_mode", "visible"),
        model_sha256=config.get("model_sha256"),
        mask_sha256=config.get("mask_sha256"),
        seed_scope=config.get("seed_scope", "shared"),
        structure_lock=config.get("structure_lock", 0),
        structure_radius=config.get("structure_radius", 3) if config.get("structure_lock", 0) else None,
    )
    # Include implicit schedules so a saved stack cannot alias a different factory ramp.
    if "lod_structure_strength" not in config:
        values["default_structure_ramp"] = STRUCTURE_RAMP
    if "lod_detail_strength" not in config and "strength" not in (config.get("refinement") or {}).get("options", {}):
        values["default_detail_ramp"] = DETAIL_RAMP
    for key in ("lod_generation", "lod_generated_size", "lod_depth_settings", "lod_structure_strength",
                "lod_detail_strength"):
        if key in config:
            values[key] = config[key]

    def canonical(value):
        if isinstance(value, dict):
            return {k: canonical(v) for k, v in value.items()}
        if isinstance(value, list):
            return [canonical(v) for v in value]
        if type(value) is float and value.is_integer():
            return int(value)
        return value

    return digest(
        json.dumps(canonical(values), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class RasterDetail:
    """Own only the optional engine and tile cache; lifecycle follows the graph."""

    def __init__(self, config, *, base=None):
        self.cache = OrderedDict()
        self.stack_reports = OrderedDict()
        self.refined_by_depth = Counter()
        self.engine = RasterMovesSession(config, base)
        self.sample = {}
        self._coverage_key = None
        self._coverage_textures = {}
        self._integrated_atlas = None
        self._pan_cache = None
        self._timeline_plan = None
        self._timeline_prebuilt = None

    def render(self, source, size, camera, original_render, *, blend_frames=0, past_zooms=(),
               feedback=None, regional_opacity=None, timeline=None, branches=None):
        config = detail_profile(camera[DETAIL_KEY])
        stage_keys = {"lod_depth_settings", "lod_structure_strength", "lod_detail_strength", "lod_new_detail_gain"}
        stage_authored = stage_keys & config.keys()
        # All versions of a tree use the same sampling grid and generation path.
        # The branch may still change the native model, options, or per-depth tuning.
        def normalize(settings):
            settings = deepcopy(settings)
            if timeline is not None or branches is not None:
                settings["lod_feedback_mode"] = "full"
                mode = settings.get("lod_generation", "structure_detail" if stage_authored else None)
                if mode is None and stage_keys & settings.keys():
                    raise ValueError("RasterMoves tiled depth-tree stage settings require base lod_generation: structure_detail")
                if mode == "exact_parent":
                    raise ValueError("RasterMoves exact_parent belongs to fixed coverage stacks, not timeline tiles")
                if mode == "structure_detail":
                    step = settings.get("depth_step", DEFAULT_DEPTH_STEP)
                    upscale = settings.setdefault("upscale", {})
                    if (not float(step).is_integer() or upscale.keys() & {"width", "height", "long_edge"}
                            or upscale.get("scale", step) != step):
                        raise ValueError("RasterMoves timeline structure_detail needs integer depth_step and matching upscale scale")
                    settings["lod_generation"] = mode
                    settings["_timeline_structure"] = True
                    upscale["scale"] = int(step)
            return settings

        config = normalize(config)
        # Deterministic settings, not video frame IDs or output timestamps.
        # Pose/LOD controls affect selection, not tile identity.
        stack = _stack_identity(config)
        self.engine.configure(config)
        pipeline = DetailPyramid(source, config, self.engine, self.cache, stack, feedback=feedback,
                                 anchor=camera.get("field_camera_anchor", (0, 0)))
        if branches is not None:
            native = pipeline.native_zoom(size)
            step = pipeline.depth_step
            def depth_at(zoom):
                return depth_for_zoom(zoom, native, step)
            pipeline.trees = DepthLineage(config, branches, depth_at, _stack_identity, start=1, normalize=normalize)
            stack = pipeline.trees.key(depth_at(camera.get("field_camera_zoom", 1)))
        before = self.engine.generated_tiles
        plan = None
        prebuilt_count = None
        if timeline is not None:
            native = pipeline.native_zoom(size)
            dims = (pipeline.width,pipeline.height)
            coarser = bool(blend_frames or pipeline.composite != "replace")
            key = (timeline,dims,tuple(size),native,pipeline.depth_step,coarser)
            if self._timeline_plan is None or self._timeline_plan[0] != key:
                self._timeline_plan = key,compile_timeline_depth_plan(
                    timeline,dims,size,native,pipeline.depth_step,all_coarser=coarser)
            plan = self._timeline_plan[1]
            if config.get("lod_prebuild"):
                prebuild_key = (key,stack,pipeline.source_key)
                if self._timeline_prebuilt is None or self._timeline_prebuilt[0] != prebuild_key:
                    prebuilt_count = pipeline.prebuild_timeline(plan)
                    self._timeline_prebuilt = prebuild_key,prebuilt_count
                else:
                    prebuilt_count = self._timeline_prebuilt[1]
                    pipeline.cache_tiles = max(pipeline.cache_tiles,prebuilt_count)
        weights = frame_depth_weights(
            camera.get("field_camera_zoom", 1), pipeline.native_zoom(size), blend_frames, past_zooms,
            depth_step=pipeline.depth_step,
            zoom_blend=pipeline.fade if config.get("lod_blend_mode") == "hybrid" else None,
        ) if blend_frames else None
        out = pipeline.generate(size, camera, original_render, depth_weights=weights, regional_opacity=regional_opacity)
        self.refined_by_depth.update(pipeline.refined_by_depth)
        if self.engine.generated_tiles != before:
            self.stack_reports[stack] = deepcopy(self.engine.last_report)
            self.stack_reports.move_to_end(stack)
        while len(self.stack_reports) > config.get("cache_tiles", 128):
            self.stack_reports.popitem(last=False)
        self.sample = dict(
            stack_sha256=stack,
            depth_step=pipeline.depth_step,
            lod_feedback_mode=config.get("lod_feedback_mode", "visible"),
            lod_composite=config.get("lod_composite", "replace"),
            new_tiles=pipeline.built,
            model_calls=self.engine.generated_tiles - before,
            new_tiles_by_depth=dict(sorted(pipeline.built_by_depth.items())),
            new_refined_tiles_by_depth=dict(sorted(pipeline.refined_by_depth.items())),
            reused_tiles=pipeline.hits,
            mix=config.get("mix", 1.0),
            seed_scope=config.get("seed_scope", "shared"),
            requested_upscale_seed=config.get("upscale", {}).get("seed"),
            requested_refiner_seed=(config.get("refinement") or {}).get("options", {}).get("seed"),
            structure_lock=config.get("structure_lock", 0),
        )
        if pipeline.trees is not None:
            self.sample["depth_tree"] = pipeline.trees.report()
        if plan is not None:
            self.sample.update(strategy="timeline", timeline_depth_coverage=plan.report(),
                               timeline_prebuilt_tiles=prebuilt_count)
        if weights is not None:
            self.sample.update(lod_blend_frames=blend_frames,
                               lod_blend_mode=config.get("lod_blend_mode", "frames"),
                               lod_feedback_depth_weights=dict(pipeline.feedback))
            if config.get("lod_region_pixels"):
                self.sample.update(lod_region_pixels=config["lod_region_pixels"],
                                   visible_depth_opacity=dict(regional_opacity or {}))
            else:
                self.sample.update(visible_depth_weights=weights)
        return out

    def render_exact(self, source, size, camera, original_render, *, schedule=None, max_zoom=None,
                     branches=None, branch_zooms=()):
        """Preserve each parent pixel while rendering a full-frame, fixed-anchor chain."""
        config = detail_profile(camera[DETAIL_KEY])
        zoom = camera.get("field_camera_zoom", 1)
        if zoom < 1:
            self.native_sample()
            return original_render()
        step = int(config.get("depth_step", DEFAULT_DEPTH_STEP))
        gain = config.get("lod_new_detail_gain", 1.35)
        reveal = config.get("lod_reveal")
        coverage = reveal != "cadence"
        modern = config.get("lod_generation", "structure_detail" if coverage else "exact_parent") == "structure_detail"
        first = config.get("lod_first_zoom", step) if coverage else first_handoff(source, size, config)
        if coverage and first <= 1:
            raise ValueError("the first nested RasterMoves layer must have a zoom above one")
        configured_size = tuple(config.get("lod_generated_size", (size[0]*step, size[1]*step)))
        if modern and (configured_size[0]*size[1] != configured_size[1]*size[0]
                       or any(d % step for d in configured_size)):
            raise ValueError("RasterMoves generated dimensions must match the viewport aspect and divide by depth_step")
        working_size = tuple(d // step for d in configured_size)
        anchor = tuple(camera.get("field_camera_anchor", (0, 0)))
        def normalize(settings):
            settings = deepcopy(settings)
            settings["lod_feedback_mode"] = "full"
            upscale = settings.setdefault("upscale", {})
            upscale["scale"] = step
            if modern:
                for key, val in dict(tile=192, overlap=20, tile_pad=16, force_tiling=True).items():
                    upscale.setdefault(key, val)
            if settings.get("refinement"):
                options = settings["refinement"].setdefault("options", {})
                if not options.get("prompt_to"):
                    options.setdefault("prompt_strength", .5)
            settings["lod_generation"] = "structure_detail" if modern else "exact_parent"
            if modern:
                settings["lod_generated_size"] = configured_size
            return settings

        config = normalize(config)
        stack = _stack_identity(config)
        unprompted = _stack_identity({**config, "refinement": None, "mask_sha256": None})
        stage_key = json.dumps({k: config[k] for k in
                                ("lod_depth_settings", "lod_structure_strength", "lod_detail_strength")
                                if k in config}, sort_keys=True)
        generation_key = (modern, configured_size, stage_key)
        self.engine.configure(config)
        if isinstance(source, Image.Image):
            source_key = (source.size, digest(source.tobytes()).digest())
            def get_source():
                return source
        else:
            source_key = (source.manifest, source.width, source.height)

            def get_source():
                return source.read_region(source.max_level, (0, 0, source.width, source.height))

        def layer_zoom(i):
            return 1 if i <= 0 else first * step ** (i-1)

        before = self.engine.generated_tiles
        hits = 0
        new = Counter()
        level = layer_for_zoom(zoom, first, step)
        last = level
        if coverage:
            planned = (layer_for_zoom(max(zoom, max_zoom), first, step)
                       if max_zoom is not None else level + 1)
            last = config.get("lod_depth_count", planned + 1) - 1
        planned_geometry = bool(PAN_KEYS & config.keys())
        target_zoom = config.get("lod_target_zoom")
        if target_zoom is not None:
            last = planned_depth(target_zoom, first, step)
            requested_zoom = max(zoom, max_zoom or 1)
            if requested_zoom > target_zoom and not isclose(requested_zoom, target_zoom, rel_tol=1e-12):
                raise ValueError("RasterMoves camera exceeds lod_target_zoom")
        targets = config.get("lod_depth_targets", {})
        if targets and max(int(k) for k in targets) > last+1:
            if target_zoom is not None or "lod_depth_count" in config:
                raise ValueError("RasterMoves depth target lies beyond the configured depth stack")
            last = max(int(k) for k in targets)-1
        births = [layer_zoom(i) for i in range(last+1)]
        # An implicit stack that grows with every frame has no stable last
        # level. Integrating that moving boundary would change older frames.
        planned_end = max_zoom is not None or target_zoom is not None or "lod_depth_count" in config
        use_atlas = (reveal in (None, "integrated") and modern and first == step == 2
                     and planned_end and 1 <= last <= 40 and not targets and "lod_pan_window" not in config)
        if reveal == "integrated" and not use_atlas:
            raise ValueError("RasterMoves integrated reveal needs 1–40 planned doublings. "
                             "Set a zoom timeline, lod_depth_count or lod_target_zoom.")
        branch_depths = tuple(layer_for_zoom(z, first, step) for z in branch_zooms) if use_atlas else ()
        trees = None
        if branches is not None:
            trees = DepthLineage(config, branches, lambda z: layer_for_zoom(z, first, step),
                                 _stack_identity, start=0, normalize=normalize, birth_zoom=layer_zoom)
        branch_stack = stack if trees is None else trees.key(last)
        # Cadence does not prebuild a list: the modern layout is only used by
        # coverage or by the new authored geometry mode.
        layout = main_footprints(births, tuple(.5+a for a in anchor), targets) if planned_geometry else ()
        window = config.get("lod_pan_window")
        pan_plan, offset = None, (0.,0.)
        if window is not None:
            bounds = window["bounds"]
            overlap = window.get("overlap", .25)
            pan_plan = plan_pan(layout, bounds, overlap, max_tiles=window.get("max_tiles"))
            offset = tuple(a*target_zoom for a in camera.get("field_camera_pan", (0,0)))
            if any(offset) and not isclose(zoom, target_zoom, rel_tol=1e-12):
                raise ValueError("RasterMoves camera may pan only at lod_target_zoom")
            if not (bounds[0]-1e-10 <= offset[0] <= bounds[2]+1e-10
                    and bounds[1]-1e-10 <= offset[1] <= bounds[3]+1e-10):
                raise ValueError("RasterMoves camera pan exceeds lod_pan_window")
        branch_slots = (sum(len(p)-1 for p in pan_plan.paths) if pan_plan else 0)
        cache_limit = max(last + 1 + branch_slots, config.get("cache_tiles", 128))

        def sample(image, output_size, ratio):
            return crop_view(image, output_size, (image.width/ratio, image.height/ratio), anchor)

        def registered_crop(image, image_size, child, parent, *, resample=Image.Resampling.BICUBIC):
            a, b, c, d = crop_box(child, parent)
            w, h = image.size
            return image.transform(image_size, Image.Transform.AFFINE,
                                   ((c-a)*w/image_size[0], 0, a*w, 0, (d-b)*h/image_size[1], b*h), resample)

        def generate(parent, i, rect=None, *, cfg=config, version=None):
            def source_mask(output_size, mask):
                if mask.size != (source.width, source.height):
                    raise ValueError("RasterMoves protection mask must match the original source dimensions")
                if rect is not None:
                    return registered_crop(mask, output_size, rect, Footprint(0.,0.,1.))
                return sample(mask, output_size, layer_zoom(i))

            settings = trees.settings(i, version) if trees is not None else depth_settings(cfg, i)
            seed = None
            if cfg.get("seed_scope", "shared") == "spatial" and "seed" not in settings:
                if rect is None or rect == layout[i]:
                    seed = i, 0, 0
                else:
                    seed = (i, round((rect.x-layout[i].x)/rect.side * 65536),
                            round((rect.y-layout[i].y)/rect.side * 65536))
            image = make_zoom_depth(self.engine, parent, cfg, settings, source_mask, seed, gain=gain)
            if cfg.get("refinement") and (settings["structure_strength"] or settings["detail_strength"]):
                self.refined_by_depth[i] += 1
            return image

        def insert(key, image, i, expected):
            if image.size != expected:
                raise ValueError("RasterMoves exact depth raster has an unexpected size")
            new[i] += 1
            self.cache[key] = image.convert("RGBA")
            while len(self.cache) > cache_limit:
                self.cache.popitem(last=False)
            return self.cache[key]

        def make_layer(i, version=None):
            nonlocal hits
            if i < 0:
                return get_source()
            lineage = layout[:i+1] if targets else ()
            version_key = stack if trees is None else trees.key(i, version)
            key = (("exact-full", source_key, unprompted if trees is None else version_key)
                   if i == 0 and not modern else
                   ("exact-depth", source_key, version_key, tuple(size), anchor, first, gain,
                    generation_key, i, lineage))
            cfg = config if trees is None else trees.config(i, version)
            if key in self.cache:
                hits += 1
                self.cache.move_to_end(key)
                return self.cache[key]
            if modern:
                if i == 0:
                    parent = get_source().resize(working_size, Image.Resampling.LANCZOS)
                else:
                    previous = make_layer(i-1, version)
                    if targets:
                        parent = registered_crop(previous, working_size, layout[i], layout[i-1])
                    else:
                        ratio = layer_zoom(i)/layer_zoom(i-1)
                        w, h = previous.width/ratio, previous.height/ratio
                        x, y = (previous.width-w)*(.5+anchor[0]), (previous.height-h)*(.5+anchor[1])
                        parent = previous.transform(
                            working_size, Image.Transform.AFFINE, (w/working_size[0], 0, x, 0, h/working_size[1], y),
                            Image.Resampling.BICUBIC,
                        )
                if trees is not None:
                    self.engine.configure(cfg)
                image = generate(parent, i, layout[i] if targets else None, cfg=cfg, version=version)
            elif i == 0:
                if trees is not None:
                    self.engine.configure(cfg)
                image = self.engine.tile(get_source(), refine=False, full_frame=True)
            else:
                prior = make_layer(i-1, version)
                if trees is not None:
                    self.engine.configure(cfg)
                birth = layer_zoom(i)
                parent = sample(prior, size, birth/layer_zoom(i-1))

                def source_mask(output_size, mask):
                    if mask.size != (source.width, source.height):
                        raise ValueError("RasterMoves protection mask must match the original source dimensions")
                    return sample(mask, output_size, birth)

                seed = (i, 0, 0) if cfg.get("seed_scope", "shared") == "spatial" else None
                image = self.engine.tile(parent, source_mask, coordinates=seed, exact_gain=gain)
                if (self.engine.last_report.get("refinement") or {}).get("generative"):
                    self.refined_by_depth[i] += 1
            expected = configured_size if modern else ((source.width*step, source.height*step) if i == 0 else
                                                       (size[0]*step, size[1]*step))
            return insert(key, image, i, expected)

        def display_layer(i):
            if trees is None:
                return make_layer(i)
            # Always prepare the active branch. Blend for display only; no
            # partially-visible or mixed layer becomes a parent crop.
            active = make_layer(i)
            weights = trees.visible(i)
            if all(trees.key(i, version) == trees.key(i) for version, _ in weights):
                return active
            version, total = weights[0]
            image = make_layer(i, version)
            if len(weights) == 1:
                return image
            blended = image.convert("RGBa")
            for version, weight in weights[1:]:
                total += weight
                pixels = make_layer(i, version).convert("RGBa")
                blended = Image.blend(blended, pixels, weight / total)
            return blended.convert("RGBA")

        atlas = fallback = None
        if coverage:
            layers = [display_layer(i) for i in range(last+1)]
            texture_key = (source_key, branch_stack, generation_key, tuple(size), anchor,
                           first, gain, last, use_atlas, branch_depths, layout)
            if trees is not None:
                texture_key += (tuple(tuple(trees.visible(i)) for i in range(last+1)),)
            canvas = None
            if pan_plan and pan_plan.paths:
                pan_key = texture_key, pan_plan, overlap
                if self._pan_cache is None or self._pan_cache[0] != pan_key:
                    neighbours = []
                    branch_prefix = texture_key[:-1] + (layout[:pan_plan.ancestor+1],)
                    for path in pan_plan.paths:
                        parent = layers[pan_plan.ancestor]
                        for j, child in enumerate(path[1:], 1):
                            i = pan_plan.ancestor+j
                            key = "pan-depth", branch_prefix, path[:j+1]
                            if path[:j+1] == layout[pan_plan.ancestor:i+1]:
                                parent = layers[i]
                            elif key in self.cache:
                                hits += 1
                                self.cache.move_to_end(key)
                                parent = self.cache[key]
                            else:
                                crop = registered_crop(parent, working_size, child, path[j-1])
                                parent = insert(key, generate(crop, i, child), i, configured_size)
                        neighbours.append(parent)
                    canvas = PanCanvas([layers[-1], *neighbours], pan_plan.offsets, overlap)
                    center = canvas.render(configured_size, (0.,0.))
                    self._pan_cache = pan_key, canvas, center
                else:
                    _, canvas, center = self._pan_cache
                layers[-1] = center
                texture_key = pan_key
            if texture_key != self._coverage_key:
                self._coverage_key = texture_key
                self._coverage_textures.clear()
                self._integrated_atlas = None
            point = tuple(.5+a for a in anchor)
            if use_atlas:
                from .raster_integrated_zoom import draw_locked, locked_atlas
                if self._integrated_atlas is None:
                    self._integrated_atlas = locked_atlas(layers, point, branch_depths)
                atlas, fallback = self._integrated_atlas
                if fallback and reveal == "integrated":
                    raise ValueError(f"RasterMoves integrated reveal unavailable ({fallback})")
            if atlas is not None:
                top, strengths = draw_locked(atlas, point, zoom, size)
            elif canvas is not None and isclose(zoom, target_zoom, rel_tol=1e-12):
                top = canvas.render(size, offset)
                strengths = {i:1. for i in range(last+1)}
            else:
                projector = RasterCoverage(layers, births, size, point,
                                           texture_cache=self._coverage_textures)
                geom = {}
                if layout:
                    origin = view_origin(births, layout, zoom) if targets else tuple((.5+a)*(1-1/zoom) for a in anchor)
                    geom.update(footprints=layout, origin=origin)
                top, strengths = projector.render(zoom, **geom)
            level, interval = min(last, level), None
        else:
            if schedule is not None:
                scheduled, opacity, interval = schedule(first, step, zoom)
                if scheduled != level:
                    raise ValueError("RasterMoves exact fade clock disagrees with the current zoom")
            else:
                opacity, interval = distance_fallback(zoom, first, step, level), None
            top = sample(display_layer(level), size, zoom/layer_zoom(level))
            if opacity < 1:
                lower = (original_render() if level == 0 else
                         sample(display_layer(level-1), size, zoom/layer_zoom(level-1)))
                top = (lower if opacity == 0 else
                       Image.blend(lower.convert("RGBa"), top.convert("RGBa"), opacity).convert("RGBA"))
            strengths = {level: opacity}
        if self.engine.generated_tiles != before:
            self.stack_reports[branch_stack] = deepcopy(self.engine.last_report)
            self.stack_reports.move_to_end(branch_stack)
        while len(self.stack_reports) > config.get("cache_tiles", 128):
            self.stack_reports.popitem(last=False)
        self.sample = dict(strategy="exact", stack_sha256=branch_stack, depth_step=step,
                           lod_feedback_mode="full", lod_composite="replace", lod_first_zoom=first,
                           lod_blend_frames=interval, visible_depth_opacity=strengths,
                           lod_reveal="integrated" if atlas is not None else ("coverage" if coverage else "cadence"),
                           parent_recovery="structure and fine detail" if modern and config.get("refinement")
                           else "exact area", visible_depth=level,
                           whole_frame_size=list(configured_size) if modern else [source.width*step, source.height*step],
                           generated_depth_size=list(configured_size),
                           model_calls=self.engine.generated_tiles-before, new_tiles=sum(new.values()),
                           new_tiles_by_depth=dict(new), reused_tiles=hits)
        if fallback:
            self.sample["lod_reveal_fallback"] = fallback
        if trees is not None:
            self.sample["depth_tree"] = trees.report()
        if layout:
            self.sample["depth_footprints"] = [[r.x,r.y,r.side] for r in layout]
        if pan_plan is not None:
            self.sample.update(pan_target_zoom=target_zoom, pan_offset=list(offset),
                               pan_ancestor_zoom=births[pan_plan.ancestor],
                               pan_target_tiles=[list(p) for p in pan_plan.offsets])
        return top

    def native_sample(self):
        self.sample = {"native": True, "new_tiles": 0, "model_calls": 0, "reused_tiles": 0}

    def report(self):
        stack = self.sample.get("stack_sha256")
        return {
            "generated_tiles": self.engine.generated_tiles,
            "cached_tiles": len(self.cache),
            "total_refined_tiles_by_depth": dict(sorted(self.refined_by_depth.items())),
            **deepcopy(self.stack_reports.get(stack, {})),
            **self.sample,
        }

    def close(self):
        self.cache.clear()
        self.stack_reports.clear()
        self.refined_by_depth.clear()
        self._coverage_textures.clear()
        self._integrated_atlas = None
        self._pan_cache = None
        self._timeline_plan = None
        self._timeline_prebuilt = None
        self.engine.close()
