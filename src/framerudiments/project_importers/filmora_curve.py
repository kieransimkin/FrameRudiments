"""Exact observed Filmora interpolation-1 parameter curve decoding."""
from decimal import Decimal
from hashlib import sha256
import json
import re

from ..io import parse_json
from ..keyframes import exact_rational


def number_token(raw, label):
    if type(raw) is not int and not isinstance(raw, Decimal) and type(raw) is not float:
        raise ValueError(f"Invalid numeric Filmora {label}")
    return exact_rational(str(raw), label)


def parameter_curve(row, name, *, factor, shift):
    if (not isinstance(row, dict) or set(row) != {"key", "name", "keyFrame"}
            or row["name"] != name or type(row["key"]) is not int or row["key"] != 3
            or not isinstance(row["keyFrame"], dict) or set(row["keyFrame"]) != {"parameter"}):
        raise ValueError("Unknown Filmora parameter curve mapping")
    raw = row["keyFrame"]["parameter"]
    if not isinstance(raw, str) or not 1 <= len(raw) <= 65536:
        raise ValueError("Invalid Filmora parameter curve parameter")
    parse_json(raw)  # Strict duplicate/nonfinite validation.
    data = json.loads(raw, parse_float=Decimal)
    if (not isinstance(data, dict) or set(data) != {"Version", "ParameterType", "keyframeSets", "MD5"}
            or type(data["Version"]) is not int or data["Version"] != 3
            or type(data["ParameterType"]) is not int or data["ParameterType"] != 0
            or not isinstance(data["MD5"], str) or not re.fullmatch(r"[0-9A-Fa-f]{32}", data["MD5"])):
        raise ValueError("Unknown Filmora parameter curve schema")
    keys = data["keyframeSets"]
    if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
        raise ValueError("Filmora parameter curve key count exceeds native bounds")
    result = []
    for i, key in enumerate(keys):
        required = {"_time", "_value", "Interpolation"}
        if i:
            required.add("_leftDerivative")
        if i + 1 < len(keys):
            required.add("_rightDerivative")
        if (not isinstance(key, dict) or set(key) != required
                or type(key["Interpolation"]) is not int or key["Interpolation"] != 1):
            raise ValueError("Unknown Filmora parameter interpolation or endpoint tangents")
        item = {"time": str(number_token(key["_time"], "key time")),
                "value": str(number_token(key["_value"], "key value") * factor + shift)}
        if i + 1 < len(keys):
            item.update(ease="hermite", out_tangent=str(number_token(key["_rightDerivative"], "out tangent") * factor))
        if i:
            item["in_tangent"] = str(number_token(key["_leftDerivative"], "in tangent") * factor)
        result.append(item)
    return {"keys": result}, sha256(raw.encode("utf-8")).hexdigest()



def optical_parameter_curve(row,name,*,factor,kind):
    """Observed V3 optical float/int Hermite; omitted paired flat tangents only."""
    if (not isinstance(row,dict) or set(row)!={"key","name","keyFrame"} or row["name"]!=name
            or type(row["key"]) is not int or row["key"]!=kind or kind not in (3,5)
            or not isinstance(row["keyFrame"],dict) or set(row["keyFrame"])!={"parameter"}):
        raise ValueError("Unknown optical curve binding")
    raw=row["keyFrame"]["parameter"]
    if not isinstance(raw,str) or not 1<=len(raw)<=65536:
        raise ValueError("Invalid optical curve payload")
    parse_json(raw)
    d=json.loads(raw,parse_float=Decimal)
    fields={"Version","ParameterType","keyframeSets","MD5"}
    if kind==5:
        fields|={"_minVal","_maxVal","_baseRatio"}
    if (not isinstance(d,dict) or set(d)!=fields or type(d["Version"]) is not int or d["Version"]!=3
            or type(d["ParameterType"]) is not int or d["ParameterType"]!=(1 if kind==5 else 0)
            or not isinstance(d["MD5"],str) or not re.fullmatch(r"[0-9A-Fa-f]{32}",d["MD5"])):
        raise ValueError("Unknown optical curve schema")
    if kind==5 and any(number_token(d[k],k)!=v for k,v in (("_minVal",-100),("_maxVal",100),("_baseRatio",1))):
        raise ValueError("Unknown optical integer curve bounds")
    keys=d["keyframeSets"]
    if not isinstance(keys,list) or not 1<=len(keys)<=128:
        raise ValueError("Optical curve key count exceeds native bounds")
    result=[]
    for i,key in enumerate(keys):
        required={"_time","_value","Interpolation"}
        optional=({"_leftDerivative"} if i else set())|({"_rightDerivative"} if i+1<len(keys) else set())
        if (not isinstance(key,dict) or not required<=set(key)<=required|optional
                or type(key["Interpolation"]) is not int or key["Interpolation"]!=1
                or (kind==5 and type(key["_value"]) is not int)):
            raise ValueError("Unknown optical curve interpolation or endpoint tangent")
        item={"time":str(number_token(key["_time"],"key time")),
              "value":str(number_token(key["_value"],"key value")*factor)}
        if i+1<len(keys):
            following=keys[i+1]
            if not isinstance(following,dict):
                raise ValueError("Invalid optical key")
            outgoing="_rightDerivative" in key
            incoming="_leftDerivative" in following
            if outgoing and incoming:
                item.update(ease="hermite",out_tangent=str(number_token(key["_rightDerivative"],"out tangent")*factor))
            elif outgoing or incoming or key["_value"]!=following.get("_value"):
                raise ValueError("Missing optical tangent on non-flat segment")
        if "_leftDerivative" in key:
            item["in_tangent"]=str(number_token(key["_leftDerivative"],"in tangent")*factor)
        result.append(item)
    return {"keys":result},sha256(raw.encode("utf-8")).hexdigest()


def radial_endpoint_comparison(row):
    """Exact observed radial template, with explicitly linear endpoint comparison.

    Token 15's vendor semantics are unknown. Do not generalize this to other
    properties or declare its tangents equivalent to ordinary Hermite tangents.
    """
    if (not isinstance(row,dict) or set(row)!={"key","name","keyFrame"} or row["name"]!="BlurIntension"
            or type(row["key"]) is not int or row["key"]!=5 or not isinstance(row["keyFrame"],dict)
            or set(row["keyFrame"])!={"parameter"}):
        raise ValueError("Unknown radial endpoint curve binding")
    raw=row["keyFrame"]["parameter"]
    if not isinstance(raw,str) or not 1<=len(raw)<=65536:
        raise ValueError("Invalid radial endpoint curve payload")
    parse_json(raw)
    data=json.loads(raw,parse_float=Decimal)
    if (not isinstance(data,dict) or set(data)!={"Version","ParameterType","keyframeSets","MD5","_minVal","_maxVal","_baseRatio"}
            or type(data["Version"]) is not int or data["Version"]!=3
            or type(data["ParameterType"]) is not int or data["ParameterType"]!=1
            or not isinstance(data["MD5"],str) or not re.fullmatch(r"[0-9A-Fa-f]{32}",data["MD5"])
            or any(number_token(data[k],k)!=v for k,v in (("_minVal",-100),("_maxVal",100),("_baseRatio",1)))):
        raise ValueError("Unknown radial endpoint curve schema")
    keys=data["keyframeSets"]
    if not isinstance(keys,list) or len(keys)!=3:
        raise ValueError("Unknown radial endpoint template")
    result=[]
    for i,(key,expected_value,token) in enumerate(zip(keys,(50,10,1),(15,1,15))):
        fields={"_time","_value","Interpolation"}
        slopes={"_leftDerivative","_rightDerivative"}
        if (not isinstance(key,dict) or type(key.get("_value")) is not int or key["_value"]!=expected_value
                or type(key.get("Interpolation")) is not int or key["Interpolation"]!=token
                or (set(key)!=fields|slopes if i!=1 else set(key) not in (fields,fields|slopes))):
            raise ValueError("Unknown radial endpoint template")
        if i!=1 and any(number_token(key[k],k)!=Decimal(".5") for k in slopes):
            raise ValueError("Unknown radial endpoint handle values")
        if i==1 and slopes<=set(key) and (number_token(key["_leftDerivative"],"left")!=-100
                                         or number_token(key["_rightDerivative"],"right")!=-75):
            raise ValueError("Unknown radial middle handle values")
        result.append({"time":str(number_token(key["_time"],"time")),"value":str(Decimal(expected_value)/100),"ease":"linear"})
    return {"keys":result},sha256(raw.encode("utf-8")).hexdigest()
