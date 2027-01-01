"""Native comparisons of exact locally downloaded GPU-filter descriptors."""
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import ParseError
from ..io import parse_json, number
from ..effect_graph import EffectGraph
from .filmora_catalog_assets import _descriptor,_relative_file,_within,MAX_DESCRIPTOR

# (type, numeric ID, slug) plus the actual XML/config identity.
IDENTITIES={
    (3,59828906,"Copy"):("Copy","8B7D80EA-09CE-4B5B-A510-F1B83B4752B1","Copy.conf","copy"),
    (164,61501166,"None_AIRelight"):("None","8E932927-BFA4-4DB1-8762-F8DDA6C20C0B","Copy.conf","copy"),
    (167,61540506,"AIMosaic_None"):("AI Mosaic None","F5E78A4F-8B65-4427-B9FD-73C33AF2191D","AI Mosaic None.conf","empty-mosaic"),
    (3,34544702,"Allpurpose_BlendMode"):("Allpurpose BlendMode","7016EEB2-792D-4931-AB00-CCDF0A1AF5EF","Allpurpose BlendMode.conf","blend"),
    (3,1858902,"Allpurpose_Adjust"):("Allpurpose Adjust","B6BE61D7-DBE1-43E5-9B57-B1E5FDFCB3F7","Allpurpose Adjust.conf","adjust"),
    (3,1866698,"Allpurpose_Position"):("Allpurpose Position","FAC6E04D-ACC5-49D1-9D98-A491302ED0EB","Allpurpose Position.conf","position"),
    (3,61420282,"Resolution_Adaptation"):("ResolutionAdaptation","DDAA7AEF-93C4-4197-B315-F59F2BF18201","ResolutionAdaptation.conf","grid"),
    (3,59474354,"AR_Lut_Color_Filter"):("Lut Color Filter","8A10115A-2F33-45C6-9D7D-A379D5C7D1BD","Lut Color Filter.conf","lut"),
}
EXPECTED={
    "copy":set(),
    "empty-mosaic":{"Strength","Feather","Opacity","Reverse","FaceMosaicID"},
    "blend":{"TexWidth","TexHeight","Premultiplied","Blend","OverlayOpacity","Opacity"},
    "adjust":{"hue","saturation","brightness","contrast"},
    "position":{"scale","rotate","position_x","position_y"},
    "grid":{"TexWidth","TexHeight"},
    "lut":{"Filter","Exposure","Contrast","Brightness","Saturation","Temperature","Hue","GlobalLutIntensity"},
}


def inspect_downloaded_control(directory,identity):
    try:
        title,guid,filename,mode=IDENTITIES[identity]
        directory=Path(directory)
        xml,digest=_descriptor(_relative_file(directory,"filter.xml",{".xml"}))
        if (xml.tag!="Filter" or len(xml)!=4 or {x.tag for x in xml}!={"GUID","Name","Transition","GPUFilter"}
                or xml.findtext("Transition")!="0" or xml.findtext("GUID").casefold()!=guid.casefold()
                or xml.findtext("Name")!=title or len(xml.find("GPUFilter"))!=1
                or xml.findtext("GPUFilter/ConfigFile")!=filename):
            return None
        conf=_relative_file(directory,filename,{".conf"})
        if not 0<conf.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=conf.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"].casefold()!=guid.casefold() or doc["NAME"]!=title:
            return None
        params=doc.get("PARAMS",[])
        if not isinstance(params,list) or len(params)!=len(EXPECTED[mode]):
            return None
        fields={}
        for p in params:
            key=p["NAME"]
            if key in fields:
                return None
            if key=="FaceMosaicID":
                if p["DEFAULT"]!="[]":
                    return None
                fields[key]={"default":"[]","type":"empty-selection"}
            else:
                kind=p["TYPE"]
                if kind not in ("float","int"):
                    return None
                low,high=p["MIN"],p["MAX"]
                number(low,key)
                number(high,key)
                number(p["DEFAULT"],key,minimum=low,maximum=high)
                fields[key]={"default":p["DEFAULT"],"min":low,"max":high,"type":kind}
        if set(fields)!=EXPECTED[mode]:
            return None
        asset={}
        if mode=="lut":
            from .filmora_catalog_lut import _encoding
            if doc.get("TEXTURES")!=[{"TYPE":"image","FILE":"Lut.png"}]:
                return None
            path=_relative_file(directory,"Lut.png",{".png"})
            encoding=_encoding(path)
            if encoding not in ("tiled-64-row-major-rgb","tiled-64-row-major-rgba-opaque"):
                return None
            # The comparison always reads the exact local table, never a
            # reconstructed grade. Header-only during the inventory.
            asset={"lut_file":path.name,"lut_encoding":encoding}
        return {"kind":"downloaded-control-graph","mode":mode,"guid":guid,"filter_sha256":digest,
                "config_sha256":sha256(raw).hexdigest(),"config_file":filename,"controls":fields,
                "comparison_scope":"explicit-native-descriptor-component",**asset}
    except (KeyError,TypeError,ValueError,OSError,AttributeError,ParseError):
        return None


def downloaded_control_graph(row,profile_root,controls):
    from ..effect_graph_blend import COMPOSITE_MODES
    recipe=row["download_control_recipe"]
    identity=(row["resource_type"],row["resource_id"],row["slug"])
    directory=_within(_within(profile_root,row["local_package"]),recipe["data_directory"])
    if inspect_downloaded_control(directory,identity)!={k:v for k,v in recipe.items() if k!="data_directory"}:
        raise ValueError("Installed downloaded control descriptor changed")
    mode=recipe["mode"]
    permitted={
        "copy":set(),"empty-mosaic":set(),"blend":{"blend_mode","OverlayOpacity","Opacity"},
        "adjust":EXPECTED["adjust"],"position":EXPECTED["position"],"grid":EXPECTED["grid"],"lut":EXPECTED["lut"],
    }[mode]
    controls={} if controls is None else controls
    if not isinstance(controls,dict) or set(controls)-permitted:
        raise ValueError("Unknown downloaded native control")
    fields=recipe["controls"]
    d={k:field["default"] for k,field in fields.items()}
    for k,v in controls.items():
        if k=="blend_mode":
            continue
        f=fields[k]
        if f["type"]=="int" and type(v) is not int:
            raise ValueError("Integer downloaded control required")
        number(v,k,minimum=f["min"],maximum=f["max"])
        d[k]=v
    nodes=[{"id":"a","type":"source"}]
    def add(kind,*inputs,**cfg):
        uid=f"node-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":list(inputs),**cfg})
        return uid
    def optic(source,mode,**cfg):
        return add("optical",source,optic=mode,**{"optic_"+k:v for k,v in cfg.items()})
    out="a"
    if mode in ("copy","empty-mosaic"):
        out=add("copy","a")
    elif mode=="blend":
        selected=controls.get("blend_mode")
        if selected not in COMPOSITE_MODES:
            raise ValueError("Explicit native blend_mode required; vendor blend enum unverified")
        nodes.append({"id":"overlay","type":"source"})
        layer=add("opacity","overlay",opacity=d["OverlayOpacity"]*d["Opacity"]/10000)
        out=add("composite","a",layer,mode=selected)
    elif mode=="adjust":
        out=optic(out,"hue_shift",hue_turns=d["hue"]/100)
        out=optic(out,"color_correction",brightness=d["brightness"]/100,contrast=d["contrast"]/100,saturation=d["saturation"]/100)
    elif mode=="position":
        out=optic(out,"transform",scale_x=d["scale"],scale_y=d["scale"],angle=d["rotate"],
                  x=d["position_x"]/100,y=d["position_y"]/100)
    elif mode=="grid":
        out=add("raster_effect",out,raster_type="nearest_grid",nearest_grid_size=[d["TexWidth"],d["TexHeight"]])
    elif mode=="lut":
        from . import pin
        from ..cube_lut import validate_lut_node
        out=add("pinned_lut",out,lut_asset=pin(_relative_file(directory,recipe["lut_file"],{".png"})),
                lut_encoding=recipe["lut_encoding"],mix=d["Filter"]*d["GlobalLutIntensity"]/10000)
        nodes[-1]=validate_lut_node(nodes[-1])
        out=optic(out,"hue_shift",hue_turns=d["Hue"]/100)
        out=optic(out,"color_correction",exposure=d["Exposure"]*3/100,contrast=d["Contrast"]/100,
                  brightness=d["Brightness"]/100,saturation=d["Saturation"]/100,warmth=d["Temperature"]/100)
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
