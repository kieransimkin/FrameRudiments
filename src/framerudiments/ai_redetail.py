"""Whole-frame RasterMoves reconstruction with motion-compensated corrections."""

from copy import deepcopy

import numpy as np
from PIL import Image, ImageFilter

from . import ai_seeds
from .effect_graph_mattes import matte_coverage, validate_matte
from .effect_graph_transition_timing import transition_timing_progress, validate_transition_timing
from .io import fields, integer, number
from .keyframes import sample_envelope, validate_envelope
from .raster_depth_generation import depth_settings, make_zoom_depth
from .raster_detail import RasterMovesSession, validate_detail
from .raster_detail_controls import MAX_SEED

MAX_RASTER_SIDE = 16_384
MAX_RASTER_PIXELS = 33_177_600

DEFAULTS = dict(ai_mix=1., ai_structure=.85, ai_detail=1., ai_promote=.6, ai_stability=.82)
BOUNDS = {name: (0, 2 if name == "ai_detail" else 1) for name in DEFAULTS}
BOUNDS.update(dict.fromkeys(ai_seeds.CONTROLS, (0, MAX_SEED)))
BOUNDS["ai_prompt_mix"] = (0, 1)
FIELDS = frozenset(DEFAULTS) | ai_seeds.FIELDS | {
    "rastermoves", "ai_passes", "ai_reset_frames", "ai_ramps", "ai_mode", "ai_reference", "ai_prompt_mix", "ai_supersample",
}
MASK_FIELDS = frozenset({"matte_channel", "invert", "mask_combine", "expand", "feather", "mask_opacity"})
MODEL_FIELDS = {
    "session", "model_sha256", "upscale", "refinement", "mask_sha256", "residency",
    "depth_step", "lod_structure_strength", "lod_detail_strength", "lod_depth_settings",
    "lod_new_detail_gain",
}


def prompt_base(config):
    options = (config.get("rastermoves", {}).get("refinement") or {}).get("options", {})
    if not any(options.get(key) for key in ("prompt_to", "negative_prompt_to")):
        raise ValueError("ai_prompt_mix requires refinement.options.prompt_to or negative_prompt_to")
    if any(options.get(key) is not None for key in ("prompt_strength", "prompt_to_strength")):
        raise ValueError("Remove explicit prompt strengths before animating ai_prompt_mix")
    default = 1. if "ai_prompt_mix" in config.get("ai_ramps", {}) else options.get("prompt_mix", 0.)
    return number(config.get("ai_prompt_mix", default), "ai_prompt_mix", minimum=0, maximum=1)


def validate(config, count):
    if not count:
        raise ValueError("ai_redetail requires an image input")
    fields(config, FIELDS | MASK_FIELDS | {"id", "inputs", "type", "opacity"}, "ai_redetail")
    if count > 1:
        validate_matte(config, count)
    elif MASK_FIELDS.intersection(config):
        raise ValueError("ai_redetail mask settings require a mask input")
    ramps = config.get("ai_ramps", {})
    fields(ramps, set(DEFAULTS) | {"ai_prompt_mix"}, "ai_ramps")
    for envelope in ramps.values():
        if isinstance(envelope, dict) and set(envelope) == {"timing"}:
            validate_transition_timing(envelope["timing"])
        else:
            validate_envelope(envelope)
    for name, default in DEFAULTS.items():
        lo, hi = BOUNDS[name]
        number(config.get(name, default), name, minimum=lo, maximum=hi)
    if "ai_supersample" in config:
        integer(config["ai_supersample"], "ai_supersample", minimum=1, maximum=2)
    passes = integer(config.get("ai_passes", 2), "ai_passes", minimum=1, maximum=4)
    resets = config.get("ai_reset_frames", [])
    if not isinstance(resets, list):
        raise ValueError("ai_reset_frames must be a list of frame numbers")
    for frame in resets:
        integer(frame, "ai_reset_frames")
    model = config.get("rastermoves", {})
    fields(model, MODEL_FIELDS, "ai_redetail rastermoves")
    validate_detail(model)
    if config.get("ai_mode", "enhance") not in ("enhance", "reimagine"):
        raise ValueError("ai_mode must be enhance or reimagine")
    if config.get("ai_mode") == "reimagine" and not model.get("refinement"):
        raise ValueError("reimagine requires rastermoves.refinement")
    if config.get("ai_reference", "frame") not in ("frame", "plate"):
        raise ValueError("ai_reference must be frame or plate")
    step = integer(model.get("depth_step", 2), "depth_step", minimum=2, maximum=4)
    if step ** passes > 64:
        raise ValueError("ai_redetail reduction exceeds 64x")
    if model.get("upscale", {}).keys() & {"scale", "width", "height", "long_edge", "alpha"}:
        raise ValueError("ai_redetail owns output dimensions and alpha")
    if any(int(i) > passes for i in model.get("lod_depth_settings", {})):
        raise ValueError("ai_redetail depth setting exceeds ai_passes")
    ai_seeds.validate(config)
    if "ai_prompt_mix" in config or "ai_prompt_mix" in ramps:
        prompt_base(config)


def _reduced_size(size, factor):
    return tuple((n + factor - 1) // factor for n in size)


def _working_geometry(size, factor, supersample):
    """Bound the real padded generation raster, not just the final canvas."""
    if supersample == 2:
        working = tuple(n * 2 for n in size)
        reduced = _reduced_size(working, factor)
        w, h = (n * factor for n in reduced)
        if max(w, h) <= MAX_RASTER_SIDE and w * h <= MAX_RASTER_PIXELS:
            return working, reduced, 2
    return size, _reduced_size(size, factor), 1


def _align(previous, current, correction, fresh, stability, prior_mask=None):
    """Warp only added RGB. Reject cuts, disocclusions and unreliable flow."""
    try:
        import cv2
    except ImportError as exc:
        raise ValueError("ai_stability requires the motion_flow extra or set ai_stability to 0") from exc
    from .sonic_motion_flow import checked_flow

    h, w = current.shape[:2]
    ratio = min(1., 768 / max(w, h))
    size = max(1, round(w * ratio)), max(1, round(h * ratio))

    def proxy(pixels):
        return cv2.resize(pixels, size, interpolation=cv2.INTER_AREA) if ratio < 1 else pixels

    a, b = proxy(previous), proxy(current)
    # The proxy includes coverage. Hidden RGB must never drive either flow or a cut.
    def guide(pixels):
        grey = cv2.cvtColor(pixels, cv2.COLOR_RGBA2GRAY)
        return cv2.addWeighted(grey, .8, pixels[..., 3], .2, 0)

    flow, valid = checked_flow(cv2, guide(a), guide(b))
    y, x = np.indices(valid.shape, dtype=np.float32)
    aligned = cv2.remap(a, x + flow[..., 0], y + flow[..., 1], cv2.INTER_LINEAR)
    mismatch = cv2.absdiff(aligned, b).max(axis=2)
    visible = b[..., 3] > 0
    if np.count_nonzero(valid & visible & (mismatch < 32)) < .35 * max(1, np.count_nonzero(visible)):
        return fresh, "cut", 0.

    # Upscaling can draw an outline several pixels *outside* an occluder.
    # Fade history around clusters of rejected matches as well as on the
    # moving edge itself. Isolated bad matches need no such exclusion zone.
    rejected = ((mismatch >= 20) | ~valid).astype(np.float32)
    density = cv2.blur(rejected, (7, 7))
    nearby = cv2.dilate(density, np.ones((23, 23), np.uint8))
    support = np.clip((.60 - nearby) / .35, 0, 1)

    # Expand the low-cost motion grid, but test the correspondence again at
    # full resolution. A moving edge can be narrower than a single proxy pixel.
    if ratio < 1:
        flow *= (w / size[0], h / size[1])
        flow = cv2.resize(flow, (w, h), interpolation=cv2.INTER_LINEAR)
        valid = cv2.resize(valid.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
        support = cv2.resize(support, (w, h), interpolation=cv2.INTER_LINEAR)
    carried = 0.
    for start in range(0, h, 128):
        band = slice(start, min(start + 128, h))
        px = flow[band, :, 0] + np.arange(w, dtype=np.float32)
        py = flow[band, :, 1] + np.arange(start, band.stop, dtype=np.float32)[:, None]
        prior = cv2.remap(previous, px, py, cv2.INTER_LINEAR)
        error = cv2.absdiff(prior, current[band]).max(axis=2).astype(np.float32)
        confidence = np.maximum(0, 1 - (error / 32) ** 2) ** 2
        confidence *= valid[band] * ((px >= 0) & (px <= w-1) & (py >= 0) & (py <= h-1))
        confidence *= current[band, :, 3] / 255.
        weight = stability * support[band] * confidence
        if prior_mask is not None:
            # A newly exposed background must not inherit the protected subject.
            # Keep soft coverage out of the recurrence to avoid compounding fades.
            weight *= cv2.remap(prior_mask, px, py, cv2.INTER_NEAREST) > 0
        inherited = cv2.remap(correction, px, py, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        np.clip(inherited, -255, 255, out=inherited)
        fresh[band] += weight[..., None] * (inherited - fresh[band])
        carried += float(weight.sum())
    return fresh, "tracked", carried / (w*h)


def _compose(source, delta, reduced, controls, mask=None):
    """Keep output gains outside the history so a beat accent never trails."""
    rgb = np.asarray(source)[..., :3].astype(np.float32)
    structure, detail = controls["ai_structure"], controls["ai_detail"]
    changed = detail * delta
    if structure != detail:
        # Low-pass the signed difference before applying separate band gains.
        blur = ImageFilter.GaussianBlur(max(1., source.width / reduced.width * .5))
        # Separate lobes keep an exactly zero correction neutral.
        def smooth(values):
            channel = Image.fromarray(np.uint8(np.rint(np.maximum(values, 0))))
            return np.asarray(channel.filter(blur), dtype=np.float32)

        for c in range(3):
            low = smooth(delta[..., c]) - smooth(-delta[..., c])
            changed[..., c] += (structure - detail) * low
    if controls["ai_promote"] and detail:
        # Recover source features lost to the reduction. Use this frame's
        # texture, never the texture of a previous pose.
        coarse = reduced.resize(source.size, Image.Resampling.LANCZOS)
        changed += detail * controls["ai_promote"] * (rgb - np.asarray(coarse))
    alpha = np.asarray(source)[..., 3:4]
    coverage = alpha.astype(np.float32) / 255
    if mask is not None:
        coverage *= mask[..., None] / 255.
    rgb += controls["ai_mix"] * changed * coverage
    result = Image.fromarray(np.uint8(np.rint(np.clip(rgb, 0, 255))))
    result.putalpha(source.getchannel("A"))
    return result


def _plate_input(source, reduced, mask):
    """Remove the protected subject before drawing a fixed background.

    Reduce in premultiplied space to exclude even thin protected strands.
    Fill the holes only for model context. The live mask owns the final edge.
    """
    if mask is None or mask.min() == 255:
        return reduced
    try:
        import cv2
    except ImportError as exc:
        raise ValueError("a masked AI plate requires the motion_flow extra") from exc
    from PIL import ImageChops

    visible = source.copy()
    visible.putalpha(ImageChops.multiply(source.getchannel("A"), Image.fromarray(mask)))
    small = visible.resize(reduced.size, Image.Resampling.BOX)
    holes = np.uint8(np.asarray(small)[..., 3] == 0)
    if holes.all():
        return reduced
    return Image.fromarray(cv2.inpaint(np.asarray(small.convert("RGB")), holes, 3, cv2.INPAINT_TELEA))


class Redetail:
    """One reusable session and one causal history per graph node."""

    def __init__(self, config, base):
        self.model = deepcopy(config.get("rastermoves", {}))
        self.authored_model = deepcopy(self.model)
        self.model_dirty = False
        self.passes = config.get("ai_passes", 2)
        self.factor = self.model.get("depth_step", 2) ** self.passes
        self.mode = config.get("ai_mode", "enhance")
        self.supersample = config.get("ai_supersample", 2)
        self.reference = config.get("ai_reference", "frame")
        self.seed_target = config.get("ai_seed_target", "both")
        self.fade_frames = config.get("ai_seed_fade_frames", 0)
        self.last_seed = (None, None, None)
        self.last_prompt_mix = self.default_mix = (
            (self.model.get("refinement") or {}).get("options", {}).get("prompt_mix", 0.)
        )
        self.texture_cache = {}
        self.plate_input = self.fade = None
        self.plate = None
        self.resets = frozenset(config.get("ai_reset_frames", []))
        self.ramps = {k: validate_envelope(v) for k, v in config.get("ai_ramps", {}).items() if "keys" in v}
        self.beat_ramps = {k: deepcopy(v["timing"]) for k, v in config.get("ai_ramps", {}).items() if "timing" in v}
        self.engine = RasterMovesSession(self.model, base)
        self.previous = None
        self.sample = {}

    def _generate(self, reduced, size, *, seed=(None, None, None)):
        def mask_at(target, mask):
            if mask.size != size:
                raise ValueError("RasterMoves protection mask must match the input frame")
            return mask.resize(target, Image.Resampling.LANCZOS)

        image = self.texture_cache.get("parent", reduced)
        begin = self.passes - 1 if self.texture_cache else 0
        for index in range(begin, self.passes):
            if self.model.get("refinement"):
                settings = depth_settings(self.model, index)
                last = index == self.passes - 1
                if seed[0] is not None:
                    settings["structure_seed"] = seed[0]
                detail_seed = seed[2] if last else seed[1]
                if detail_seed is not None:
                    settings["detail_seed"] = detail_seed
                lock = last and self.reference == "plate" and seed[2] is not None
                image = make_zoom_depth(
                    self.engine, image, self.model, settings,
                    mask_at, None, gain=self.model.get("lod_new_detail_gain", 1.35),
                    reimagine=self.mode == "reimagine",
                    texture_cache=self.texture_cache if lock else None,
                )
            else:
                image = self.engine.tile(image, refine=False, full_frame=True)
        if image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        return image.convert("RGB")

    def _generate_output(self, reduced, output_size, working_size, seed):
        generated = self._generate(reduced, working_size, seed=seed)
        if generated.size != output_size:
            generated = generated.resize(output_size, Image.Resampling.LANCZOS)
        return generated

    def _clear_plate(self):
        self.plate = self.plate_input = self.fade = None
        self.texture_cache.clear()

    def _refresh_model(self, config, input_count):
        model = config.get("rastermoves", {})
        if model == self.authored_model:
            return False
        validate(config, input_count)
        factor = model.get("depth_step", 2) ** self.passes
        if factor != self.factor:
            self._clear_plate()
        else:
            # Regenerate from the same clean held input when only the model or
            # its guidance changes. A textured result is never a new guide.
            self.texture_cache.clear()
            self.fade = None
        self.factor = factor
        self.authored_model = deepcopy(model)
        self.model = deepcopy(model)
        self.default_mix = (model.get("refinement") or {}).get("options", {}).get("prompt_mix", 0.)
        self.last_prompt_mix = self.default_mix
        self.previous = None
        self.engine.configure(model)
        self.model_dirty = True
        return True

    def _plate_sample(self, source, reduced, working_size, mask, frame, seconds, seed,
                      prompt_changed, model_changed=False):
        if self.plate is None:
            self._clear_plate()
            self.plate_input = _plate_input(source, reduced, mask)
        mode = "plate"
        if self.plate is None or model_changed or prompt_changed or seed != self.last_seed:
            target = self._generate_output(self.plate_input, source.size, working_size, seed)
            mode = ("fresh" if self.plate is None else "reconfigured" if model_changed
                    else "reprompted" if prompt_changed else "reseeded")
            self.fade = ((frame, self.plate[-1], target)
                         if self.plate and not (prompt_changed or model_changed) and self.fade_frames > 1 else None)
            self.last_seed = seed
        else:
            target = self.plate[-1]
        progress = 1.
        if self.fade:
            start, original, target = self.fade
            progress = min(1., (frame - start + 1) / self.fade_frames)
            if progress == 1:
                self.fade = None
            else:
                # Blend from the last displayed plate. No repeated blending
                # of the current output on a duplicate frame evaluation.
                target = Image.blend(original, target, progress * progress * (3 - 2 * progress))
        if frame is not None:
            self.plate = (frame, seconds, target)
        else:
            self._clear_plate()
        return target, mode, progress

    def render(self, source, config, context, masks=()):
        model_changed = self._refresh_model(config, 1 + len(masks)) or self.model_dirty
        frame = getattr(context, "frame", None)
        seconds = getattr(context, "source_seconds", None)
        controls = {k: config.get(k, default) for k, default in DEFAULTS.items()}
        if "ai_prompt_mix" in config or "ai_prompt_mix" in config.get("ai_ramps", {}):
            controls["ai_prompt_mix"] = prompt_base(config)
        for name, keys in self.ramps.items():
            controls[name] *= sample_envelope(keys, getattr(context, "output_seconds", 0.))
        for name, timing in self.beat_ramps.items():
            controls[name] *= transition_timing_progress(
                timing, continuous_beat=getattr(context, "beat", None),
                source_beat=getattr(context, "source_beat", None),
            )
        if frame is not None:
            integer(frame, "ai_redetail frame")
        if max(source.size) > MAX_RASTER_SIDE or source.width * source.height > MAX_RASTER_PIXELS:
            raise ValueError("ai_redetail exceeds the 8K raster budget")
        if any(layer.size != source.size for layer in masks):
            raise ValueError("ai_redetail masks must match the image dimensions")
        mask = np.asarray(matte_coverage(masks, config)) if masks else None
        seed = ai_seeds.stages(config)
        working_size, small, scale = _working_geometry(source.size, self.factor, self.supersample)
        info = dict(ai_supersample=scale, ai_supersample_requested=self.supersample,
                    ai_supersample_limited=scale != self.supersample, working_size=list(working_size),
                    ai_seed=config.get("ai_seed"), ai_seed_target=self.seed_target,
                    ai_structure_seed=seed[0], ai_detail_seed=seed[2],
                    mask_inputs=len(masks), mask_coverage=float(mask.mean()) / 255 if masks else 1.,
                    ai_mode=self.mode, ai_reference=self.reference)
        if self.plate is not None:
            index, time, image = self.plate
            if (frame is None or frame not in (index, index + 1) or image.size != source.size
                    or frame != index and frame in self.resets
                    or seconds is not None and time is not None and seconds < time):
                self._clear_plate()
            else:
                # A zero-strength key or a closed matte should not change the
                # scenery on the next beat. Retain no moving-frame history.
                self.plate = (frame, seconds, image)
        if (not controls["ai_mix"] or not (controls["ai_structure"] or controls["ai_detail"])
                or not source.getbbox() or (mask is not None and not mask.any())):
            self.previous = None
            self.sample = dict(frame=frame, history="bypass", model_calls=0, **info, **controls)
            return source.copy()

        # Pillow resizes RGBA in premultiplied space. Never give hidden RGB
        # or model-generated alpha ownership of the input silhouette.
        reduced = source.resize(small, Image.Resampling.LANCZOS).convert("RGB")
        # Compositing and the authored structure/texture bands stay in final
        # canvas units. Only the generative reconstruction gets more samples.
        compose_reference = reduced if scale == 1 else source.resize(
            _reduced_size(source.size, self.factor), Image.Resampling.LANCZOS).convert("RGB")
        # Interpolate the model's text conditioning. Each changed sample starts
        # from the same clean plate input, never a blend of generated pixels.
        mix = controls.get("ai_prompt_mix", self.default_mix)
        prompt_changed = mix != self.last_prompt_mix
        if prompt_changed:
            self.model["refinement"]["options"]["prompt_mix"] = mix
            self.texture_cache.clear()
            self.previous = None
        if self.reference == "plate":
            before = self.engine.generated_tiles
            if seed[:2] != self.last_seed[:2]:
                self.texture_cache.clear()
            locked = bool(self.texture_cache)
            generated, mode, progress = self._plate_sample(
                source, reduced, working_size, mask, frame, seconds, seed, prompt_changed, model_changed)
            self.model_dirty = False
            self.last_prompt_mix = mix
            delta = np.asarray(generated, dtype=np.float32) - np.asarray(source)[..., :3]
            self.sample = dict(frame=frame, input_size=list(source.size), reduced_size=list(small),
                               passes=self.passes, history=mode, mean_history_weight=0.,
                               seed_fade_progress=progress, reused_structure=locked,
                               detail_refresh=locked and mode == "reseeded",
                               model_calls=self.engine.generated_tiles - before, **info, **controls)
            return _compose(source, delta, compose_reference, controls, mask)
        pixels = np.asarray(source.convert("RGBa"))
        prior = self.previous
        if prior is not None:
            index, time, previous, correction, last_stability, prior_mask = prior
            if (frame is None or frame not in (index, index + 1) or previous.shape != pixels.shape
                    or frame != index and frame in self.resets
                    or seconds is not None and time is not None and seconds < time):
                prior = None
        stability = controls["ai_stability"]
        before = self.engine.generated_tiles
        carried = 0.
        changed_seed = seed != self.last_seed
        if prior is not None and not changed_seed and stability == last_stability and np.array_equal(pixels, previous):
            delta, mode = correction, "held"
        else:
            generated = self._generate_output(reduced, source.size, working_size, seed)
            delta = np.asarray(generated, dtype=np.float32) - np.asarray(source)[..., :3]
            delta[pixels[..., 3] == 0] = 0
            mode = "fresh"
            if prior is not None and frame == index + 1 and stability and seed[:2] == self.last_seed[:2]:
                delta, mode, carried = _align(previous, pixels, correction, delta, stability, prior_mask)
        result = _compose(source, delta, compose_reference, controls, mask)
        self.model_dirty = False
        self.last_seed = seed
        self.last_prompt_mix = mix
        self.previous = (frame, seconds, pixels, delta, stability, mask) if frame is not None else None
        self.sample = dict(frame=frame, input_size=list(source.size), reduced_size=list(small),
                           passes=self.passes, history=mode, mean_history_weight=carried,
                           model_calls=self.engine.generated_tiles - before, **info, **controls)
        return result

    def report(self):
        return deepcopy(dict(self.sample, total_model_calls=self.engine.generated_tiles,
                             rastermoves=self.engine.last_report))

    def close(self):
        self.previous = None
        self._clear_plate()
        self.engine.close()
