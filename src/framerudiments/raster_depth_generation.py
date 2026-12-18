"""Stage-separated generation for nested RasterMoves depth stacks."""

from copy import deepcopy

import numpy as np
from PIL import Image

from .io import fields, integer, number
from .raster_parent_exact import exact_parent_detail

# Branch-local, starting at the first generation. Hold both final values.
STRUCTURE_RAMP = (.05, .15, .25, .375, .50, .625, .75)
DETAIL_RAMP = (.50, .55, .60, .65, .70, .75, .75)
PLATEAU_LEVELS = 4
STAGE_KEYS = {"structure_strength", "detail_strength", "structure_prompt", "detail_prompt", "seed"}


def plateau_profile(*, curved=False):
    """Return an independent, serializable rastermoves_zoom block for a new camera."""
    structure = STRUCTURE_RAMP
    name = "Deep Plateau 75"
    if curved:
        # Quadratic ease-out, rounded to tenths of a percentage point.
        intervals = len(STRUCTURE_RAMP) - 1
        structure = tuple(round(.75 - .70 * (1 - i / intervals) ** 2, 3) for i in range(intervals + 1))
        name += " Curved"
    rows = {str(i): dict(structure_strength=s, detail_strength=d)
            for i, (s, d) in enumerate(zip(structure, DETAIL_RAMP, strict=True), 1)}
    settings = dict(lod_structure_strength=structure[-1], lod_detail_strength=DETAIL_RAMP[-1],
                    lod_depth_settings=rows)
    return dict(depth_step=2, profile=name, profiles={name: settings})


def plateau_target(parent_zoom=None, *, extra_levels=PLATEAU_LEVELS):
    """Plan the last zoom, counting a generated 1x root or starting after a shared parent."""
    integer(extra_levels, "extra plateau levels", minimum=PLATEAU_LEVELS, maximum=64)
    first = 1 if parent_zoom is None else 2 * number(parent_zoom, "parent zoom", minimum=1)
    return first * 2 ** (len(STRUCTURE_RAMP) - 1 + extra_levels)


def validate_depth_settings(value, maximum_seed):
    if not isinstance(value, dict):
        raise ValueError("RasterMoves lod_depth_settings must map one-based depth strings to settings")
    for key, row in value.items():
        if (not isinstance(key, str) or not key.isascii() or not key.isdecimal()
                or key[0] == "0"):
            raise ValueError("RasterMoves depth settings keys must be positive depth strings")
        fields(row, STAGE_KEYS, "RasterMoves depth settings")
        for name, val in row.items():
            if name.endswith("_strength"):
                number(val, name, minimum=0, maximum=1)
            elif name == "seed":
                integer(val, "RasterMoves depth seed", maximum=maximum_seed)
            elif not isinstance(val, str):
                raise ValueError(f"RasterMoves {name} must be text")


def depth_settings(config, index, *, ramp_index=None):
    """Index strengths within a branch, keeping prompts and seeds at physical depth."""
    if ramp_index is None:
        ramp_index = index
    overrides = config.get("lod_depth_settings", {})
    options = (config.get("refinement") or {}).get("options", {})
    value = dict(
        structure_strength=config.get("lod_structure_strength", STRUCTURE_RAMP[min(ramp_index, len(STRUCTURE_RAMP)-1)]),
        detail_strength=config.get("lod_detail_strength", options.get("strength", DETAIL_RAMP[min(ramp_index, len(DETAIL_RAMP)-1)])),
        structure_prompt=options.get("prompt", ""),
        detail_prompt=options.get("prompt", ""),
    )
    if "seed" not in options and config.get("seed_scope", "shared") == "shared":
        value["seed"] = 2028+index
    for key, setting in overrides.get(str(index+1), {}).items():
        if not key.endswith("_strength"):
            value[key] = setting
    for key, setting in overrides.get(str(ramp_index+1), {}).items():
        if key.endswith("_strength"):
            value[key] = setting
    return value


def _rgba_with_source_alpha(image, source):
    result = image.convert("RGBA")
    result.putalpha(source.convert("RGBA").getchannel("A"))
    return result


def _preserve_structure_texture(base, shape):
    """Warp inherited fine detail into the model's changed large shapes."""
    if min(base.size) < 24:
        return _rgba_with_source_alpha(shape, base)
    from scipy.ndimage import gaussian_filter, map_coordinates, zoom
    from skimage.registration import optical_flow_tvl1

    s, t = (np.asarray(im.convert("RGB"), dtype=np.float32) for im in (base, shape))
    height, width = s.shape[:2]
    flow_size = max(6, min(384, round(width/4))), max(6, min(384, round(height/4)))
    luma = np.array([.2126, .7152, .0722], dtype=np.float32)

    def local(im):
        field = np.asarray(im.convert("RGB").resize(flow_size, Image.Resampling.BOX), dtype=np.float32) @ luma
        smooth = gaussian_filter(field, 1)
        d = smooth-gaussian_filter(smooth, 11)
        return np.clip(.5+d/(20+4*gaussian_filter(abs(d),7)),0,1).astype(np.float32)

    g1, g2 = local(base), local(shape)
    args = dict(attachment=14, tightness=.3, num_warp=6, num_iter=12, prefilter=True)
    v, u = optical_flow_tvl1(g2, g1, **args)
    iv, iu = optical_flow_tvl1(g1, g2, **args)
    gy, gx = np.mgrid[:v.shape[0], :v.shape[1]].astype(np.float32)
    iv = map_coordinates(iv, (gy+v, gx+u), order=1, mode="nearest")
    iu = map_coordinates(iu, (gy+v, gx+u), order=1, mode="nearest")
    factors = height/v.shape[0], width/v.shape[1]
    error = zoom(np.hypot(v+iv, u+iu), factors, order=1)
    fy, fx = np.mgrid[:height, :width].astype(np.float32)
    coords = (np.clip(fy+factors[0]*zoom(v,factors,order=1), 0, height-1),
              np.clip(fx+factors[1]*zoom(u,factors,order=1), 0, width-1))

    def warp(a):
        return np.stack([map_coordinates(a[..., c], coords, order=1, mode="nearest") for c in range(3)], axis=-1)

    inherited = warp(s-gaussian_filter(s,(10,10,0)))
    inherited -= gaussian_filter(inherited,(12,12,0))
    a, b = np.gradient(gaussian_filter(warp(s) @ luma, 7))
    c, d = np.gradient(gaussian_filter(t @ luma, 7))
    ea, eb = gaussian_filter(a*a+b*b,7), gaussian_filter(c*c+d*d,7)
    corr = (gaussian_filter(a*c+b*d,7)+.18)/(np.sqrt(ea*eb)+.18)
    gate = gaussian_filter(np.clip((corr+.15)/1.05,0,1)*np.exp(-(error/2)**2),3)
    detail = 1.05*gate[...,None]*inherited
    detail -= gaussian_filter(detail,(14,14,0))
    rgb = Image.fromarray(np.uint8(np.rint(np.clip(t+detail,0,255))))
    return _rgba_with_source_alpha(rgb, base)


def retain_sample_limit_detail(parent, base, refined, *, gain=1.35):
    """Admit only new motion-free texture above the parent Nyquist boundary."""
    a = np.asarray(base.convert("RGB"), dtype=np.float32)
    b = np.asarray(refined.convert("RGB"), dtype=np.float32)
    h, w = a.shape[:2]
    py, px = min(64,h-1), min(64,w-1)
    x = np.pad(b-a, ((py,py),(px,px),(0,0)), mode="reflect")
    cutoff_y, cutoff_x = parent.height/(2*h), parent.width/(2*w)
    ratio = np.maximum(np.abs(np.fft.fftfreq(x.shape[0]))[:,None]/cutoff_y,
                       np.fft.rfftfreq(x.shape[1])[None,:]/cutoff_x)

    def ramp(z):
        z = np.clip(z,0,1)
        return z*z*(3-2*z)

    band = ramp((ratio-1)/.1)*ramp((1.6-ratio)/.22)
    freq = np.fft.rfft2(x, axes=(0,1))*band[...,None]
    fine = np.fft.irfft2(freq, s=x.shape[:2], axes=(0,1))[py:py+h,px:px+w].astype(np.float32)
    out = np.uint8(np.rint(np.clip(a+gain*fine,0,255)))
    return _rgba_with_source_alpha(Image.fromarray(out),base)


def make_zoom_depth(engine, parent, config, settings, source_mask, coordinates, *, gain, reimagine=False,
                    texture_cache=None):
    """Run a real model pass for every layer and feed the unblended image forward."""
    def refine(image, label, strength):
        stage = deepcopy(config)
        opts = stage["refinement"].setdefault("options", {})
        opts.update(strength=strength, prompt=settings[f"{label}_prompt"])
        seed = settings.get(f"{label}_seed", settings.get("seed"))
        if seed is not None:
            opts["seed"] = seed
        engine.configure(stage)
        return engine.refine_stage(image, source_mask, coordinates=coordinates)

    def add_texture(shaped):
        detail = settings["detail_strength"]
        if detail:
            shaped = retain_sample_limit_detail(parent, shaped, refine(shaped, "detail", detail), gain=gain)
        return shaped.convert("RGBA")

    if texture_cache:
        # Only the final refinement seed changed. Keep the exact image that
        # was fed to that pass, never a previously textured output.
        return add_texture(texture_cache["shape"])
    engine.configure(config)
    base = engine.tile(parent, refine=False, full_frame=True, coordinates=coordinates)
    if not config.get("refinement"):
        return exact_parent_detail(parent, base, base, gain=gain)
    structure = settings["structure_strength"]
    if structure and reimagine:
        # AI detail can retain a complete new composition at the higher
        # resolution. A nested zoom still needs its parent to match.
        changed = refine(base, "structure", max(.20, structure))
        shaped = _rgba_with_source_alpha(changed, base)
        if structure < .20:
            shaped = Image.blend(base.convert("RGBA"), shaped, structure/.20)
    elif structure:
        shape_input = parent.copy()
        shape_input.thumbnail((512,512),Image.Resampling.LANCZOS)
        changed = refine(shape_input, "structure", max(.20,structure))
        changed = changed.resize(base.size,Image.Resampling.LANCZOS)
        shaped = _preserve_structure_texture(base, changed)
        if structure < .20:
            shaped = Image.blend(base.convert("RGBA"), shaped, structure/.20)
    else:
        shaped = base
    result = add_texture(shaped)
    if texture_cache is not None:
        texture_cache.update(parent=parent, shape=shaped)
    return result
