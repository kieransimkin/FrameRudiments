import hashlib
from types import SimpleNamespace

import pytest

from framerudiments.native_stage_progress import SCHEMA,event_from_verified_stage,publish_verified_stage


def digest(v):
    return hashlib.sha256(str(v).encode()).hexdigest()


def snapshot(n=0, stage="detail-native", state="running", maximum=3, attempt=1):
    return {"schema":SCHEMA,"plan_sha256":digest("plan"),"attempt_sha256":digest(attempt),
            "stage":stage,"subject":"Registered overscan depth 7","maximum":maximum,
            "receipt_vector":[digest(x) for x in range(n)],"state":state}


def test_native_verified_progress_stable_revision_and_separate_attempts():
    a=event_from_verified_stage(snapshot(0))
    b=event_from_verified_stage(snapshot(2))
    c=event_from_verified_stage(snapshot(3,state="completed"))
    assert a["progress"]["update_id"]==b["progress"]["update_id"]==c["progress"]["update_id"]
    assert a["progress"]["revision"]<b["progress"]["revision"]<c["progress"]["revision"]
    assert c["progress"]["value"]==3 and c["progress"]["maximum"]==3
    assert "layer review follows" in c["summary"]
    assert event_from_verified_stage(snapshot(2,attempt=2))["progress"]["update_id"]!=a["progress"]["update_id"]
    field=event_from_verified_stage(snapshot(1,"field-review","completed",1))
    assert field["progress"]["update_id"]!=a["progress"]["update_id"]
    assert "Accepted fields" in field["summary"] and "review follows" not in field["summary"]


@pytest.mark.parametrize("spec",[
    snapshot(1,state="completed"),snapshot(4),
    {**snapshot(2),"receipt_vector":[digest(1)]*2},
    {**snapshot(1),"receipt_vector":["not-a-hash"]},
    snapshot(1,"field-review","completed",3),
    {**snapshot(1),"stage":"something-unknown"},
])
def test_native_verified_stage_rejects_unverified_completion(spec):
    with pytest.raises(ValueError):
        event_from_verified_stage(spec)


def test_transport_uses_real_existing_producer_and_reports_queue_only():
    seen=[]
    moves=SimpleNamespace(ensure_service=lambda **kw:seen.append(("service",kw)) or object())
    cues=SimpleNamespace(publish_cue=lambda **kw:seen.append(("cue",kw)) or True,
                         flush_cues=lambda **kw:seen.append(("flush",kw)) or True)
    result=publish_verified_stage(snapshot(1),moves=moves,cues=cues,flush=True)
    assert result["queued"] and result["drained"]
    assert seen[0]==("service",{"producer":"FrameRudiments"})
    assert seen[1][1]["progress"]["value"]==1
    assert "acknowledged" not in result
    def fail(**kw):
        raise RuntimeError("test transport unavailable")
    cues.publish_cue=fail
    assert not publish_verified_stage(snapshot(2),moves=moves,cues=cues)["queued"]
