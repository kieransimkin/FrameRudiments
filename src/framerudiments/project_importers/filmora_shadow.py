"""Observed Basic drop shadow and explicitly disabled inner shadow."""
import re
from .filmora_basic import GUID, _digest, _guid, _userdata

INNER_ID="6648755B-A946-4913-80EA-D3A46F1D43CB"
EXPECTED={"EnableShadow":1,"nAlpha":100,"nBlur":0,"nDistance":2,"dwValue":-16777216}
SHADOW_PROFILE="post-placement-black-shadow-diagonal-pixel-comparison"


def split_shadow(transform):
    """Extract observed static flags, retaining the complete affine payload separately."""
    rows=transform.get("paramList",[])
    if not isinstance(rows,list):
        raise ValueError("Invalid Filmora shadow parameters")
    if not any(isinstance(row,dict) and row.get("name") in EXPECTED.keys()-{"dwValue"} for row in rows):
        return transform,None
    remaining=[]
    found={}
    for row in rows:
        name=row.get("name") if isinstance(row,dict) else None
        if not isinstance(name,str) or name not in EXPECTED:
            remaining.append(row)
            continue
        value={"paramType":5,"unValue":EXPECTED[name]}
        if name in found or set(row)!={"name","fxParam"} or _digest(row["fxParam"])!=_digest(value):
            raise ValueError("Unmapped Filmora drop shadow control")
        found[name]=row["fxParam"]["unValue"]
    if found!=EXPECTED:
        raise ValueError("Incomplete Filmora drop shadow controls")
    remaining.append({"name":"dwValue","fxParam":{"paramType":5,"unValue":1186339}})
    native={"optic":"layer_style","style":{"style_type":"drop_shadow","style_color":"#000000",
            "style_strength":1,"style_blur":0,"style_spread":0,"style_offset":[2,2]}}
    return {**transform,"paramList":remaining},{"profile":SHADOW_PROFILE,"native":native,
        "payload_sha256":_digest(transform),"controls":found,"status":"offset-direction-and-units-editor-parity-unverified"}


def disabled_inner(effect):
    fixed={"display":"InnerShadow","enable":False,"id":INNER_ID,"placeholder":False,"placeholderStatus":0,"type":3}
    if (not isinstance(effect,dict) or set(effect)!=set(fixed)|{"thisUId","userData"}
            or any(_digest(effect[k])!=_digest(v) for k,v in fixed.items())
            or not isinstance(effect["thisUId"],str) or not re.fullmatch(GUID,effect["thisUId"])):
        raise ValueError("Unmapped or enabled Filmora inner shadow")
    data=_userdata(effect["userData"])
    if not {3,7}<=set(data)<={3,7,130} or not _guid(data[3],True) or data[7]!=b"\x01" or data.get(130,b"{}")!=b"{}":
        raise ValueError("Unmapped Filmora inner shadow metadata")
    return {"id":INNER_ID,"payload_sha256":_digest(effect),"native":None,"status":"explicitly-disabled"}


def validate_selector(clip,data):
    if 30303 not in data:
        return
    if data[30303]!=b"dropShadow":
        raise ValueError("Unknown Filmora shadow selector")
    chains=clip.get("effectChainList",[])
    if not chains or chains[0].get("name")!="Basic" or len(chains[0].get("effectList",[]))!=3:
        raise ValueError("Unbound Filmora shadow selector")
    _,shadow=split_shadow(chains[0]["effectList"][1])
    if shadow is None:
        raise ValueError("Unbound Filmora shadow selector")
    disabled_inner(chains[0]["effectList"][2])
