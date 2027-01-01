"""Fingerprint the installed combined Aurora colour effect; compose native colour stages."""
from hashlib import sha256

from ..color_correction import validate_color_correction
from ..cube_lut import validate_lut_node
from ..effect_graph import EffectGraph
from ..io import number, parse_json
from .filmora_catalog_assets import MAX_DESCRIPTOR, _relative_file, _within

DIGEST = "9ac33defff8e2b3efedae14cfb69b548926a2c8e9760ab52cbe1392a21b0ad59"


def inspect_aurora(folder):
    try:
        f = _relative_file(folder, "description.json", {".json"})
        if not 0 < f.stat().st_size <= MAX_DESCRIPTOR:
            return None
        raw = f.read_bytes()
        digest = sha256(raw).hexdigest()
        if digest != DIGEST:
            return None
        doc = parse_json(raw.decode("utf-8-sig"))
        if (doc["type"], doc["display_name"], doc["unique_name"]) != ("video_effect", "Aurora", "video/effect/aurora"):
            return None
        # Preserve order and index: the descriptor has two distinct "amount" controls.
        params = []
        for i, p in enumerate(doc["params"]):
            params.append({"index": i, "name": p["name"], "type": p["type"]})
        if len(params) != 123 or sum(p["name"] == "amount" for p in params) != 2:
            return None
        return {"descriptor_sha256": digest, "unique_name": doc["unique_name"], "parameters": params}
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return None


def component_rows(item, app_root):
    if item.name != "Aurora":
        return
    rec = inspect_aurora(item)
    if rec:
        yield {"key": "builtin:effect-plugin-component:Aurora:combined-colour",
               "kind": "effect-plugin-component", "name": "Aurora: combined colour",
               "availability": "installed-builtin", "location": item.relative_to(app_root).as_posix(),
               "descriptors": [], "aurora_component_recipe": rec}


def aurora_graph(row, install_root, controls):
    if inspect_aurora(_within(install_root, row["location"])) != row["aurora_component_recipe"]:
        raise ValueError("Installed Aurora descriptor changed")
    if not isinstance(controls, dict) or set(controls) != {"native_stages"}:
        raise ValueError("Explicit ordered native Aurora stages required")
    stages = controls["native_stages"]
    if not isinstance(stages, list) or not 1 <= len(stages) <= 8:
        raise ValueError("Aurora requires 1..8 explicit native stages")
    nodes = [{"id": "a", "type": "source"}]
    prior = "a"
    seen = set()
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {"kind", "controls"} or not isinstance(stage["controls"], dict):
            raise ValueError("Invalid Aurora stage")
        kind, cfg = stage["kind"], stage["controls"]
        if not isinstance(kind, str) or kind in seen:
            raise ValueError("Aurora stages must be distinct")
        seen.add(kind)
        uid = f"stage-{len(nodes)}"
        node = {"id": uid, "inputs": [prior]}

        def require(keys):
            if set(cfg) != keys:
                raise ValueError("Invalid or unverified native Aurora control")

        def optic(mode, **values):
            node.update(type="optical", optic=mode, optic_amount=1, **{"optic_" + k: v for k, v in values.items()})

        if kind == "color_correction":
            optic(kind, **validate_color_correction(cfg))
        elif kind == "color_wheels":
            require({"wheels"})
            optic(kind, color_wheels=cfg["wheels"])
        elif kind == "tone_curves":
            require({"curves"})
            optic(kind, curves=cfg["curves"])
        elif kind == "sharpen":
            require({"sharpness"})
            optic(kind, sharpness=cfg["sharpness"])
        elif kind == "vignette":
            require({"amount", "size", "softness"})
            amount = number(cfg["amount"], "vignette amount", minimum=-1, maximum=1)
            optic("white_vignette" if amount > 0 else "vignette", size=cfg["size"], softness=cfg["softness"])
            node["optic_amount"] = abs(amount)
        elif kind == "auto_levels":
            require({"amount"})
            optic(kind)
            node["optic_amount"] = number(cfg["amount"], "auto levels amount", minimum=0, maximum=1)
        elif kind == "pinned_lut":
            require({"lut_asset", "lut_encoding", "mix"})
            node = validate_lut_node({**node, "type": kind, **cfg})
        else:
            raise ValueError("Unknown or opaque Aurora stage requires reference output")
        nodes.append(node)
        prior = uid
    graph = {"nodes": nodes, "output": prior}
    EffectGraph(graph)
    return graph
