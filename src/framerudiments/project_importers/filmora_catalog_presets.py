"""Fingerprint installed default transition and mask preset definitions.

These bindings use FrameRudiments' existing optical and matte graph operators;
the vendor renderer's exact scale and feather transfer functions are unverified.
"""
import math
from hashlib import sha256
from pathlib import Path

from ..io import parse_json
from .filmora_catalog_assets import _descriptor, _relative_file, _within, MAX_DESCRIPTOR

TRANSITIONS = {
    "1_Dissolve": ("2981D185-D52E-44f4-ABD5-3CE83890E32E", "Dissolve", "Dissolve.conf", "dissolve"),
    "trans_default": ("2981D185-D52E-44f4-ABD5-3CE83890E32E", "Dissolve", "Dissolve.conf", "dissolve"),
    "2_Fade": ("3B49DBEE-9A15-4844-B613-E2C2497EA236", "Fade_Black", "fade_black.conf", "dip_black"),
    "3_fade_white": ("BF94B014-EFD7-4303-8243-76C0A29B20E7", "Flash", "Flash.conf", "dip_white"),
}
MASKS = {
    "Circle": ("ellipse_mask_preset", "ellipse"),
    "Double Line": ("double_line_mask_preset", "band"),
    "Single Line": ("single_line_mask_preset", "wipe"),
    "Rectangle": ("round_rect_mask_preset", "rectangle"),
    "Love": ("heart_mask_preset", "heart"),
    "Star": ("five_start_mask_preset", "star"),
    "None": ("vbl_default_mask_preset", "none"),
    "Custom": ("custom_mask_preset", "external"),
    "Image": ("image_mask_preset", "external"),
    "AI Mask": ("ai_custom_mask_preset", "external"),
}
MODERN = {
    "60_mask_Circle": ("Circle", "Circle"),
    "60_mask_Parallel_Lines": ("Parallel Lines", "Double Line"),
    "60_mask_Linear": ("Linear", "Single Line"),
    "60_mask_Rectangle": ("Rectangle", "Rectangle"),
    "60_mask_Love": ("Love", "Love"),
    "60_mask_Star": ("Star", "Star"),
    "60_mask_None": ("None", "None"),
    "60_mask_Draw_Mask": ("Draw Mask", "Custom"),
    "60_mask_Import": ("Import", "Image"),
    "60_mask_AI_Mask": ("AI Mask", "AI Mask"),
}


def inspect_default_transition(folder, name):
    identity = TRANSITIONS.get(name)
    if identity is None:
        return None
    try:
        guid, title, conf, style = identity
        path = _relative_file(Path(folder), "filter.xml", {".xml"})
        doc, digest = _descriptor(path)
        if (doc.tag != "Filter" or doc.findtext("GUID") != guid or doc.findtext("Name") != title
                or doc.findtext("Transition") != "1" or doc.findtext("GPUFilter/ConfigFile") != conf):
            return None
        return {"kind": "default-transition", "guid": guid, "descriptor_sha256": digest, "style": style}
    except (OSError, ValueError, TypeError, AttributeError, SyntaxError):
        return None


def inspect_mask_preset(location, name):
    try:
        location = Path(location)
        if name in MODERN:
            filename, identity = MODERN[name]
            path = _relative_file(_within(location, "Data"), filename+".conf", {".conf"})
        elif name in MASKS:
            identity = name
            path = _relative_file(location.parent, name+".conf", {".conf"})
            if path.resolve() != location.resolve():
                return None
        else:
            return None
        if not 0 < path.stat().st_size <= MAX_DESCRIPTOR:
            return None
        raw = path.read_bytes()
        doc = parse_json(raw.decode("utf-8-sig"))
        expected, shape = MASKS[identity]
        if doc["paramValues"]["MaskPresetType"] != expected:
            return None
        values = {}
        if shape not in ("none", "external"):
            rows = parse_json(doc["Mask"])["paramList"]
            required = {"Position_x", "Position_y", "Rotation", "Feather", "InvMask"}
            if shape != "wipe":
                required |= {"Scale", "Horizontal"}
            if shape not in ("wipe", "band"):
                required.add("Vertical")
            if shape in ("rectangle", "star"):
                required.add("Radius")
            for item in rows:
                key, param = item["name"], item["fxParam"]
                val = param["unValue"]
                if (key not in required or key in values or not param["valid"]
                    or (key == "InvMask" and type(val) is not bool)
                    or (key != "InvMask" and (type(val) not in (int,float) or not math.isfinite(val)))):
                    return None
                values[key] = val
            if set(values) != required:
                return None
            # Inversion is not an observed default. Never silently discard it.
            if values["InvMask"]:
                return None
            if shape == "rectangle" and values["Radius"] != 0:
                shape = "rounded_box"
        elif shape == "none" and doc["Mask"] != "":
            return None
        return {"kind": "mask-preset", "preset_type": expected, "descriptor_sha256": sha256(raw).hexdigest(),
                "shape": shape, "observed_defaults": values}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def preset_graph(row, progress, *, install_root, source_matte):
    recipe = row["preset_recipe"]
    location = _within(install_root, row["location"])
    inspect = inspect_default_transition if recipe["kind"] == "default-transition" else inspect_mask_preset
    if inspect(location, row["name"]) != recipe:
        raise ValueError("Installed preset descriptor changed since catalogue audit")
    nodes = [{"id":"a","type":"source"}]
    if recipe["kind"] == "default-transition":
        nodes.extend([{"id":"b","type":"source"},
                      {"id":"result","type":"transition","inputs":["a","b"],
                       "transition_style":recipe["style"],"progress":progress}])
    elif recipe["shape"] == "none":
        return {"nodes":nodes,"output":"a"}
    elif recipe["shape"] == "external":
        if not source_matte:
            raise ValueError("Explicit source matte required for imported, drawn or AI mask")
        nodes.extend([{"id":"source-matte","type":"source"},
                      {"id":"result","type":"matte","inputs":["a","source-matte"],"matte_channel":"luminance"}])
    else:
        d = recipe["observed_defaults"]
        # Independent normalized shape comparison: not a claimed vendor transfer function.
        nodes.append({"id":"result","type":"optical","inputs":["a"],
                      "optic":"mask_"+recipe["shape"],"optic_amount":1,
                      "optic_x":d["Position_x"]-.5,"optic_y":d["Position_y"]-.5,
                      "optic_angle":d["Rotation"],"optic_softness":d["Feather"],
                      "optic_size":d.get("Scale",.5),
                      "optic_scale_x":d.get("Horizontal",1),"optic_scale_y":d.get("Vertical",1)})
    return {"nodes":nodes,"output":"result"}
