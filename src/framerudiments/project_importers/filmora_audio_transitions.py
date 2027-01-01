"""Observed Filmora audio edge fade identities and exact authored clocks."""
import uuid
from .filmora_basic import _digest, _userdata

FIELDS={"preTransition","postTransition"}
EDGE_PROFILE="observed-volume-fade-and-edge-transitions-v1"
IDENTITY="audio/blender/transition-fade"
MARKERS={
    b"{5529E59B-26CF-4e3b-B3A9-C65C5E08D269}".ljust(64,b"\0"),
    b"{9B5A330F-0B5F-4c8a-B27B-FAEA6B87352A}".ljust(64,b"\0"),
    b"{E9C37943-AAAA-4065-84DD-401A281FAFA2}".ljust(64,b"\0"),
    b"{DEED0A25-EF06-46bd-8029-E751BA74AE22}".ljust(64,b"\0"),
}


def validate_audio_transition(q,direction,markers):
    if (not isinstance(q,dict) or set(q)!={"display","id","includeTrimFrames","placeholder","placeholderStatus",
            "thisUId","tlBegin","tlEnd","type","userData","virtualTransitionId"}
            or q["id"]!=IDENTITY or q["virtualTransitionId"]!=IDENTITY or q["display"]!="audio fade"
            or type(q["type"]) is not int or q["type"]!=5 or q["includeTrimFrames"] is not False
            or q["placeholder"] is not False or type(q["placeholderStatus"]) is not int or q["placeholderStatus"]!=0):
        raise ValueError("Unmapped Filmora audio transition identity/settings")
    try:
        uuid.UUID(q["thisUId"])
    except (TypeError,ValueError,AttributeError) as exc:
        raise ValueError("Invalid audio transition occurrence UUID") from exc
    data=_userdata(q["userData"])
    if set(data)!={3,8} or data[3] not in markers or data[8]!=direction.to_bytes(4,"little"):
        raise ValueError("Unknown audio transition marker/direction")


def audio_edge_stages(clip,profile):
    if not FIELDS.intersection(clip):
        return []
    if profile!=EDGE_PROFILE:
        raise ValueError("Authored audio transition requires explicit edge-fade profile")
    stages=[]
    parent_a,parent_b=clip["tlBegin"],clip["tlEnd"]
    if type(parent_a) is not int or type(parent_b) is not int or not 0<=parent_a<parent_b:
        raise ValueError("Invalid parent audio transition clock")
    for field in ("preTransition","postTransition"):
        if field not in clip:
            continue
        q=clip[field]
        pre=field=="preTransition"
        validate_audio_transition(q,1 if pre else 2,MARKERS)
        a,b=q["tlBegin"],q["tlEnd"]
        if (type(a) is not int or type(b) is not int or not parent_a<=a<b<=parent_b
                or (a!=parent_a if pre else b!=parent_b)):
            raise ValueError("Centered audio transition requires two validated source inputs")
        stages.append({"effect":"transition-fade","controls":{"field":field,"timeline_ticks":[a,b],
                       "payload_sha256":_digest(q)}})
    if len(stages)==2 and stages[0]["controls"]["timeline_ticks"][1]>stages[1]["controls"]["timeline_ticks"][0]:
        raise ValueError("Overlapping authored audio edge transitions need an explicit composed curve")
    return stages


def muted_centered_audio_candidate(clip,profile,programme_end):
    """Record a silent root-track transition without claiming rendered PCM.

    Caller must already have established the track's exact authored mute
    and explicit omission; this function validates only the declaration.
    """
    q=clip.get("postTransition")
    cut=clip["tlEnd"]
    if not isinstance(q,dict) or not (type(q.get("tlBegin")) is int and type(q.get("tlEnd")) is int
            and q["tlBegin"]<cut<q["tlEnd"]):
        return None
    if profile!=EDGE_PROFILE:
        raise ValueError("Muted centered transition requires explicit audio transition profile")
    markers={b"{5529E59B-26CF-4e3b-B3A9-C65C5E08D269}".ljust(64,b"\0"),
             b"{0F04F837-7429-4499-81D4-F8617A929E7B}".ljust(64,b"\0")}
    validate_audio_transition(q,3,markers)
    a,b=q["tlBegin"],q["tlEnd"]
    if (type(programme_end) is not int or not 0<=clip["tlBegin"]<=a<cut<b<=programme_end or abs(a+b-2*cut)>1):
        raise ValueError("Muted centered audio transition bounds differ from authored cut/programme")
    pre=clip.get("preTransition")
    if pre is not None and (not isinstance(pre,dict) or type(pre.get("tlEnd")) is not int or pre["tlEnd"]>a):
        raise ValueError("Overlapping muted audio transition declarations")
    return {"policy":"explicit-muted-centered-transition-omission","field":"postTransition",
            "timeline_ticks":[a,b],"cut_ticks":cut,"payload_sha256":_digest(q),"source_opened":False,
            "source_handles_verified":False,"output_parity":"unverified","audio_rendered":False}
