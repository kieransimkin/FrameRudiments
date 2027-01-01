"""Pinned local installed filter curve/3D-LUT components, not vendor shaders."""
from hashlib import sha256
import json
from pathlib import Path
import uuid

from PIL import Image

from .filmora_catalog_assets import _relative_file,_within,_descriptor,MAX_DESCRIPTOR
import xml.etree.ElementTree as ET
from ..io import parse_json
from ..cube_lut import validate_lut_node

# Observed local curve file names. Multi-component filters expose their
# actual pinned colour component but remain explicitly partial comparisons
# when additional shader inputs have no verified native semantics.
CURVES={
    "1977":("1977map.png",),"70s":("70s_lut.png",),
    "Aegean":("TuneMap_BeachCurve.bmp",),"Amaro":("amaroMap.png",),
    "BlueSkies":("blueskies_lut.png",),"Brannan":("brannanProcess.png",),
    "Bright Lights":("TuneMap_Freshness.bmp","FuncMap_FreshExposure.bmp"),
    "Earlybird":("earlyBirdMap.png",),"Flushed":("TuneMap_HuTang.bmp",),
    "FourSeason":("cross_lut.png","pro_lut.png"),"FreshNew":("freshnew_lut.png",),
    "Hefe":("hefeMap.png",),"Holiday":("holiday_lut.png",),
    "Hudson":("hudsonMap.png",),"InkWell":("inkwellMap.png",),
    "Lomo":("lomoMap.png",),"LordKelvin":("kelvinMap.png",),
    "Metropolis":("TuneMap_DanGui.bmp",),"Nashville":("nashvilleMap.png",),
    "PurpleHaze":("purplehaze_lut.png",),"PurpleLomo":("purplelomo_lut.png",),
    "PurpleLove":("purplelove_lut.png",),"Retro":("retro_lut.png",),
    "Romantic":("romantic_lut.png",),"Sandra_Lomo":("sandralomo_lut.png",),
    "September":("TuneMap_HongTian.bmp",),"Sierra":("sierraMap.png",),
    "SunFlower":("sunflower_lut.png",),"Sunrise":("riseMap.png",),
    "SunSet":("TuneMap_HongTian.bmp",),"Sutro":("sutroCurves.png",),
    "Toaster":("toasterCurves.png",),"Valencia":("valenciaMap.png",),
    "Vintage":("TuneMap_GloamingCurve.bmp",),"Vivid":("TuneMap_CongDe.bmp",),
    "Walden":("waldenMap.png",),"XproII":("xproMap.png",),
}


def _encoding(path):
    # Read headers only during enumeration. Actual sample values are read by
    # the pinned native LUT loader only when a comparison is selected.
    with Image.open(path) as im:
        if im.size==(512,512) and im.format=="PNG":
            return {"RGB":"tiled-64-row-major-rgb","RGBA":"tiled-64-row-major-rgba-opaque"}.get(im.mode)
        if im.format in ("PNG","BMP") and im.mode in ("RGB","RGBA","P"):
            return {(256,1):"rgb-curve-256x1",(256,3):"rgb-curve-256x3-row-rgb"}.get(im.size)
    return None


def inspect_builtin_lut(folder,name):
    try:
        folder=Path(folder)
        data=_within(folder,"Data")
        configs=[f for f in data.glob("*.conf") if f.is_file() and not f.is_symlink()]
        if len(configs)!=1 or not 0<configs[0].stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=configs[0].read_bytes()
        text=raw.decode("utf-8-sig")
        parse_json(text)
        doc=json.loads(text)
        textures=doc["TEXTURES"]
        if not isinstance(textures,list) or not textures or any(set(x)!={"TYPE","FILE"} or x["TYPE"]!="image" for x in textures):
            return None
        params=doc["PARAMS"]
        # Only the observed alpha-only shader family. Other colour/lighting
        # controls need their own mapping instead of discarding parameters.
        if params!=[{"NAME":"alpha","TYPE":"int","DEFAULT":100,"MIN":0,"MAX":100}]:
            return None
        files=tuple(x["FILE"] for x in textures)
        if len(set(files))!=len(files):
            return None
        if doc.get("OPENCL")=="Ash.cl" and doc.get("OPENGL")=="Ash.frag" and len(files)==1:
            chosen=files
        else:
            chosen=CURVES.get(name)
            if not chosen or not all(n in files for n in chosen):
                return None
        encodings=[]
        for file in chosen:
            path=_relative_file(data,file,{".png",".bmp"})
            encoding=_encoding(path)
            if encoding is None:
                return None
            encodings.append({"file":path.name,"encoding":encoding})
        if doc.get("OPENCL")=="Ash.cl" and any(not x["encoding"].startswith("tiled-64") for x in encodings):
            return None
        # Known placeholder texture is not a graded source asset. Other
        # declared inputs are explicitly recorded as unmapped components.
        extras=[v for v in files if v not in chosen and v.casefold()!="t.png"]
        scope=("lut-component-only" if extras else "descriptor-ordered-curve-chain-comparison"
               if len(encodings)>1 else "single-table-comparison")
        return {"kind":"builtin-filter-lut","config_file":configs[0].name,"config_sha256":sha256(raw).hexdigest(),
                "guid":str(uuid.UUID(doc["GUID"])),"tables":encodings,"unmapped_textures":extras,
                "comparison_scope":scope,"alpha_default":100}
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None

def inspect_downloaded_lut(directory):
    """Local GPUFilter config which declares a single Ash-family LUT."""
    try:
        directory=Path(directory)
        xml,xml_sha=_descriptor(_relative_file(directory,"filter.xml",{".xml"}))
        if (xml.tag!="Filter" or {c.tag for c in xml}!={"GUID","Name","Transition","GPUFilter"}
                or len(xml)!=4 or xml.findtext("Transition")!="0"):
            return None
        gpu=xml.find("GPUFilter")
        if len(gpu)!=1 or gpu[0].tag!="ConfigFile":
            return None
        config=_relative_file(directory,gpu.findtext("ConfigFile"),{".conf"})
        if not 0<config.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=config.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        # This descriptor has no NAME; XML and config share exact GUID.
        if (str(uuid.UUID(doc["GUID"]))!=str(uuid.UUID(xml.findtext("GUID")))
                or doc.get("OPENCL")!="Ash.cl" or len(doc["TEXTURES"])!=1
                or doc["PARAMS"]!=[{"NAME":"alpha","TYPE":"int","DEFAULT":100,"MIN":0,"MAX":100}]):
            return None
        tex=doc["TEXTURES"][0]
        if set(tex)!={"TYPE","FILE"} or tex["TYPE"]!="image":
            return None
        path=_relative_file(directory,tex["FILE"],{".png"})
        encoding=_encoding(path)
        if encoding not in ("tiled-64-row-major-rgb","tiled-64-row-major-rgba-opaque"):
            return None
        return {"kind":"downloaded-filter-lut","filter_sha256":xml_sha,
                "config_file":config.name,"config_sha256":sha256(raw).hexdigest(),
                "guid":str(uuid.UUID(doc["GUID"])),"tables":[{"file":path.name,"encoding":encoding}],
                "unmapped_textures":[],"comparison_scope":"single-table-comparison","alpha_default":100}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ET.ParseError):
        return None



def builtin_lut_graph(row,install_root,profile_root=None):
    from . import pin
    recipe=row["asset_recipe"]
    if recipe["kind"]=="downloaded-filter-lut":
        data=_within(_within(profile_root,row["local_package"]),recipe["data_directory"])
        current=inspect_downloaded_lut(data)
        expected={k:v for k,v in recipe.items() if k!="data_directory"}
    else:
        folder=_within(install_root,row["location"])
        data=_within(folder,"Data")
        current=inspect_builtin_lut(folder,row["name"])
        expected=recipe
    if current!=expected:
        raise ValueError("Installed filter LUT descriptor changed since catalogue audit")
    nodes=[{"id":"a","type":"source"}]
    prior="a"
    for i,table in enumerate(recipe["tables"]):
        uid=f"lut-{i}"
        path=_relative_file(data,table["file"],{".png",".bmp"})
        nodes.append(validate_lut_node({"id":uid,"type":"pinned_lut","inputs":[prior],
                                         "lut_asset":pin(path),"lut_encoding":table["encoding"]}))
        prior=uid
    return {"nodes":nodes,"output":prior}
