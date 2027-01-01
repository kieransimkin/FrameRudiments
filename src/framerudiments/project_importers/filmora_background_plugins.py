"""Native background-fill plugin components from exact installed descriptors."""
from pathlib import Path
from hashlib import sha256
from ..io import parse_json,number
from ..effect_graph import EffectGraph
from .filmora_catalog_assets import _within,_relative_file,MAX_DESCRIPTOR

COMPONENTS={
    "Basic Blur":("Basic_blur/Data/BasicBlur.conf","332E16ED-4524-4D13-AAE9-11DBA0C63E17",{"blurriness"}),
    "Directional Blur":("Direction_blur/Data/Direction_blur.conf","B438E189-87A7-41AE-B66F-997F64852C91",{"direction","blurriness"}),
    "Radial Blur":("Radial_Blur/Data/RadialBlur.conf","469AF138-F5B4-44C7-ABAA-2E2FAA4429ED",
                   {"XBlurCenter","YBlurCenter","blurriness","BlurRadius","FocusRadius","Type"}),
    "Grainy Blur":("Grainy_Blur/Data/GrainyBlur.conf","DF4AB881-16A7-47E0-8B8F-57E4218B2032",{"blurriness","Angle","Smoothness"}),
    "Colour Blur":("Color_Blur/Data/ColorBlur.conf","41EE82CB-959E-45A8-BFCF-99CBD0832950",
                   {"uEclosion","blurriness","RBlurIntension","GBlurIntension","BBlurIntension"}),
    "Copy":("DoCopy/Data/DoCopy.conf","CBADA600-518A-4C05-BAAF-D1147B84190B",set()),
    "Beam Eclosion":("Beam_Eclosion/Data/Beam Eclosion.conf","C64ECC4D-F39E-77BB-673E-F9B7387C49FD",
                    {"uEclosion","uBoundLeftX","uBoundLeftY","uBoundRightX","uBoundRightY","uViewSizeWidth","uViewSizeHeight","Intensity"}),
}


def inspect_background_component(folder,name):
    try:
        rel,guid,required=COMPONENTS[name]
        rel=Path(rel)
        path=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"]!=guid:
            return None
        fields={}
        for p in doc.get("PARAMS",[]):
            k=p["NAME"]
            if k in fields:
                return None
            number(p["DEFAULT"],k,minimum=p["MIN"],maximum=p["MAX"])
            fields[k]={"default":p["DEFAULT"],"min":p["MIN"],"max":p["MAX"]}
        if set(fields)!=required:
            return None
        return {"component":name,"guid":guid,"descriptor_sha256":sha256(raw).hexdigest(),"controls":fields,
                "reference_required":name=="Beam Eclosion"}
    except (KeyError,TypeError,ValueError,OSError,AttributeError):
        return None


def component_rows(item,app_root):
    if item.name!="BackgroundFill":
        return
    for name in COMPONENTS:
        rec=inspect_background_component(item,name)
        if rec:
            yield {"key":f"builtin:effect-plugin-component:BackgroundFill:{name}",
                   "kind":"effect-plugin-component","name":f"BackgroundFill: {name}","availability":"installed-builtin",
                   "location":item.relative_to(app_root).as_posix(),"descriptors":[],"background_component_recipe":rec}


def background_graph(row,install_root,controls):
    rec=row["background_component_recipe"]
    name=rec["component"]
    if inspect_background_component(_within(install_root,row["location"]),name)!=rec:
        raise ValueError("Installed background component changed")
    if rec["reference_required"]:
        raise ValueError("Opaque beam eclosion requires reference output")
    controls={} if controls is None else controls
    allowed=rec["controls"].keys()-{"Type","Smoothness"}
    if name=="Radial Blur":
        allowed=allowed|{"native_mode"}
    if not isinstance(controls,dict) or set(controls)-allowed:
        raise ValueError("Unknown or unverified background control")
    d={k:v["default"] for k,v in rec["controls"].items()}
    for k,v in controls.items():
        if k in d:
            f=rec["controls"][k]
            number(v,k,minimum=f["min"],maximum=f["max"])
            d[k]=v
    nodes=[{"id":"a","type":"source"}]
    prior="a"
    def optic(mode,**kwargs):
        nonlocal prior
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":"optical","inputs":[prior],"optic":mode,
                      **{"optic_"+k:v for k,v in kwargs.items()}})
        prior=uid
    if name=="Basic Blur":
        optic("box_blur",amount=1,size=d["blurriness"]/100)
    elif name=="Directional Blur":
        optic("directional",amount=d["blurriness"]/30,angle=d["direction"])
    elif name=="Radial Blur":
        mode=controls.get("native_mode")
        if mode not in ("radial_zoom_blur","radial_spin_blur"):
            raise ValueError("Explicit native radial zoom or spin comparison required; vendor Type enum unverified")
        optic(mode,amount=d["blurriness"]/50*d["BlurRadius"],size=d["FocusRadius"],
              x=d["XBlurCenter"]-.5,y=d["YBlurCenter"]-.5)
    elif name=="Grainy Blur":
        optic("directional",amount=d["blurriness"]/100,angle=d["Angle"])
        optic("grain_blur",amount=d["blurriness"]/100,size=d["blurriness"]/100)
    elif name=="Colour Blur":
        radius=d["uEclosion"]*d["blurriness"]/100
        optic("channel_blur",amount=1,**{k:min(128,radius*d[v]) for k,v in
              (("red_blur","RBlurIntension"),("green_blur","GBlurIntension"),("blue_blur","BBlurIntension"))})
    else:
        nodes.append({"id":"copy","type":"copy","inputs":["a"]})
        prior="copy"
    graph={"nodes":nodes,"output":prior}
    EffectGraph(graph)
    return graph
