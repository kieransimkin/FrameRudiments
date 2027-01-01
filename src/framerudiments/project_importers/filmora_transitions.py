"""Explicit Filmora standard edge Dissolve comparison, not vendor parity."""
import base64
import binascii
import json
import uuid
from fractions import Fraction

from .filmora_basic import _digest

PROFILE="standard-edge-dissolve-comparison"
FIELDS={"preTransition","postTransition"}
TRANSITION_ID="2981D185-D52E-44f4-ABD5-3CE83890E32E"
RESOURCE={"id":39146,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
          "res_sub_type":0,"res_type":2,"smart_res_relative_path":"","related_slug":"",
          "name":"Dissolve","source":0,"resourceRate":-1,"user_string":{}}


def edge_dissolve_candidate(clip,profile,ticks_per_second):
    selected={key:clip[key] for key in FIELDS if key in clip}
    if not selected:
        return None
    if profile!=PROFILE:
        raise ValueError("Authored transition requires explicit comparison profile")
    start,end=clip["tlBegin"],clip["tlEnd"]
    if type(start) is not int or type(end) is not int or not 0<=start<end:
        raise ValueError("Invalid transition parent clock")
    points={start:1,end:1}
    windows={}
    receipts=[]
    for key in ("preTransition","postTransition"):
        if key not in selected:
            continue
        q=selected[key]
        pre=key=="preTransition"
        if (not isinstance(q,dict) or set(q)!={"display","id","includeTrimFrames","placeholder","placeholderStatus",
                "thisUId","tlBegin","tlEnd","type","userData","virtualTransitionId"}
                or q["id"]!=TRANSITION_ID or q["virtualTransitionId"]!=TRANSITION_ID or q["display"]!="Dissolve"
                or type(q["type"]) is not int or q["type"]!=5 or q["includeTrimFrames"] is not False
                or q["placeholder"] is not False or type(q["placeholderStatus"]) is not int or q["placeholderStatus"]!=0):
            raise ValueError("Unmapped Filmora transition identity or settings")
        try:
            uuid.UUID(q["thisUId"])
        except (TypeError,ValueError,AttributeError) as exc:
            raise ValueError("Invalid transition occurrence UUID") from exc
        a,b=q["tlBegin"],q["tlEnd"]
        if (type(a) is not int or type(b) is not int or not start<=a<b<=end
                or (a!=start if pre else b!=end)):
            raise ValueError("Centered or non-edge transition needs a two-source mapping")
        data={}
        if not isinstance(q["userData"],list) or len(q["userData"])!=4:
            raise ValueError("Unknown transition metadata")
        for row in q["userData"]:
            if (not isinstance(row,dict) or set(row)!={"key","data","size"} or type(row["key"]) is not int
                    or row["key"] not in (3,8,12,80) or row["key"] in data or type(row["size"]) is not int
                    or not 0<row["size"]<=4096 or not isinstance(row["data"],str) or len(row["data"])>8192):
                raise ValueError("Unknown transition metadata")
            try:
                value=base64.b64decode(row["data"],validate=True)
            except (ValueError,binascii.Error) as exc:
                raise ValueError("Malformed transition metadata") from exc
            if len(value)!=row["size"]:
                raise ValueError("Transition metadata size mismatch")
            data[row["key"]]=value
        if (data[3]!=b"{E7FC0AAA-D8DD-4ff2-B435-B0052E3B28F0}".ljust(64,b"\0")
                or data[8]!=(1 if pre else 2).to_bytes(4,"little") or data[80]!=b"\x01\0\0\0"
                or json.loads(data[12])!=RESOURCE):
            raise ValueError("Unmapped transition resource or direction")
        windows[key]=(a,b)
        points.update({a:0,b:1} if pre else {a:1,b:0})
        receipts.append({"field":key,"display":q["display"],"transition_id":q["id"],"timeline_ticks":[a,b],
                         "payload_sha256":_digest(q)})
    if len(windows)==2 and windows["preTransition"][1]>windows["postTransition"][0]:
        raise ValueError("Overlapping clip-edge transitions are not mapped")
    native={"clock":"clip","envelope":{"keys":[{"time":str(Fraction(t-start,ticks_per_second)),"value":str(v)} for t,v in sorted(points.items())]}}
    return {"profile":PROFILE,"native":native,"transitions":receipts,"output_parity":"unverified",
            "comparison":"linear-alpha-to-current-backdrop"}
