"""Publish native-stage progress from the renderer's verified receipt vector.

The actual receipt validator stays the owner of verification. This module
never scans render directories, replays stages, makes previews, or promotes
a tile/field. It transports explicitly supplied native measurement evidence
through the established FrameRudiments producer socket.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from pathlib import Path
import re

from .io import read_json

log = logging.getLogger(__name__)
SCHEMA = "framerudiments.verified-stage-progress.v1"
_STAGES = {"structure-native", "detail-native", "field-assembly", "field-review"}
_STATES = {"running":0,"completed":1,"failed":2,"cancelled":3}
_SHA = re.compile(r"[0-9a-f]{64}")


def event_from_verified_stage(snapshot):
    """Create a stable, monotonic CUE from a verified contiguous receipt vector.

    A completed native tile stage is not a completed layer; only the explicit
    field-review stage may announce acceptance. Caller must validate each
    native receipt/field artifact and its exact identity before composition.
    """
    fields={"schema","plan_sha256","attempt_sha256","stage","subject","maximum","receipt_vector","state"}
    if not isinstance(snapshot,dict) or set(snapshot)!=fields or snapshot.get("schema")!=SCHEMA:
        raise ValueError("Invalid verified stage snapshot")
    plan,attempt,stage,subject=(snapshot[k] for k in ("plan_sha256","attempt_sha256","stage","subject"))
    maximum,vector,state=(snapshot[k] for k in ("maximum","receipt_vector","state"))
    if (not isinstance(plan,str) or not _SHA.fullmatch(plan)
            or not isinstance(attempt,str) or not _SHA.fullmatch(attempt)
            or not isinstance(stage,str) or stage not in _STAGES
            or not isinstance(subject,str) or not 1<=len(subject)<=160
            or any(ord(c)<32 for c in subject)
            or type(maximum) is not int or not 1<=maximum<=100_000
            or not isinstance(vector,list) or len(vector)>maximum
            or any(not isinstance(x,str) or not _SHA.fullmatch(x) for x in vector)
            or len(set(vector))!=len(vector)
            or not isinstance(state,str) or state not in _STATES):
        raise ValueError("Invalid native stage identity or verified receipt vector")
    count=len(vector)
    if (state=="completed" and count!=maximum) or (stage=="field-review" and maximum!=1):
        raise ValueError("Completion requires all exact verified stage receipts")
    identifier=hashlib.sha256((plan+":"+stage+":"+attempt).encode()).hexdigest()[:32]
    vector_sha=hashlib.sha256((json.dumps(vector,separators=(",",":"))+"\n").encode()).hexdigest()
    stage_name={"structure-native":"Structure tiles","detail-native":"Detail tiles",
                "field-assembly":"Assembled fields","field-review":"Accepted fields"}[stage]
    suffix="; layer review follows" if state=="completed" and stage!="field-review" else ""
    return {"producer":"FrameRudiments","kind":"render.stage.progress","subject":subject,
            "summary":f"{stage_name}: {count}/{maximum} verified ({state}){suffix}",
            "evidence":"measurement",
            "details":{"plan_sha256":plan,"attempt_sha256":attempt,"stage":stage,"receipt_vector_sha256":vector_sha},
            "progress":{"update_id":identifier,"revision":count*4+_STATES[state],
                        "state":state,"value":count,"maximum":maximum}}


def publish_verified_stage(snapshot, *, moves=None, cues=None, flush=False):
    """Report the verified snapshot. Queue/drain is not a tray receipt ACK.

    Call at real stage start, verified checkpoints, or terminal completion.
    Use true field acceptance only when the authoritative review is accepted.
    Transport failures must not interrupt or replay native inference.
    """
    event=event_from_verified_stage(snapshot)
    try:
        if moves is None or cues is None:
            from danceflow_vibeflow import moves,cues
        if moves.ensure_service(producer=event["producer"]) is None:
            return {"event":event,"queued":False,"drained":False}
        queued=bool(cues.publish_cue(**event))
        drained=bool(cues.flush_cues(timeout=12)) if queued and flush else False
        return {"event":event,"queued":queued,"drained":drained}
    except Exception as exc:
        log.warning("Native stage progress transport unavailable (%s); render retained",type(exc).__name__)
        return {"event":event,"queued":False,"drained":False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot",type=Path,help="Authoritative verified native-stage snapshot JSON")
    parser.add_argument("--publish",action="store_true",help="Send the measured current snapshot to local VibeFlow")
    parser.add_argument("--flush",action="store_true",help="Wait for producer queue drain (not tray ACK)")
    args=parser.parse_args(argv)
    if args.snapshot.stat().st_size>8*1024**2:
        raise ValueError("Native stage snapshot exceeds bounded receipt-vector size")
    snapshot=read_json(args.snapshot)
    result=publish_verified_stage(snapshot,flush=args.flush) if args.publish else {"event":event_from_verified_stage(snapshot)}
    print(json.dumps(result,sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
