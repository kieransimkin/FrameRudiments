"""Exact installed plugin descriptor bindings to reusable native graph components."""
from pathlib import Path
from hashlib import sha256
from ..io import parse_json,number
from ..effect_graph import EffectGraph
from .filmora_catalog_assets import _relative_file,_within,MAX_DESCRIPTOR
from .filmora_chroma import native_key_from_values

RECIPES={
    ("effect-plugin","ChromaKey"):("ChromaKey/ChromeKeyEffect.conf","59D8083B-9388-43BB-AF8A-F4B64E1F9C73","legacy-rgb"),
    ("effect-plugin","ChromaKey_V1_Legacy"):("Data/ChromaKey_V1_Legacy.conf","7DA5F0A7-4A0F-45E8-A786-3142DDEE025B","legacy-packed"),
    ("effect-plugin","ChromaKeyV2"):("Data/ChromeKeyEffectV2.conf","A7B7429B-0DDA-46C0-8574-6FD16233F896","packed"),
    ("effect-plugin","ChromaKeyV3"):("Data/ChromaKeyEffectV3.conf","0E6B5DDD-3A58-40B1-9C75-57475540433F","packed"),
    ("effect-plugin","LUT"):("LUT.conf","74EB022D-1D73-4D1E-9F70-487C356D46CD","lut"),
    ("core-effect","log_restoration"):("description.json","video/effect/logrestoration","lut"),
    ("effect-plugin","AlphaTransition"):("AlphaTransition.conf","196B1CF1-E6C2-45E0-AFA8-89A8BCD8F8B6","alpha-transition"),
}
OPAQUE={
    ("video-effect","Aibao"):("Data/Aibao.conf","EE53FABA-42CD-486e-AAF7-A3549401CA9E"),
    ("video-effect","AmPlash"):("Data/AmPlash.conf","4E7B2717-D7A7-4725-83FF-E3705512F8E8"),
    ("video-effect","Baltan"):("Data/Baltan.conf","E27040D3-6FEE-4708-B95B-384055CE7FDA"),
    ("video-effect","DelayGrab"):("Data/DelayGrab.conf","9F704262-6F1E-4039-B05D-490A59D6B8CF"),
    ("video-effect","Sequence_1"):("Data/Sequence 1.conf","6895A7C7-928E-48e2-8CB0-DC0485646A5B"),
    ("video-effect","Sequence_2"):("Data/Sequence 2.conf","6895A7C7-928E-48e2-8CB1-DC0485646A5B"),
    ("video-transition","fade2"):("fade2.conf","B8437D46-123B-425E-B6E6-C091353AE98D"),
    ("audio-transition","audio_dealiasing"):("description.json","audio/blender/transition-dealiasing"),
}
CHROMA={"tolerance","thickness","feather"}
EXPECTED={
    "legacy-rgb":CHROMA|{"red","green","blue","offset","mode"},
    "legacy-packed":CHROMA|{"color","offset","mode"},
    "packed":CHROMA|{"color","pedestal","shadow","spill_suppression","mode"},
}


def inspect_plugin(folder,kind,name):
    try:
        key=(kind,name)
        if key in OPAQUE:
            rel,identity=OPAQUE[key]
            mode="reference-required"
        else:
            rel,identity,mode=RECIPES[key]
        rel=Path(rel)
        f=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".conf",".json"})
        if not 0<f.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=f.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if (doc.get("GUID") or doc.get("unique_name"))!=identity:
            return None
        fields={}
        for p in doc.get("PARAMS",doc.get("params",[])):
            k=p.get("NAME",p.get("name"))
            if k in fields or not isinstance(k,str):
                return None
            d=p.get("DEFAULT",p.get("default_value"))
            if type(d) in (int,float):
                low,high=p.get("MIN"),p.get("MAX")
                number(d,k,minimum=low,maximum=high)
                fields[k]={"default":d,"min":low,"max":high}
            else:
                fields[k]={"type":"explicit-input"}
        if mode in EXPECTED and set(fields)!=EXPECTED[mode]:
            return None
        if mode=="lut" and "lut3dPath" not in fields or mode=="alpha-transition" and set(fields)!={"imagePath"}:
            return None
        return {"mode":mode,"identity":identity,"descriptor_sha256":sha256(raw).hexdigest(),"fields":fields}
    except (KeyError,TypeError,ValueError,OSError,AttributeError):
        return None


def plugin_graph(row,install_root,progress,controls,source_matte):
    rec=row["plugin_recipe"]
    if inspect_plugin(_within(install_root,row["location"]),row["kind"],row["name"])!=rec:
        raise ValueError("Installed plugin descriptor changed")
    mode=rec["mode"]
    fields=rec["fields"]
    controls={} if controls is None else controls
    if not isinstance(controls,dict):
        raise ValueError("Plugin controls must be an object")
    nodes=[{"id":"a","type":"source"}]
    if mode=="alpha-transition":
        if controls or not source_matte:
            raise ValueError("Explicit source matte required for alpha transition")
        nodes.extend([{"id":"b","type":"source"},{"id":"source-matte","type":"source"},
                      {"id":"result","type":"transition","inputs":["a","b","source-matte"],
                       "transition_style":"matte","matte_channel":"luminance","progress":progress}])
    elif mode=="lut":
        from ..cube_lut import validate_lut_node
        if not {"lut_asset","lut_encoding"}<=set(controls) or set(controls)-{"lut_asset","lut_encoding","alpha"}:
            raise ValueError("Explicit hash-pinned local LUT and encoding required")
        alpha=controls.get("alpha",100)
        if "alpha" not in fields and alpha!=100:
            raise ValueError("Log restoration has no mix control")
        number(alpha,"alpha",minimum=0,maximum=100)
        nodes.append(validate_lut_node({"id":"result","type":"pinned_lut","inputs":["a"],
                             "lut_asset":controls["lut_asset"],"lut_encoding":controls["lut_encoding"],"mix":alpha/100}))
    elif mode in EXPECTED:
        allowed=EXPECTED[mode]-{"offset","shadow","mode"}
        if set(controls)-allowed:
            raise ValueError("Unknown or unverified vendor chroma control")
        d={k:v["default"] for k,v in fields.items()}
        for k,v in controls.items():
            if type(d[k]) is int and type(v) is not int:
                raise ValueError("Integer chroma control required")
            number(v,k,minimum=fields[k]["min"],maximum=fields[k]["max"])
            d[k]=v
        if mode=="legacy-rgb":
            color=d["red"]*65536+d["green"]*256+d["blue"]
        else:
            color=d["color"]
        if color<0:
            raise ValueError("Explicit packed RGB key colour required")
        native=native_key_from_values({**d,"color":color,"pedestal":d.get("pedestal",0),
                                       "spill_suppression":d.get("spill_suppression",0)})
        nodes.append({"id":"result","type":"chroma_key","inputs":["a"],**native})
    else:
        raise ValueError("Opaque vendor effect requires reference output")
    graph={"nodes":nodes,"output":"result"}
    EffectGraph(graph)
    return graph
