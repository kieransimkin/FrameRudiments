"""Read exact title slots and clocks; reuse native timed-subtitle layers."""
from copy import deepcopy
from hashlib import sha256
import xml.etree.ElementTree as ET

from ..io import file_ref
from .filmora_catalog_assets import MAX_DESCRIPTOR, _descriptor, _relative_file, _within

TITLES = {
    (1, 203568, "Basic_1"): ("810f268a6b3a0f98e8e5fc8603cc6cc90d4d28760fc7ee3c75e39bb4c01db58e", 1),
    (1, 38808, "Subtitle_3"): ("7ccd1983358f5b0dde9724189ecedcf4dc51d21bdacf2e8ab967183f3e6278c2", 2),
}
BOUNDARIES = {
    (16, 464507, "DJ"): ("filter.xml", "2cc690de17825ec60178fbec4d3b4183e2c2318433ae1c1a61bd931cf8ab7bb7", "vendor-face-tracked-sticker"),
    (58, 1646402, "Explosive_template"): ("timeline.wesproj", "729ef4245f14c2a00c80d30a6681db4a38378b05c87420f00113e7ff8b1824c8", "vendor-thumbnail-project"),
}
IDENTITIES = set(TITLES) | set(BOUNDARIES)


def inspect_title(directory, identity):
    try:
        if identity in BOUNDARIES:
            filename, digest, kind = BOUNDARIES[identity]
            f = _relative_file(directory, filename, {".xml", ".wesproj"})
            if not 0 < f.stat().st_size <= MAX_DESCRIPTOR or sha256(f.read_bytes()).hexdigest() != digest:
                return None
            return {"kind": kind, "descriptor_sha256": digest, "reference_required": True}
        digest, count = TITLES[identity]
        xml, actual = _descriptor(_relative_file(directory, "data.xml", {".xml"}))
        if actual != digest or xml.tag != "TimeLine":
            return None
        slots = []
        for timeline in xml.iter("TimeLine"):
            props = {}
            for p in timeline.findall("Properties/Property"):
                name = p.attrib["key"]
                if name in props:
                    return None
                props[name] = p.attrib["value"]
            if "Text.Section.CaptionData" not in props:
                continue
            if props.get("Render.Framerate") != "[25, 1]: 25.0000000 " or props.get("Render.RangeFrameNumber") != "Start:0, End:124":
                return None
            raw = props["Text.Section.CaptionData"]
            if "<!DOCTYPE" in raw.upper() or "<!ENTITY" in raw.upper():
                return None
            array = ET.fromstring(raw)
            if array.tag != "NLETitleArray" or len(array.findall("NLETitleItem")) != 1:
                return None
            slots.append({"index": len(slots), "caption_sha256": sha256(raw.encode("utf-8")).hexdigest(),
                          "source_frames": [0, 125], "center": props["Transform.CenterPoint"],
                          "scale": props["Transform.ResizeScale"]})
        if len(slots) != count:
            return None
        return {"kind": "native-title-slots", "descriptor_sha256": digest,
                "ticks_per_second": 25, "source_frames": [0, 125], "slots": slots, "reference_required": False}
    except (KeyError, ValueError, OSError, TypeError, AttributeError, ET.ParseError):
        return None


def title_layer(row, profile_root, controls):
    recipe = row["title_recipe"]
    identity = (row["resource_type"], row["resource_id"], row["slug"])
    folder = _within(_within(profile_root, row["local_package"]), recipe["data_directory"])
    if inspect_title(folder, identity) != {k: v for k, v in recipe.items() if k != "data_directory"}:
        raise ValueError("Installed title template changed")
    if recipe["reference_required"]:
        raise ValueError("Opaque vendor template requires reference output")
    if not isinstance(controls, dict) or set(controls) != {"native_slots"} or not isinstance(controls["native_slots"], list) or len(controls["native_slots"]) != len(recipe["slots"]):
        raise ValueError("Explicit native text and pinned style required for every title slot")
    styles, cues = {}, []
    for i, slot in enumerate(controls["native_slots"]):
        if (not isinstance(slot, dict) or set(slot) != {"text", "style"} or not isinstance(slot["text"], str)
                or not 1 <= len(slot["text"]) <= 16384 or "\0" in slot["text"]
                or not isinstance(slot["style"], dict) or "font" not in slot["style"]):
            raise ValueError("Explicit native title text and pinned font required")
        style = deepcopy(slot["style"])
        font = file_ref(style["font"], folder)
        style["font"] = {k: font[k] for k in ("path", "sha256")}
        key = f"slot-{i}"
        styles[key] = style
        cues.append({"start": 0, "end": 125, "layer": i, "style": key, "text": slot["text"]})
    layer = {"id": "filmora-title", "type": "timed-subtitles", "ticks_per_second": 25,
             "timeline_start": 0,"timeline_end": 125,"source_in": 0,"source_out": 125,
             "styles": styles,"cues": cues}
    return {"kind": "native-title-layer", "layer": layer, "output_parity": "unverified",
            "comparison_scope": "exact title slot count and source clock; explicit native styling"}
