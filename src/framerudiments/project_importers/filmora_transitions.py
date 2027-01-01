"""Explicit Filmora standard edge Dissolve comparison, not vendor parity."""
import base64
import binascii
import json
import uuid
from fractions import Fraction

from .filmora_basic import _digest

PROFILE="standard-edge-dissolve-comparison"
CENTERED_PROFILE="standard-dissolve-hold-trim-comparison"
PROFILES=(PROFILE,CENTERED_PROFILE)
FIELDS={"preTransition","postTransition"}
TRANSITION_ID="2981D185-D52E-44f4-ABD5-3CE83890E32E"
RESOURCE={"id":39146,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
          "res_sub_type":0,"res_type":2,"smart_res_relative_path":"","related_slug":"",
          "name":"Dissolve","source":0,"resourceRate":-1,"user_string":{}}


def validate_standard_dissolve(q,direction):
    known_guids={b"{E7FC0AAA-D8DD-4ff2-B435-B0052E3B28F0}"}
    if direction==3:
        known_guids.update({b"{8C8BB7B0-CD50-49c6-ADE2-2E6F73E3F493}",b"{544708E1-2937-4e06-8B2A-2A56BE383860}",b"{83D96EDE-D951-4f75-9D14-F572638E17B3}"})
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
    if (data[3] not in {v.ljust(64,b"\0") for v in known_guids}
            or data[8]!=direction.to_bytes(4,"little") or data[80]!=b"\x01\0\0\0"
            or json.loads(data[12])!=RESOURCE):
        raise ValueError("Unmapped transition resource or direction")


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
        validate_standard_dissolve(q,1 if pre else 2)
        a,b=q["tlBegin"],q["tlEnd"]
        if (type(a) is not int or type(b) is not int or not start<=a<b<=end
                or (a!=start if pre else b!=end)):
            raise ValueError("Centered or non-edge transition needs a two-source mapping")
        windows[key]=(a,b)
        points.update({a:0,b:1} if pre else {a:1,b:0})
        receipts.append({"field":key,"display":q["display"],"transition_id":q["id"],"timeline_ticks":[a,b],
                         "payload_sha256":_digest(q)})
    if len(windows)==2 and windows["preTransition"][1]>windows["postTransition"][0]:
        raise ValueError("Overlapping clip-edge transitions are not mapped")
    native={"clock":"clip","envelope":{"keys":[{"time":str(Fraction(t-start,ticks_per_second)),"value":str(v)} for t,v in sorted(points.items())]}}
    return {"profile":PROFILE,"native":native,"transitions":receipts,"output_parity":"unverified",
            "comparison":"linear-alpha-to-current-backdrop"}


def transition_candidate(clip,profile,ticks_per_second):
    if profile!=CENTERED_PROFILE:
        return edge_dissolve_candidate(clip,profile,ticks_per_second)
    q=clip.get("postTransition")
    cut=clip["tlEnd"]
    if not isinstance(q,dict) or not (type(q.get("tlBegin")) is int and type(q.get("tlEnd")) is int
            and q["tlBegin"]<cut<q["tlEnd"]):
        return edge_dissolve_candidate(clip,PROFILE,ticks_per_second)
    validate_standard_dissolve(q,3)
    a,b=q["tlBegin"],q["tlEnd"]
    if a<clip["tlBegin"] or abs(a+b-2*cut)>1:
        raise ValueError("Centered dissolve is not at the exact authored cut")
    rest={k:v for k,v in clip.items() if k!="postTransition"}
    edge=edge_dissolve_candidate(rest,PROFILE,ticks_per_second)
    if edge is not None and rest["preTransition"]["tlEnd"]>a:
        raise ValueError("Overlapping edge and centered dissolves are unsupported")
    return {"profile":CENTERED_PROFILE,"native":edge["native"] if edge else None,"edge":edge,
            "centered":{"begin_ticks":a,"end_ticks":b,"cut_ticks":cut,"payload_sha256":_digest(q)},
            "comparison":"premultiplied-linear-dissolve-hold-inward-trim-endpoints","output_parity":"unverified"}


def group_centered_dissolves(rows,candidates,canvas,ticks):
    """Collapse each connected same-track dissolve chain into one native group."""
    groups=[]
    receipts=[]
    for track in sorted({row[2] for row in rows}):
        track_rows=sorted((r for r in rows if r[2]==track),key=lambda r:(r[0],r[3]))
        i=0
        while i<len(track_rows):
            chain=[track_rows[i]]
            declarations=[]
            while True:
                first=chain[-1]
                candidate=candidates.get((track,first[3])) or {}
                q=candidate.get("centered")
                if q is None:
                    break
                j=i+len(chain)
                if j>=len(track_rows):
                    raise ValueError("Centered dissolve has no adjacent incoming clip")
                second=track_rows[j]
                if not (first[1]==second[0]==q["cut_ticks"] and first[0]<=q["begin_ticks"]<first[1]<q["end_ticks"]<=second[1]):
                    raise ValueError("Centered dissolve bounds do not match the adjacent clip pair")
                if any(r[4].get("type") not in ("image-clip","video-clip") or r[4].get("blend_mode","normal")!="normal" for r in (first,second)):
                    raise ValueError("Centered dissolve needs two normal source-backed clips")
                incoming=candidates.get((track,second[3])) or {}
                if incoming.get("native") is not None:
                    raise ValueError("Incoming clip has another authored edge effect; composition unverified")
                if declarations and q["begin_ticks"]<declarations[-1]["end_ticks"]:
                    raise ValueError("Centered dissolve windows overlap")
                declarations.append({"from":f"source-{first[3]}","to":f"source-{second[3]}",
                    "begin_ticks":q["begin_ticks"],"end_ticks":q["end_ticks"],"outside_trim":"hold-inward-endpoint"})
                chain.append(second)
            if not declarations:
                groups.append(chain[0])
            else:
                begin,end=chain[0][0],chain[-1][1]
                layer={"type":"timeline-group","ticks_per_second":ticks,"timeline_start":begin,"timeline_end":end,
                    "source_in":begin,"source_out":end,"source_duration_ticks":end,"source_size":list(canvas),
                    "geometry":{"fit":"exact"},"layers":[{"id":f"source-{r[3]}",**r[4]} for r in chain],
                    "source_dissolves":declarations}
                groups.append((begin,end,track,chain[0][3],layer))
                receipts.append({"track_index":track,"clip_indices":[r[3] for r in chain],"source_dissolves":declarations})
            i+=len(chain)
    return groups,receipts
