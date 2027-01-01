"""Observed Filmora CurveColor periodic and cross-property curves."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import re

from ..io import parse_json
from ..hue_curves import validate_hue_curves
from .filmora_basic import GUID, _digest, _guid, _userdata

HUE_ID = "video/effect/curvecolor"
PROFILE = "six-cross-hsl-bezier"
NAMES = {"Hue2Hue":"hue_hue","Hue2Sat":"hue_sat","Hue2Lum":"hue_lum",
         "Lum2Sat":"lum_sat","Sat2Sat":"sat_sat","Sat2Lum":"sat_lum"}
FIELDS = {"curveType","xLBound","xUBound","xStep","yLBound","yUBound","yStep",
          "selectedPointIdx","points","leftCtrlPoints","rightCtrlPoints"}


def _coord(raw):
    if type(raw) is not int and not isinstance(raw,Decimal):
        raise ValueError("CurveColor coordinate must be an exact decimal number")
    token=str(raw)
    if len(token)>80 or ("e" in token.lower() and abs(int(token.lower().split("e")[1]))>24):
        raise ValueError("CurveColor coordinate exceeds precision budget")
    try:
        value=Fraction(token)
    except (ValueError,ZeroDivisionError) as exc:
        raise ValueError("Invalid CurveColor coordinate") from exc
    if abs(value)>1000 or value.denominator>10**24:
        raise ValueError("CurveColor coordinate outside bounded domain")
    return value


def _curve(name,raw):
    if not isinstance(raw,str) or not 1<len(raw)<=65536 or not raw.endswith("\0") or "\0" in raw[:-1]:
        raise ValueError("CurveColor needs observed null-terminated JSON")
    parse_json(raw[:-1])
    d=json.loads(raw[:-1],parse_float=Decimal)
    if not isinstance(d,dict) or set(d)!=FIELDS or type(d["curveType"]) is not int or d["curveType"] not in (0,1):
        raise ValueError("Unknown CurveColor schema")
    hue=name.startswith("hue_")
    span=Fraction(360) if hue else Fraction(1) if name.startswith("lum_") else Fraction(1,2)
    ymin,ymax=(Fraction(-180),Fraction(180)) if name=="hue_hue" else (Fraction(0),Fraction(2))
    if d["curveType"]==0:
        span,ymin,ymax=Fraction(360),Fraction(-180),Fraction(180)
    for field,expected in (("xLBound",0),("xUBound",span),("xStep",1),
                           ("yLBound",ymin),("yUBound",ymax),("yStep",1)):
        if _coord(d[field])!=expected:
            raise ValueError("Unexpected CurveColor axis bounds")
    def points(field):
        raw_points=d[field]
        if not isinstance(raw_points,list) or len(raw_points)>127:
            raise ValueError("Invalid CurveColor point list")
        result=[]
        for p in raw_points:
            if not isinstance(p,dict) or set(p)!={"pos","val"}:
                raise ValueError("Unknown CurveColor point")
            x,y=_coord(p["pos"]),_coord(p["val"])
            if not -span<=x<=2*span or not ymin<=y<=ymax:
                raise ValueError("CurveColor control outside authored bounds")
            result.append((x,y))
        return result
    knots,left,right=(points(f) for f in ("points","leftCtrlPoints","rightCtrlPoints"))
    if not len(knots)==len(left)==len(right) or type(d["selectedPointIdx"]) is not int or not -1<=d["selectedPointIdx"]<len(knots):
        raise ValueError("CurveColor point/control count or selection mismatch")
    if not knots:
        return None
    if d["curveType"]!=1 or len(knots)<2 or any(not 0<=x<=span for x,_ in knots):
        raise ValueError("Unknown active CurveColor curve type or knot range")
    start=knots[0][0] if hue else Fraction(0)
    if hue:
        if knots[-1][0]>=start+span:
            raise ValueError("Hue curve duplicates the periodic endpoint")
        knots.append((start+span,knots[0][1]))
        left.append((left[0][0]+span,left[0][1]))
    def normalize(pt):
        return [str((pt[0]-start)/span),str((pt[1]-ymin)/(ymax-ymin))]
    return {"offset":str(start/span),"curve":{"knots":[normalize(p) for p in knots],
        "first_controls":[normalize(p) for p in right[:len(knots)-1]],
        "second_controls":[normalize(p) for p in left[1:]]}}


def hue_curve_candidate(effect):
    allowed={"curve_color","display","id","paramList","placeholder","placeholderStatus","thisUId","type","userData"}
    if (not isinstance(effect,dict) or set(effect)!=allowed or effect["id"]!=HUE_ID
            or effect["display"]!="CurveColor" or type(effect["type"]) is not int or effect["type"]!=3
            or effect["placeholder"] is not False or type(effect["placeholderStatus"]) is not int
            or effect["placeholderStatus"]!=0 or not isinstance(effect["thisUId"],str)
            or not re.fullmatch(GUID,effect["thisUId"])):
        raise ValueError("Unknown CurveColor effect metadata")
    data=_userdata(effect["userData"])
    if (not {3,7}<=set(data)<={3,7,130,36878} or not _guid(data[3],True)
            or data[7]!=b"\x01" or data.get(130,b"{}")!=b"{}"
            or data.get(36878,b"0\0")!=b"0\0" or (36878 in data and 130 not in data)):
        raise ValueError("Unknown CurveColor userdata")
    params=effect["paramList"]
    if (not isinstance(params,list) or len(params) not in (5,13,14,15)
            or any(p!={"name":"ICurveColor","fxParam":{"paramType":0}} for p in params[:-1])
            or params[-1]!={"name":"ICurveColor","fxParam":{"paramType":15,"unValue":"curve_color"}}):
        raise ValueError("Unexpected CurveColor parameter binding")
    raw=effect["curve_color"]
    if not isinstance(raw,list) or len(raw)!=6:
        raise ValueError("CurveColor needs all six authored curve records")
    channels,hashes={},{}
    for row in raw:
        if not isinstance(row,dict) or len(row)!=1:
            raise ValueError("Invalid CurveColor payload")
        key,value=next(iter(row.items()))
        if not isinstance(key,str) or not key.startswith("ICurveColor::") or key[13:] not in NAMES:
            raise ValueError("Unknown CurveColor channel")
        name=NAMES[key[13:]]
        if name in hashes:
            raise ValueError("Duplicate CurveColor channel")
        curve=_curve(name,value)
        hashes[name]=sha256(value.encode("utf-8")).hexdigest()
        if curve is not None:
            channels[name]=curve
    native=validate_hue_curves({"channels":channels})
    return {"profile":PROFILE,"payload_sha256":_digest(effect),"curve_sha256":hashes,"native":native,
            "status":"explicit-cross-hsl-candidate-editor-parity-unverified"}
