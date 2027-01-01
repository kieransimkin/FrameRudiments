"""Installed Timeline components with explicit native controls, never vendor shader parity."""
from hashlib import sha256
from pathlib import Path

from ..effect_graph import EffectGraph
from ..effect_graph_blend import COMPOSITE_MODES
from ..io import number, parse_json
from .filmora_catalog_assets import MAX_DESCRIPTOR, _relative_file, _within

COMPONENTS = {
    "Auto Enhance": ("AutoEnhance/AutoEnhance.conf", "45D9AD95-4F03-4B2F-A8C7-8F7817B73FA4", {"amount"}),
    "Auto Enhance V2": ("AutoEnhanceV2/Data/AutoEnhance.conf", "551BAB1F-7B82-47A3-A7F7-FE508CF879D3", {"amount"}),
    "Blend": ("Blend/blend.conf", "EA10AB6A-AF7D-4778-85E1-583E748D86F9", {"blend_mode"}),
    "Drop Shadow": ("DropShadow/PipShadow.conf", "F0EFD874-1D2A-4185-BE03-318446B1ABA7",
                    {"nDistance", "nBlur", "nAlpha", "dwValue", "uDirectAngle", "OutputFrameWidth",
                     "src_roi_x", "src_roi_y", "src_roi_width", "src_roi_height"}),
    "Inner Shadow": ("InnerShadow/Data/InnerShadow.conf", "6648755B-A946-4913-80EA-D3A46F1D43CB",
                     {"distance", "blur", "opacity", "direction", "color"}),
    "Inner Shadow Blend": ("InnerShadow_Blend/InnerShadow_blend.conf", "FE2558CA-B01A-4061-A411-223FE50972C2",
                           {"color", "opacity"}),
    "Inner Shadow Horizontal Blur": ("InnerShadow_Blur_horizontal/InnerShadow_Blur_horizontal.conf",
                                     "E1D26914-1E3C-41D4-BF6E-9C47DA2021B1", {"blur"}),
    "Inner Shadow Vertical Blur": ("InnerShadow_Blur_vertical/InnerShadow_Blur_vertical.conf",
                                   "8F43D1DD-BD60-4CB6-8E3C-CD03D5D982C3", {"blur"}),
    "Inner Shadow Mask": ("InnerShadow_Mask/InnerShadow_mask.conf", "77BCAC33-636F-4C39-ABF2-45FED712C033",
                          {"distance", "blur", "opacity", "direction", "color"}),
    "Lens Correction": ("LensCorrection/LensCorrection.conf", "97F7C94A-0B47-4178-8C30-2B9984754D60",
                        {"Profile", "Level"}),
    "Lens Correction V2": ("LensCorrectionV2/LensCorrectionV2.conf", "333E9DC6-8EC3-4DC5-8BAB-23B6707F87F5",
                           {"CorrectionMode", "DistortionK1", "DistortionK2", "Scale_Master", "Scale_X",
                            "Scale_Y", "Lens_Center_x", "Lens_Center_y", "Rotation", "Offset_X", "Offset_Y",
                            "Vertical_Perspective", "Horizontal_Perspective"}),
    "Swap RB": ("SwapRB/swaprb.conf", "DC6CB0E6-9EF4-4BBF-9216-F8C0935BD608", set()),
}
NATIVE = {"Auto Enhance", "Auto Enhance V2", "Blend", "Drop Shadow", "Inner Shadow", "Swap RB"}


def inspect_timeline(folder, name):
    try:
        rel, guid, expected = COMPONENTS[name]
        rel = Path(rel)
        path = _relative_file(_within(folder, rel.parent.as_posix()), rel.name, {".conf"})
        if not 0 < path.stat().st_size <= MAX_DESCRIPTOR:
            return None
        raw = path.read_bytes()
        doc = parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"] != guid:
            return None
        fields = {}
        for p in doc.get("PARAMS", []):
            k = p["NAME"]
            if k in fields:
                return None
            if k == "Profile" and p["TYPE"] == "string":
                fields[k] = {"type": "explicit-profile"}
            else:
                number(p["DEFAULT"], k, minimum=p["MIN"], maximum=p["MAX"])
                fields[k] = {"default": p["DEFAULT"], "min": p["MIN"], "max": p["MAX"]}
        if set(fields) != expected:
            return None
        return {"component": name, "guid": guid, "descriptor_sha256": sha256(raw).hexdigest(),
                "controls": fields, "reference_required": name not in NATIVE}
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return None


def component_rows(item, app_root):
    if item.name != "Timeline":
        return
    for name in COMPONENTS:
        rec = inspect_timeline(item, name)
        if rec:
            yield {"key": f"builtin:effect-plugin-component:Timeline:{name}",
                   "kind": "effect-plugin-component", "name": f"Timeline: {name}",
                   "availability": "installed-builtin", "location": item.relative_to(app_root).as_posix(),
                   "descriptors": [], "timeline_component_recipe": rec}


def timeline_graph(row, install_root, controls):
    rec = row["timeline_component_recipe"]
    name = rec["component"]
    if inspect_timeline(_within(install_root, row["location"]), name) != rec:
        raise ValueError("Installed Timeline descriptor changed")
    if rec["reference_required"]:
        raise ValueError("Opaque Timeline pass or lens calibration requires reference output")
    controls = {} if controls is None else controls
    if not isinstance(controls, dict):
        raise ValueError("Timeline comparison controls must be a mapping")
    nodes = [{"id": "a", "type": "source"}]
    fx = {"id": "effect", "inputs": ["a"]}
    if name.startswith("Auto Enhance"):
        if set(controls) - {"amount"}:
            raise ValueError("Unknown auto enhance control")
        bounds = rec["controls"]["amount"]
        amount = number(controls.get("amount", bounds["default"]), "amount",
                        minimum=bounds["min"], maximum=bounds["max"])
        fx.update(type="optical", optic="auto_levels", optic_amount=amount / 100)
    elif name == "Blend":
        if set(controls) != {"native_mode"} or controls["native_mode"] not in COMPOSITE_MODES:
            raise ValueError("Explicit native blend mode required; vendor blend_mode enum unverified")
        nodes.append({"id": "b", "type": "source"})
        fx.update(type="composite", inputs=["a", "b"], mode=controls["native_mode"])
    elif name in ("Drop Shadow", "Inner Shadow"):
        # Native pixel offsets, blur radius and CSS colour are explicit;
        # vendor ROI, packed colour, angle and pixel scaling are not inferred.
        if set(controls) != {"native_offset", "native_blur", "native_color", "native_strength"}:
            raise ValueError("Explicit native shadow offset, blur, colour and strength required")
        fx.update(type="layer_style", style_type="drop_shadow" if name == "Drop Shadow" else "inner_shadow",
                  style_offset=controls["native_offset"], style_blur=controls["native_blur"],
                  style_color=controls["native_color"], style_strength=controls["native_strength"])
    else:
        if controls:
            raise ValueError("Swap RB has no controls")
        fx.update(type="optical", optic="swap_rb", optic_amount=1)
    nodes.append(fx)
    graph = {"nodes": nodes, "output": "effect"}
    EffectGraph(graph)
    return graph
