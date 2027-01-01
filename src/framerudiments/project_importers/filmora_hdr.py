"""Observed Filmora HDRColor schema to an explicit SDR zone-grade candidate."""
import re

from ..io import parse_json, number
from ..zone_grade import validate_zone_grade
from .filmora_basic import GUID, _digest, _guid, _userdata

PROFILE = "sdr-log-luminance-zones"
HDR_ID = "video/effect/hdrcolor"
PRIMARY = {"temperature":0,"tint":0,"hue":0,"contrast":1,"pivot":0,"midtoneDetail":0,"blackOffset":0}
DEFAULT_THRESHOLDS = (-4,-1.5,1,-1,1.5,4)
DEFAULT_DIRECTIONS = (0,0,0,1,1,1)
WHEEL = {"exposure":"exposure","saturation":"saturation","colorAngle":"angle","colorStrength":"strength"}


def hdr_candidate(effect):
    required={"id","display","type","placeholder","placeholderStatus","thisUId","userData","hdr_color"}
    if (not isinstance(effect,dict) or not required<=set(effect)<=required|{"enable"}
            or effect["id"]!=HDR_ID or effect["display"]!="HDRColor"
            or type(effect["type"]) is not int or effect["type"]!=3
            or effect["placeholder"] is not False or type(effect["placeholderStatus"]) is not int
            or effect["placeholderStatus"]!=0 or not isinstance(effect["thisUId"],str)
            or not re.fullmatch(GUID,effect["thisUId"]) or type(effect.get("enable",True)) is not bool):
        raise ValueError("Unknown HDRColor effect metadata")
    data=_userdata(effect["userData"])
    if (not {3,7}<=set(data)<={3,7,130,36878} or not _guid(data[3],True)
            or data[7]!=b"\x01" or data.get(130,b"{}")!=b"{}"
            or data.get(36878,b"0\0")!=b"0\0" or (36878 in data and 130 not in data)):
        raise ValueError("Unknown HDRColor userdata")
    payload=effect["hdr_color"]
    if not isinstance(payload,str) or not 1<len(payload)<=65536 or not payload.endswith("\0") or "\0" in payload[:-1]:
        raise ValueError("HDRColor requires observed NUL-terminated JSON")
    decoded=parse_json(payload[:-1])
    if not isinstance(decoded,dict) or set(decoded)!={"primaryColorAdjust","globalColorWheel","zoneGraph"}:
        raise ValueError("Unknown HDRColor schema")
    primary=decoded["primaryColorAdjust"]
    if (not isinstance(primary,dict) or set(primary)!=set(PRIMARY)
            or any(number(primary[k],k)!=v for k,v in PRIMARY.items())):
        raise ValueError("Non-neutral HDR primary adjustments are not mapped")
    glob=decoded["globalColorWheel"]
    if not isinstance(glob,dict) or set(glob)!=set(WHEEL):
        raise ValueError("Unknown HDR global wheel")
    records=decoded["zoneGraph"]
    if not isinstance(records,list) or len(records)!=6:
        raise ValueError("HDRColor requires six ordered zone records")
    zones=[]
    schema=set(WHEEL)|{"zoneId","defaultLumUpperLimit","defaultCurveDirection","doShow",
                         "lumLow","lumHigh","lumUpperLimit","falloff","curveDirection"}
    for i,z in enumerate(records):
        if (not isinstance(z,dict) or set(z)!=schema or type(z["zoneId"]) is not int or z["zoneId"]!=i
                or number(z["defaultLumUpperLimit"],"default threshold")!=DEFAULT_THRESHOLDS[i]
                or type(z["defaultCurveDirection"]) is not int or z["defaultCurveDirection"]!=DEFAULT_DIRECTIONS[i]
                or z["doShow"] is not False or type(z["curveDirection"]) is not int
                or z["curveDirection"] not in (0,1)):
            raise ValueError("Unknown HDRColor zone schema or metadata")
        zones.append({"low":z["lumLow"],"high":z["lumHigh"],"threshold":z["lumUpperLimit"],
                      "falloff":z["falloff"],"direction":"below" if z["curveDirection"]==0 else "above",
                      **{native:z[old] for old,native in WHEEL.items()}})
    native=validate_zone_grade({"global":{new:glob[old] for old,new in WHEEL.items()},"zones":zones})
    if not effect.get("enable",True):
        native={}
    return {"profile":PROFILE,"payload_sha256":_digest(effect),"native":native,
            "status":"explicit-sdr-zone-candidate-editor-parity-unverified","enabled":effect.get("enable",True)}
