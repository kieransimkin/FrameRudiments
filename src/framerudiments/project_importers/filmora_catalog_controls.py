"""Installed built-in control metadata mapped to reusable native graph nodes."""
from hashlib import sha256
import math
from pathlib import Path

from ..io import parse_json
from .filmora_catalog_assets import _descriptor, _relative_file, _within, MAX_DESCRIPTOR

ROOT_CONFIGS = {
    "CursoSpotlight": ("CursoSpotlight.conf", "C31436A4-3107-4ABF-BEC7-6BE4BF0B581C"),
    "CursorMagnify": ("CursorMagnify.conf", "C9BF083D-7059-45A1-A119-E33FFF76ED20"),
    "Light": ("Light.conf", "67606815-24B7-4D04-9309-A0957DBF9FCA"),
    "Ratio Crop": ("Ratio Crop.conf", "111FEA4C-6FD3-46EB-880F-D445969D32D6"),
}
POINTER_CONTROLS = {"Radius", "ColorR", "ColorG", "ColorB", "Enable", "iMouseX", "iMouseY"}
EXPECTED = {
    "CursoSpotlight": POINTER_CONTROLS | {"Opacity"},
    "CursorMagnify": POINTER_CONTROLS | {"ZoomRate", "thickness"},
    "Light": {"exposure", "contrast", "highlight", "shadow", "whiteLevel", "blackLevel"},
    "Ratio Crop": {"cropType", "roi_x", "roi_y", "roi_width", "roi_height"},
}
MASK_IDS = {
    "ImageMask": "E9C6A2FD-10EE-474E-BD7A-2FB33AA8BD30",
    "ShapMask": "09913F15-9C83-438F-A226-0EB26E8B8F7A",
}


def inspect_control_recipe(folder, name):
    try:
        folder = Path(folder)
        if name in MASK_IDS:
            path = _relative_file(_within(folder, "Data"), "data.xml", {".xml"})
            doc, digest = _descriptor(path)
            ids = [p.get("value") for p in doc.findall("./Properties/Property")
                   if p.get("key") == "z.FilterID"]
            if ids != [MASK_IDS[name]]:
                return None
            return {"kind": "builtin-control-graph", "guid": MASK_IDS[name],
                    "descriptor_sha256": digest, "input_scope": "source-matte", "controls": {}}
        if name not in ROOT_CONFIGS:
            return None
        filename, guid = ROOT_CONFIGS[name]
        path = _relative_file(folder, filename, {".conf"})
        if not 0 < path.stat().st_size <= MAX_DESCRIPTOR:
            return None
        raw = path.read_bytes()
        doc = parse_json(raw.decode("utf-8-sig"))
        if doc.get("GUID", "").casefold() != guid.casefold():
            return None
        controls = {}
        for p in doc["PARAMS"]:
            key = p["NAME"]
            lo, default, hi = p["MIN"], p["DEFAULT"], p["MAX"]
            if (key in controls or p["TYPE"] not in ("int", "float")
                    or any(type(v) not in (float, int) or not math.isfinite(v) for v in (lo, default, hi))
                    or not lo <= default <= hi):
                return None
            controls[key] = {"type": p["TYPE"], "minimum": lo, "maximum": hi, "default": default}
        if set(controls) != EXPECTED[name]:
            return None
        return {"kind": "builtin-control-graph", "guid": guid, "descriptor_sha256": sha256(raw).hexdigest(),
                "input_scope": "explicit-pointer" if name.startswith("Curso") else "visual-source", "controls": controls}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, SyntaxError):
        return None


def control_graph(row, *, install_root, source_matte, canvas, controls=None):
    name = row["name"]
    recipe = row["control_recipe"]
    if inspect_control_recipe(_within(install_root, row["location"]), name) != recipe:
        raise ValueError("Installed control descriptor changed since catalogue audit")
    if (not isinstance(canvas, (tuple, list)) or len(canvas) != 2
            or any(type(v) is not int or not 16 <= v <= 7680 for v in canvas)):
        raise ValueError("Control comparison needs a bounded target canvas")
    controls = {} if controls is None else controls
    fields = recipe["controls"]
    if not isinstance(controls, dict) or set(controls) - set(fields):
        raise ValueError("Unknown installed visual control")
    values = {key: field["default"] for key, field in fields.items()}
    for key, value in controls.items():
        field = fields[key]
        if (type(value) not in (int, float) or not math.isfinite(value)
                or (field["type"] == "int" and type(value) is not int)
                or not field["minimum"] <= value <= field["maximum"]):
            raise ValueError(f"Invalid visual control: {key}")
        values[key] = value
    nodes = [{"id": "a", "type": "source"}]

    def add(kind, *inputs, **kw):
        node = f"effect-{len(nodes)}"
        nodes.append({"id": node, "type": kind, "inputs": list(inputs), **kw})
        return node

    def optic(source, mode, **kw):
        return add("optical", source, optic=mode, **{"optic_" + key: val for key, val in kw.items()})

    out = "a"
    if name in MASK_IDS:
        if not source_matte:
            raise ValueError("Explicit source matte required for image or shape mask")
        nodes.append({"id": "source-matte", "type": "source"})
        out = add("matte", out, "source-matte", matte_channel="luminance")
    elif name == "Light":
        names = {"exposure": "exposure", "contrast": "contrast", "highlight": "highlights",
                 "shadow": "shadows", "whiteLevel": "white_level", "blackLevel": "black_level"}
        out = optic(out, "color_correction", **{
            dest: values[src] / 100 * (3 if src == "exposure" else 1) for src, dest in names.items()
        })
    elif name == "Ratio Crop":
        if values["cropType"] != 0:
            raise ValueError("Only explicit normalized ROI crop is evidenced; other preset codes are unresolved")
        x, y, w, h = (values[k] for k in ("roi_x", "roi_y", "roi_width", "roi_height"))
        if x + w > 1 + 1e-9 or y + h > 1 + 1e-9:
            raise ValueError("ROI extends outside canvas")
        if w == 0 or h == 0:
            out = add("opacity", out, opacity=0)
        elif (x, y, w, h) != (0, 0, 1, 1):
            k = min(canvas)
            out = optic(out, "mask_rectangle", amount=1, size=1, softness=0,
                        x=x+w/2-.5, y=y+h/2-.5, scale_x=w*canvas[0]/(1.37*k),
                        scale_y=h*canvas[1]/(1.37*k))
    elif name.startswith("Curso"):
        if values["Enable"] == 0:
            return {"nodes": nodes, "output": out}
        if not {"iMouseX", "iMouseY"} <= set(controls):
            raise ValueError("Explicit pointer coordinates in canvas pixels are required")
        x, y = values["iMouseX"], values["iMouseY"]
        if not (0 <= x <= canvas[0] and 0 <= y <= canvas[1]):
            raise ValueError("Pointer outside canvas")
        x, y = x/canvas[0]-.5, y/canvas[1]-.5
        radius = values["Radius"]
        if radius == 0:
            return {"nodes": nodes, "output": out}
        colour = "#{:02x}{:02x}{:02x}".format(*(values["Color"+c] for c in "RGB"))
        if name == "CursorMagnify":
            out = optic(out, "magnify", size=max(0., radius-.04), x=x, y=y,
                        amount=values["ZoomRate"]*values["Enable"])
        lens = optic("a", "mask_ellipse", x=x, y=y, size=min(1., max(0., (radius-.005)/.68)),
                     softness=0, amount=1)
        if name == "CursoSpotlight":
            lens = add("layer_style", lens, style_type="color_overlay", style_output="effect",
                       style_color=colour, style_strength=values["Opacity"]*values["Enable"])
        else:
            lens = add("layer_style", lens, style_type="outline", style_output="effect",
                       style_color=colour, style_width=min(64, values["thickness"]*min(canvas)),
                       style_strength=values["Enable"], outline_position="center")
        out = add("composite", out, lens, mode="over")
    else:
        raise ValueError("Unknown installed control graph")
    return {"nodes": nodes, "output": out}
