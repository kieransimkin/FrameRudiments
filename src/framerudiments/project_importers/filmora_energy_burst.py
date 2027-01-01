"""Exact installed template identity mapped to native clip-effect DAG phases."""
from copy import deepcopy
from hashlib import sha256
import json
import uuid

from ..compound_transition import CompoundTransition
from ..io import parse_json
from .filmora_effects import effect_candidate, REACTIVE_PROFILE

RAW_SHA="24ece5059cb55d20d806f801f34ab4a9d8c5db587a306166fcae94b92a8d4006"


def is_energy_burst(q):
    raw=q.get("timeline_json_") if isinstance(q,dict) else None
    return isinstance(raw,str) and len(raw)<=65536 and sha256(raw.encode()).hexdigest()==RAW_SHA


def energy_burst_candidate(q,direction,assets):
    from .filmora_transitions import _resource,validate_transition_resource
    if not is_energy_burst(q) or q.get("id")!="" or q.get("display")!="" or direction!=2:
        raise ValueError("Unknown Energy Burst template or edge direction")
    if type(q.get("timelineId")) is not int or not 0<q["timelineId"]<=1_000_000:
        raise ValueError("Invalid Energy Burst occurrence timeline")
    virtual=q.get("virtualTransitionId")
    try:
        uuid.UUID(virtual)
    except (ValueError,TypeError,AttributeError) as exc:
        raise ValueError("Invalid Energy Burst occurrence identity") from exc
    standard={k:v for k,v in q.items() if k not in ("timelineId","timeline_json_")}
    standard["id"]=virtual
    validate_transition_resource(standard,direction,virtual,"",
        _resource(58933762,"Energy_Burst_Conversion_Transition_03",sale=1,source=1,rate=6,sub=203),
        {b"{C09628E2-4216-435d-A236-03A8994C7334}"})
    doc=parse_json(q["timeline_json_"])
    clips=[t["clipList"][0] for t in doc["timelineInfos"][0]["trackInfos"]]
    # This exact fingerprint represents the authored three-track template.
    # Choose topmost active branch (last track) until the authored cut, then
    # the incoming branch. The physical editor shader/layer order is unverified.
    right,left,left_fx=clips
    if [(c["transSide"],c["tlBegin"],c["tlEnd"]) for c in clips]!=[(2,5200000,20000000),(1,0,10000000),(1,5200000,10000000)]:
        raise ValueError("Energy Burst template phase clocks differ")
    evidence=[]
    def stages(clip):
        out=[]
        for source in clip["effectChainList"][1]["effectList"]:
            effect=deepcopy(source)
            # The fingerprinted legacy embedded records predate these two
            # ordinary project flags. Supply their explicit neutral defaults
            # only here, never for unidentified project effects.
            effect.setdefault("placeholder",False)
            effect.setdefault("placeholderStatus",0)
            # Exact embedded V2 uses the same numeric Hermite fields as
            # validated V3 optical curves; keep original payload hashes.
            for row in effect.get("paramMapList",[]):
                raw=row["keyFrame"]["parameter"]
                meta=parse_json(raw)
                if meta.get("Version")!=2:
                    raise ValueError("Unknown embedded optical curve version")
                evidence.append(sha256(raw.encode()).hexdigest())
                meta["Version"]=3
                row["keyFrame"]["parameter"]=json.dumps(meta,separators=(",",":"))
            candidate=effect_candidate(effect,(1920,1080),profile=REACTIVE_PROFILE,assets=assets)
            out.append(candidate["native"])
        return out
    recipe={"duration":"2","phases":[
        {"side":"from","begin":"0","end":"13/25","clip_begin":"0","clip_end":"1","stages":stages(left)},
        {"side":"from","begin":"13/25","end":"1","clip_begin":"13/25","clip_end":"1","stages":stages(left_fx)},
        {"side":"to","begin":"1","end":"2","clip_begin":"13/25","clip_end":"2","stages":stages(right)}]}
    CompoundTransition(recipe,(1920,1080))
    return {"compound_recipe":recipe,"embedded_curve_sha256":evidence}
