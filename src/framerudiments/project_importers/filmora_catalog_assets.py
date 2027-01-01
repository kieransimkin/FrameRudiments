"""Read installed resource descriptors; bind through existing pinned graph nodes.

The catalogue reader never reads video streams, LUT tables, or GPU kernels.
A selected native preview validates and pins the original local visual assets.
"""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path, PureWindowsPath
import uuid
import xml.etree.ElementTree as ET

MAX_DESCRIPTOR=256*1024


def _relative_file(directory,name,extensions):
    # Descriptors use filenames, not nested or absolute paths. Do not follow
    # links outside the explicit user's installed package directory.
    if (not isinstance(name,str) or not name or Path(name).name!=name
            or PureWindowsPath(name).name!=name or any(c in name for c in (":","/","\\"))
            or Path(name).suffix.casefold() not in extensions):
        raise ValueError("Unsupported resource descriptor filename")
    children=[p for p in directory.iterdir() if p.name.casefold()==name.casefold()]
    if len(children)!=1 or not children[0].is_file() or children[0].is_symlink():
        raise ValueError("Missing or ambiguous local resource file")
    return children[0]


def _descriptor(path):
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=MAX_DESCRIPTOR:
        raise ValueError("Missing or oversized resource descriptor")
    raw=path.read_bytes()
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("External or custom XML entities are unsupported")
    return ET.fromstring(raw.decode("utf-8-sig").lstrip()),sha256(raw).hexdigest()


def inspect_asset_recipe(directory):
    """Identify only explicitly declared normal colour/alpha pairs and cube LUTs."""
    directory=Path(directory)
    if not directory.is_dir() or directory.is_symlink():
        return None
    try:
        xml=_relative_file(directory,"filter.xml",{".xml"})
        descriptor,digest=_descriptor(xml)
        if descriptor.tag!="Filter" or descriptor.findtext("Transition")!="0":
            return None
        guid=str(uuid.UUID(descriptor.findtext("GUID")))
        if descriptor.find("VideoOverlay") is not None:
            if len(descriptor)!=4 or {child.tag for child in descriptor}!={"GUID","Name","Transition","VideoOverlay"}:
                return None
            overlay=descriptor.find("VideoOverlay")
            if (len(overlay)!=3 or {child.tag for child in overlay}!={"VideoFile","BlendType","MultiLayer"}
                    or overlay.findtext("BlendType")!="0"):
                return None
            color=_relative_file(directory,overlay.findtext("VideoFile"),{".mp4",".mov",".mkv",".webm"})
            layers=_relative_file(directory,overlay.findtext("MultiLayer"),{".ml"})
            markup,layer_digest=_descriptor(layers)
            if markup.tag!="Layers" or len(markup)!=1:
                return None
            layer=markup[0]
            if layer.tag!="Layer" or set(layer.attrib)!={"File","AlphaLayer","BlendType"} or (
                    layer.attrib["AlphaLayer"],layer.attrib["BlendType"])!=("1","0"):
                return None
            matte=_relative_file(directory,layer.attrib["File"],{".mp4",".mov",".mkv",".webm"})
            if matte==color:
                return None
            return {"kind":"paired-overlay","guid":guid,"color":color.name,"alpha":matte.name,
                    "filter_sha256":digest,"layers_file":layers.name,"layers_sha256":layer_digest,
                    "blend":"normal"}
        lut=descriptor.find("LUT")
        if (lut is not None and len(lut)==1 and lut[0].tag=="LutFile" and len(descriptor)==4
                and {child.tag for child in descriptor}=={"GUID","Name","Transition","LUT"}):
            cube=_relative_file(directory,lut.findtext("LutFile"),{".cube"})
            return {"kind":"cube-lut","guid":guid,"cube":cube.name,"filter_sha256":digest,
                    "encoding":"cube-3d-red-fastest"}
    except (OSError,ValueError,TypeError,AttributeError,ET.ParseError):
        return None
    return None


def _within(base,relative):
    if base is None:
        raise ValueError("Original Filmora asset root is required for a pinned comparison")
    base=Path(base).resolve(strict=True)
    rel=Path(relative)
    if rel.is_absolute() or PureWindowsPath(relative).is_absolute() or ".." in rel.parts or "\\" in relative:
        raise ValueError("Invalid relative catalogue asset location")
    resolved=(base/rel).resolve(strict=True)
    if not resolved.is_relative_to(base):
        raise ValueError("Catalogue asset escapes the selected Filmora root")
    # The selected location is authoritative; symlinks at any child component
    # would make the locally pinned provenance ambiguous.
    cursor=base
    for part in rel.parts:
        cursor=cursor/part
        if cursor.is_symlink():
            raise ValueError("Catalogue asset location contains a symlink")
    return resolved


def native_asset_node(row,progress,*,profile_root=None,install_root=None):
    from . import pin
    recipe=row["asset_recipe"]
    if recipe["kind"]=="builtin-cube-lut":
        path=_within(install_root,row["location"])
        if path.suffix.casefold()!=".cube" or not path.is_file():
            raise ValueError("Installed LUT is not a local cube")
        from ..cube_lut import validate_lut_node
        return validate_lut_node({"id":"result","type":"pinned_lut","inputs":["a"],
                                  "lut_asset":pin(path),"lut_encoding":"cube-3d-red-fastest"})
    package=_within(profile_root,row["local_package"])
    directory=_within(package,recipe["data_directory"])
    recorded={k:v for k,v in recipe.items() if k!="data_directory"}
    if inspect_asset_recipe(directory)!=recorded:
        raise ValueError("Installed resource descriptor changed since catalogue audit")
    if recipe["kind"]=="cube-lut":
        from ..cube_lut import validate_lut_node
        asset=pin(_relative_file(directory,recipe["cube"],{".cube"}))
        return validate_lut_node({"id":"result","type":"pinned_lut","inputs":["a"],
                                  "lut_asset":asset,"lut_encoding":recipe["encoding"]})
    if recipe["kind"]=="paired-overlay":
        from ..pinned_overlay import validate_overlay_node,select_overlay_frame
        color=pin(_relative_file(directory,recipe["color"],{".mp4",".mov",".mkv",".webm"}))
        matte=pin(_relative_file(directory,recipe["alpha"],{".mp4",".mov",".mkv",".webm"}))
        # The native video index checks actual complete CFR PTS equality, not
        # only nominal ffprobe stream metadata. Hash pins remain in the graph.
        frame=select_overlay_frame(color,matte,Fraction(str(progress)))
        return validate_overlay_node({"id":"result","type":"pinned_overlay","inputs":["a"],
                                      "overlay_asset":color,"overlay_alpha_asset":matte,
                                      "overlay_frame":frame,"overlay_blend":recipe["blend"]})
    raise ValueError("Unsupported catalogue pinned asset recipe")
