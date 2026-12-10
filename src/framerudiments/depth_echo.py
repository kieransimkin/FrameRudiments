"""Camera-Z masks for observed-frame temporal compositing."""

from .io import fields, number


def depth_band(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("Depth Echo region needs a [near, far] camera-depth band")
    lo, hi = (number(v, "Depth Echo camera distance", minimum=0) for v in value)
    if hi <= lo:
        raise ValueError("Depth Echo region needs an increasing camera-depth band")
    return lo, hi


def depth_config(value):
    fields(value, {"layer"}, "Depth Echo depth source")
    name = value.get("layer")
    if not isinstance(name, str) or not name or name.strip() != name:
        raise ValueError("Depth Echo depth source needs a layer id")
    return {"layer": name}


def validate_depth_source(project, name):
    layers = [layer for layer in project.data.get("layers", []) if layer.get("id") == name]
    if (len(layers) != 1 or layers[0].get("type") != "sonic-visualiser"
            or layers[0].get("mode") != "relight-the-set"
            or tuple(layers[0].get("bounds", [])) != (0, 0, project.width, project.height)):
        raise ValueError("Depth Echo requires a full-frame relight-the-set layer for camera depth")


def depth_mask(current, history, region):
    """Keep only pixels in this camera band now and in every contributing tap."""
    from PIL import Image

    def belongs(z):
        if "background" in region:
            return z == 0
        lo, hi = region["depth"]
        return (z > 0) & (z >= lo) & (z < hi)

    selected = belongs(current)
    for earlier in history:
        selected &= belongs(earlier)
    if not selected.any():
        return None
    return Image.fromarray(selected.astype("uint8") * round(255 * region["opacity"]))
