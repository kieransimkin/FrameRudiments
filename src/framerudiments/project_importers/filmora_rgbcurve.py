"""Filmora normalized RGBY Bezier payload candidate, separate from CurveColor."""
from decimal import Decimal
import json
import re

from ..io import parse_json
from ..tone_curves import tone_fraction, validate_tone_curves
from .filmora_basic import GUID, _digest, _guid, _userdata

RGB_ID = "0FDB786D-A9A9-4ED7-9964-AC6954FB441A"
PROFILE = "rgby-bezier-luma"
PREFIX = {"r":"red","g":"green","b":"blue","y":"luma"}
SUFFIX = {"Knots":"knots","Knot_First_Controls":"first_controls","Knot_Second_Controls":"second_controls"}
PARAMS = {p+s:(channel,part) for p,channel in PREFIX.items() for s,part in SUFFIX.items()}


def rgb_curve_candidate(effect):
    allowed = {"display","id","type","thisUId","placeholder","placeholderStatus",
               "paramList","paramMapList","userData"}
    if (not isinstance(effect,dict) or set(effect)-allowed or effect.get("id")!=RGB_ID
            or effect.get("display")!="rgbcurve" or type(effect.get("type")) is not int or effect["type"]!=3
            or effect.get("placeholder") is not False or type(effect.get("placeholderStatus")) is not int
            or effect["placeholderStatus"]!=0 or not isinstance(effect.get("thisUId"),str)
            or not re.fullmatch(GUID,effect["thisUId"]) or effect.get("paramMapList",[])!=[]):
        raise ValueError("Unknown or animated Filmora RGB curve metadata")
    data = _userdata(effect.get("userData"))
    if (not {3,7} <= set(data) <= {3,7,130,36878} or not _guid(data[3],True)
            or data[7]!=b"\x01" or data.get(130,b"{}")!=b"{}"
            or data.get(36878,b"0\0")!=b"0\0" or (36878 in data and 130 not in data)):
        raise ValueError("Unknown Filmora RGB curve userdata")
    rows = effect.get("paramList")
    if not isinstance(rows,list) or len(rows)!=len(PARAMS):
        raise ValueError("Filmora RGB curve needs all twelve paired arrays")
    channels,seen = {},set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"name","fxParam"}:
            raise ValueError("Invalid Filmora RGB curve parameter")
        name, data = row["name"],row["fxParam"]
        if (not isinstance(name,str) or name not in PARAMS or name in seen
                or not isinstance(data,dict) or set(data)!={"paramType","unValue"}
                or type(data["paramType"]) is not int or data["paramType"]!=6):
            raise ValueError("Unknown or duplicate Filmora RGB curve parameter")
        seen.add(name)
        raw=data["unValue"]
        if not isinstance(raw,str) or not 1<=len(raw)<=65536:
            raise ValueError("Invalid Filmora RGB curve list")
        parse_json(raw)
        points=json.loads(raw,parse_float=Decimal)
        if not isinstance(points,list) or not 1<=len(points)<=128:
            raise ValueError("Invalid Filmora RGB curve point count")
        parsed=[]
        for p in points:
            if not isinstance(p,dict) or set(p)!={"_time","_value"}:
                raise ValueError("Unexpected Filmora RGB curve point")
            if any(type(v) is not int and not isinstance(v,Decimal) for v in p.values()):
                raise ValueError("Filmora RGB curve coordinate must be a decimal number")
            parsed.append([str(tone_fraction(str(p["_time"]),"input")),
                           str(tone_fraction(str(p["_value"]),"output"))])
        channel,part=PARAMS[name]
        channels.setdefault(channel,{})[part]=parsed
    native=validate_tone_curves({"channels":channels})
    return {"profile":PROFILE,"payload_sha256":_digest(effect),"native":native,
            "status":"explicit-rgby-bezier-candidate-editor-parity-unverified"}
