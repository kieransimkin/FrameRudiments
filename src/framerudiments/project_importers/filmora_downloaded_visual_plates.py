"""Exact downloaded visual elements and backgrounds, using pinned image/video overlays."""
from fractions import Fraction

from ..effect_graph import EffectGraph
from ..pinned_overlay import select_single_frame, validate_overlay_node
from . import pin
from .filmora_catalog_assets import _relative_file, _within

PLATES = {
    (18, 1700386, "Pattern_Background_09"): ("Pattern_ Background_09.png", "rgba_image"),
    (7, 10351150, "Cool_Subscribe_And_Like_Element_08"): ("Cool Subscribe And Like Element 08.webm", "rgba_video_vp9"),
    (7, 15575982, "Thanks_For_Subscribing_Element_11"): ("Thanks For Subscribing Element 11.webm", "rgba_video_vp9"),
    (7, 15909546, "Party_Animals_Element_09"): ("Party Animals Element 09.webm", "rgba_video_vp9"),
}


def inspect_visual_plate(directory, identity):
    try:
        name, layout = PLATES[identity]
        f = _relative_file(directory, name, {".png", ".webm"})
        if not 0 < f.stat().st_size <= 128 * 1024 * 1024:
            return None
        # Inventory observes only expected local media presence and size.
        # Exact source pins and decoded dimensions/alpha are checked at render preflight.
        return {"filename": name, "layout": layout, "bytes": f.stat().st_size}
    except (KeyError, ValueError, OSError, TypeError):
        return None


def visual_plate_graph(row, profile_root, progress, controls):
    recipe = row["visual_plate_recipe"]
    identity = (row["resource_type"], row["resource_id"], row["slug"])
    folder = _within(_within(profile_root, row["local_package"]), recipe["data_directory"])
    if inspect_visual_plate(folder, identity) != {k: v for k, v in recipe.items() if k != "data_directory"}:
        raise ValueError("Installed visual plate changed")
    if not isinstance(controls, dict) or set(controls) != {"native_pose", "native_mix", "native_blend"}:
        raise ValueError("Explicit native visual plate pose, mix and blend required")
    path = _relative_file(folder, recipe["filename"], {".png", ".webm"})
    asset = pin(path)
    layout = recipe["layout"]
    ordinal = 0 if layout == "rgba_image" else select_single_frame(asset, layout, Fraction(str(progress)))
    node = validate_overlay_node({"id": "plate", "type": "pinned_overlay", "inputs": ["a"],
                                  "overlay_asset": asset, "overlay_layout": layout, "overlay_frame": ordinal,
                                  "overlay_pose": controls["native_pose"], "mix": controls["native_mix"], "overlay_composite": "over",
                                  "overlay_blend": controls["native_blend"]})
    graph = {"nodes": [{"id": "a", "type": "source"}, node], "output": "plate"}
    EffectGraph(graph)
    return graph
