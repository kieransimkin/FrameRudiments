"""Conservative admission for resuming without painting an immutable prefix.

Weather reconstructs its fixed-rate simulation on source-time seek. Sequential
visualisers, custom drawing and unqualified native features still replay pixels.
"""

from copy import deepcopy
from pathlib import Path

from .io import sha256


def prefix_strategy(project, *, scene=None, renderers=None):
    data = project.data
    reason = None
    if scene is not None or renderers is not None:
        reason = "custom drawing has no seek contract"
    elif data.get("effects"):
        reason = "external visualisers require sequential replay"
    elif any(key in data for key in (
        "effect_graph", "vision_sources", "visualiser_routing", "word_indicator",
    )):
        reason = "configured feature has not qualified for prefix seeking"
    elif set(data.get("post_effects", {})) - {"elements"}:
        reason = "post effects require conservative replay"
    else:
        for layer in data.get("layers", []):
            if layer.get("type", "sprite") == "sprite":
                continue
            if layer.get("type") == "material" and layer.get("kind") in {"fog", "snow"}:
                continue
            reason = "layer requires conservative replay: " + str(layer.get("type"))
            break
    return {
        "schema": "framerudiments.prefix-resume.v1",
        "strategy": "replay" if reason else "seek",
        "reason": reason or "native sprites/text and source-seekable fog/snow",
        "state": "weather reconstructs the same seeded 60 Hz steps without prefix rasterisation",
    }


_RELOCATABLE = {"natural_materials.py", "weather_renderer.py", "weather_shaders.py", "weather_simulation.py"}


def equivalent_runtime_inputs(existing, candidate):
    """Admit only byte-identical relocation of the four pinned weather modules.

    No project, asset, source hash, input order, missing file, rendering option or
    changed implementation is accepted. Preserve the original plan on disk.
    """
    old, new = deepcopy(existing), deepcopy(candidate)
    old_inputs, new_inputs = old.get("inputs", []), new.get("inputs", [])
    if len(old_inputs) != len(new_inputs):
        return None
    relocations = []
    package = Path(__file__).resolve().parent
    for before, after in zip(old_inputs, new_inputs):
        if before == after:
            continue
        old_path, new_path = Path(before.get("path", "")), Path(after.get("path", ""))
        if (new_path.parent.resolve() != package or new_path.name not in _RELOCATABLE
                or old_path.name != new_path.name or old_path.parent.name != "framerudiments"):
            return None
        before_metadata, after_metadata = dict(before), dict(after)
        before_metadata.pop("path", None)
        after_metadata.pop("path", None)
        if before_metadata != after_metadata or not before_metadata.get("sha256"):
            return None
        digest = before_metadata["sha256"]
        if not old_path.is_file() or not new_path.is_file():
            return None
        if sha256(old_path) != digest or sha256(new_path) != digest:
            return None
        relocations.append({"from": str(old_path), "to": str(new_path), "sha256": digest})
        after["path"] = before["path"]
    return relocations if old == new else None
