"""Exact installed Psychedelic Glitch sequence and a native LUT comparison."""
from hashlib import sha256
from pathlib import Path
from PIL import Image

from . import pin
from .filmora_catalog_assets import _relative_file
from .filmora_effects import PSYCHEDELIC_GLITCH_ID
from ..clip_optics import validate_clip_optics

DESCRIPTOR_SHA="63cd40bd5d93c148ad79280f007072ac7e36eb4898544dd8525766bd5e8a7f3a"
TIMELINE_SHA="c9de66a6706c006edbe881e15b7dbaaed8184f3eec1329828322450907d068e8"
XML_SHA="70f5b229ef4952d071959d43240ee96b80f3f296c01e3913e328ab2214079220"
FRAME_CHAIN_SHA="fd77eb36ed1e6ae67596931079b933e6f360771cb3e7c68a12119c22ef227043"
LINE_SHA="5c18f465d8337b224510b77067bd60c6a5435459257d19ab7f286e48f92d1e6e"
PLACEHOLDER_SHA="247a3416831a73acdfd8e3a7b65f87765450813d549b8fb249eb9d3ba4abb3e0"


def glitch_sequence_candidate(assets,canvas):
    key=f"effect-graph:{PSYCHEDELIC_GLITCH_ID}"
    if not isinstance(assets,dict) or key not in assets:
        raise ValueError("Psychedelic Glitch requires exact local installed sequence descriptor")
    descriptor=pin(assets[key])
    if descriptor["sha256"]!=DESCRIPTOR_SHA:
        raise ValueError("Unknown Psychedelic Glitch descriptor version")
    directory=Path(descriptor["path"]).parent
    # Pin the actual declarative clock and the static texture inputs before
    # using a single image. No encrypted shader is executed or reconstructed.
    for name,extension,expected in (("data.xml",".xml",TIMELINE_SHA),("filter.xml",".xml",XML_SHA),
                                     ("t.png",".png",PLACEHOLDER_SHA)):
        if pin(_relative_file(directory,name,{extension}))["sha256"]!=expected:
            raise ValueError("Installed Glitch clock or texture identity changed")
    frames=[]
    for i in range(43):
        path=_relative_file(directory,f"filter_{i:05d}.png",{".png"})
        ref=pin(path)
        with Image.open(path) as im:
            if im.mode not in ("RGB","RGBA"):
                raise ValueError("Unexpected Glitch sequence color mode")
            encoding="tiled-64-row-major-rgb" if im.mode=="RGB" else "tiled-64-row-major-rgba-opaque"
        frames.append({"asset":ref,"encoding":encoding})
    if sha256("".join(row["asset"]["sha256"] for row in frames).encode()).hexdigest()!=FRAME_CHAIN_SHA:
        raise ValueError("Installed Glitch frame sequence fingerprint changed")
    line=pin(_relative_file(directory,"line.png",{".png"}))
    if line["sha256"]!=LINE_SHA:
        raise ValueError("Installed Glitch line plate fingerprint changed")
    # Installed timeline declares 25 fps. The 43 texture PNGs have bounded
    # 512x512 color-table geometry and mixed RGB/opaque RGBA encodings.
    # Interpret them as tiled color tables in a looping native comparison,
    # with the original RGBA line plate. Vendor shader and speed units remain
    # unverified; this does not claim exact original output.
    native={"optic":"sequence","stages":[
        {"optic":"pinned_lut_sequence","frames":frames,"rate":"25","clock":"clip_loop","optic_mix":1},
        {"optic":"pinned_image_overlay","asset":line,"optic_mix":1,"blend":"screen"}]}
    validate_clip_optics([native],canvas)
    return {"native":native,"source_graph_sha256":DESCRIPTOR_SHA,"sequence_sha256":FRAME_CHAIN_SHA,
            "comparison_defaults":{"Color":0,"Strength":100,"Speed":30},
            "comparison":"native-looping-color-table-interpretation-and-line-plate-not-vendor-shader"}
