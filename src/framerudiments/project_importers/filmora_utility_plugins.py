"""Native installed Utility components using graph-based geometry and explicit mattes."""
from hashlib import sha256
from pathlib import Path
from ..io import parse_json,number
from ..effect_graph import EffectGraph
from .filmora_catalog_assets import _within,_relative_file,MAX_DESCRIPTOR
from .filmora_catalog_services import inspect_service,service_graph,crop_to_fill_controls
from .filmora_path_graphs import corner_pin_graph

COMPONENTS={
    "Corner pin":("Cornerpin/Data/Cornerpin.conf","F8BB1068-4E41-4D33-A933-25AD3F2D2E86",
                  {f"{p}{axis}" for p in ("left_up","right_up","left_down","right_down") for axis in "xy"}),
    "Crop":("cropFilter/Data/cropFilter.conf","8FAE6EDE-E9A9-4D36-A2DE-95EFD848D858",
            {"left","right","top","bottom","autoZoom","blurEdges"}),
    "Do Mask":("DoMask/DoMask.conf","044425B9-9211-48E5-98DC-3807E7B3BD3E",{"alpha","invert_mask"}),
    "Face Off":("FaceOff/Data/FaceOff.conf","D02DB62B-0CFF-4944-8330-FA358C504D79",{"Profile"}),
    "Image Mask":("imageMask/Data/imageMask.conf","E9C6A2FD-10EE-474E-BD7A-2FB33AA8BD30",
                 {"Profile","x","y","width","height","blurStrength","invertMask"}),
    "Mosaic":("Mosaic/Data/roiBlur.conf","43E7D729-DCA4-420D-A6CB-0DDCA64F8C51",
              {"x","y","width","height","angle","Type","Intensity","Opacity"}),
    "Border":("pipBorder/Data/PipBorder.conf","7565A3DC-6BE2-48BA-9080-886E34EC497D",
              {"Size","Blur","Opacity","Start","End","Gradient Direction"}),
    "Round rectangle":("roundrect/Data/roundrect.conf","6C1B8A98-02EE-423D-B30C-A6C29ECA0CD5",
                       {"LeftTop","RightTop","LeftBottom","RightBottom"}),
    "Shape Mask":("ShapeMask/Data/pathMask.conf","09913F15-9C83-438F-A226-0EB26E8B8F7A",
                  {"blurStrength","ptsX","roiX","roiY","roiWidth","roiHeight","roiAngle","invertMask"}),
    "Circular Tilt Shift":("tiltShiftCircle/Data/tiltShiftCircle.conf","D58C0972-7E9E-47C5-8B77-450CD2CFB4A7",
                           {"intensity","size","centerX","centerY"}),
    "Linear Tilt Shift":("tiltShiftLinear/Data/tiltShiftLinear.conf","E9A88F39-C6E2-4B32-8961-BA55963357ED",
                         {"intensity","size","centerX","centerY","rotation"}),
}


def inspect_utility(folder,name):
    try:
        rel,guid,expected=COMPONENTS[name]
        rel=Path(rel)
        path=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"]!=guid:
            return None
        fields={}
        for p in doc["PARAMS"]:
            k=p["NAME"]
            if k in fields:
                return None
            if k=="Profile" and p["TYPE"]=="string":
                fields[k]={"type":"explicit-asset"}
            else:
                number(p["DEFAULT"],k,minimum=p["MIN"],maximum=p["MAX"])
                fields[k]={"default":p["DEFAULT"],"min":p["MIN"],"max":p["MAX"]}
        if set(fields)!=expected:
            return None
        return {"component":name,"guid":guid,"descriptor_sha256":sha256(raw).hexdigest(),"controls":fields}
    except (KeyError,TypeError,ValueError,OSError,AttributeError):
        return None


def component_rows(item,app_root):
    if item.name!="Utility":
        return
    for name in COMPONENTS:
        rec=inspect_utility(item,name)
        if rec:
            yield {"key":f"builtin:effect-plugin-component:Utility:{name}",
                   "kind":"effect-plugin-component","name":f"Utility: {name}","availability":"installed-builtin",
                   "location":item.relative_to(app_root).as_posix(),"descriptors":[],"utility_component_recipe":rec}


def utility_graph(row,install_root,canvas,controls,source_matte):
    rec=row["utility_component_recipe"]
    name=rec["component"]
    folder=_within(install_root,row["location"])
    if inspect_utility(folder,name)!=rec:
        raise ValueError("Installed utility descriptor changed")
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Utility comparison requires bounded canvas")
    controls={} if controls is None else controls
    permitted={
        "Crop":{"left","right","top","bottom","autoZoom"},
        "Image Mask":{"blurStrength","invertMask","native_pose","matte_channel"},
        "Shape Mask":{"blurStrength","invertMask","path_spec"},
        "Do Mask":{"alpha","invert_mask","matte_channel"},"Face Off":{"matte_channel"},
        "Mosaic":rec["controls"].keys()-{"Type"},
        "Border":rec["controls"].keys()-{"Gradient Direction"},
    }.get(name,rec["controls"].keys())
    if not isinstance(controls,dict) or set(controls)-set(permitted):
        raise ValueError("Unknown or unverified utility component control")
    d={k:v["default"] for k,v in rec["controls"].items() if "default" in v}
    for k,v in controls.items():
        if k in d:
            f=rec["controls"][k]
            number(v,k,minimum=f["min"],maximum=f["max"])
            if type(d[k]) is int and type(v) is not int:
                raise ValueError("Integer utility control required")
            d[k]=v
    if name=="Corner pin":
        return corner_pin_graph(d,canvas)
    if name in ("Mosaic","Border"):
        # Reuse the actual existing default-advanced service graph, with the
        # plugin's independently verified local descriptor and same identity.
        target="Mosaic" if name=="Mosaic" else "pipBorder"
        location=(Path(row["location"])/Path(COMPONENTS[name][0]).parent).as_posix()
        service=inspect_service(_within(install_root,location),"default-effect-advanced",target)
        if service is None or service["descriptor_sha256"]!=rec["descriptor_sha256"]:
            raise ValueError("Utility service identity differs")
        return service_graph({"kind":"default-effect-advanced","name":target,"location":location,"service_recipe":service},
                             install_root=install_root,source_matte=source_matte,canvas=canvas,rate=48000,channels=2,
                             bpm=None,start_beat=0,duration_beats=None,duration_seconds=None,visual_controls=controls)
    nodes=[{"id":"a","type":"source"}]
    prior="a"
    def add(kind,*inputs,**kwargs):
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":list(inputs),**kwargs})
        return uid
    def optic(src,mode,**kwargs):
        return add("optical",src,optic=mode,**{"optic_"+k:v for k,v in kwargs.items()})
    def path_mask(src,spec):
        return optic(src,"path_fill_polygon",amount=1,path_spec=spec)
    def matte_channel():
        value=controls.get("matte_channel")
        if value not in ("alpha","luminance"):
            raise ValueError("Explicit native alpha or luminance matte channel required")
        return value
    if name=="Crop":
        x,y=d["left"]/100,d["top"]/100
        w,h=1-x-d["right"]/100,1-y-d["bottom"]/100
        if w<=0 or h<=0:
            raise ValueError("Crop cannot remove entire image")
        if d["autoZoom"]:
            prior=optic("a","transform",**crop_to_fill_controls(x,y,w,h))
        elif x or y or w!=1 or h!=1:
            prior=path_mask("a",{"points":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]],"closed":True})
    elif name=="Round rectangle":
        from ..path_mattes import rounded_rectangle_path
        prior=path_mask("a",rounded_rectangle_path(canvas,[d[k]/100 for k in ("LeftTop","RightTop","RightBottom","LeftBottom")]))
    elif name in ("Do Mask","Image Mask","Face Off"):
        if not source_matte:
            raise ValueError("Explicit source matte required")
        channel=matte_channel()
        nodes.append({"id":"source-matte","type":"source"})
        mask="source-matte"
        if name=="Image Mask" and "native_pose" in controls:
            pose=controls["native_pose"]
            if not isinstance(pose,dict) or set(pose)-{"x","y","scale_x","scale_y","angle"}:
                raise ValueError("Unknown native matte pose")
            mask=optic(mask,"transform",**pose)
        if name=="Face Off":
            nodes.append({"id":"replacement","type":"source"})
            cut=add("matte","replacement",mask,matte_channel=channel)
            prior=add("composite","a",cut,mode="over")
        else:
            prior=add("matte","a",mask,matte_channel=channel,
                      invert=bool(d.get("invert_mask",d.get("invertMask",0))),
                      mask_opacity=d.get("alpha",100)/100,feather=d.get("blurStrength",0))
    elif name=="Shape Mask":
        from ..path_mattes import validate_path_spec
        spec=validate_path_spec(controls.get("path_spec"))
        if not spec["closed"]:
            raise ValueError("Closed path required for shape mask")
        plate=add("procedural_field","a",field_type="constant",field_value=1,field_alpha_source="opaque")
        mask=path_mask(plate,spec)
        prior=add("matte","a",mask,matte_channel="alpha",invert=bool(d["invertMask"]),feather=d["blurStrength"])
    else:
        mode="tilt_circle" if name=="Circular Tilt Shift" else "tilt_band"
        params={"amount":d["intensity"],"size":d["size"],"x":d["centerX"]-.5,"y":d["centerY"]-.5}
        if mode=="tilt_band":
            params["angle"]=d["rotation"]
        prior=optic("a",mode,**params)
    if prior=="a":
        prior=add("copy","a")
    graph={"nodes":nodes,"output":prior}
    EffectGraph(graph)
    return graph
