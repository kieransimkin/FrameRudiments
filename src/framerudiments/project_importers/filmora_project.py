"""Observed root, timeline, track and audio-default candidate profiles.

These map narrowly validated metadata, not opaque render settings or a
general Filmora compatibility guarantee.
"""
from fractions import Fraction
import re

from ..io import parse_json
from .filmora_basic import GUID, _digest, _guid, _userdata

ROOT_BASE = {"timelineInfos", "resources"}
ROOT_PROFILE = ROOT_BASE | {"currentTimelineId", "productName", "projectName", "projectVersion",
                            "serialNumber", "serializationVersion"}
TIMELINE_BASE = {"timelineId", "type", "trackInfos"}
TIMELINE_PROFILE = TIMELINE_BASE | {"aspectRatioX", "aspectRatioY", "audioBusInfos", "channels", "format",
                                   "frameRate", "hdrMode", "hdrMode_force_16bit", "resolutionHeight",
                                   "resolutionWidth", "sampleRate", "userData"}
TRACK_BASE = {"trackType", "trackTag", "clipList"}
AUDIO_METADATA_FIELDS = {"placeholder", "placeholderStatus", "denoiseV3Strength", "audio_cloud_algorithm",
                         "audioDuckingframe", "volumeKeyframe", "userData", "speed", "preTransition", "postTransition"}
AUDIO_EFFECTS = ("clip_volume", "change_channel", "volume", "ducking", "fade", "equalizer")


def _int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _text(value, maximum=1024):
    return isinstance(value, str) and len(value) <= maximum and chr(0) not in value


def _uid(value):
    return isinstance(value, str) and bool(re.fullmatch(GUID, value))


def _label(raw, *, terminated=False):
    if terminated and raw.endswith(b"\0"):
        raw = raw[:-1]
    if len(raw) > 1024 or b"\0" in raw:
        return False
    try:
        return _text(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return False


def root_candidate(document, timeline_ids):
    if set(document) <= ROOT_BASE:
        return {"profile": "minimal-root"}
    if (set(document) != ROOT_PROFILE or document["productName"] != "Filmora"
            or document["projectVersion"] != "6, 11, 101, 21" or document["serializationVersion"] != "28"
            or not _int(document["currentTimelineId"], 0, 2**32 - 1)
            or document["currentTimelineId"] not in timeline_ids
            or not _text(document["projectName"]) or not _int(document["serialNumber"], 0, 2**64 - 1)):
        raise ValueError("Unmapped Filmora root version/settings")
    return {"profile": "observed-root-identification-candidate", "version": document["projectVersion"],
            "serialization_version": document["serializationVersion"],
            "current_timeline_id": document["currentTimelineId"], "payload_sha256": _digest({k: v for k, v in document.items() if k not in ROOT_BASE})}


def _timeline_userdata(raw):
    data = _userdata(raw)
    if (set(data) != {3, 50, 140, 11000, 11003, 30306, 30309} or not _guid(data[3], True)
            or not _guid(data[11000], True) or not _guid(data[30309], False) or not _label(data[50], terminated=True)
            or not re.fullmatch(rb"[0-9A-Fa-f]{32}", data[140]) or data[11003] != b"\x01\0\0\0"):
        raise ValueError("Unknown timeline userdata profile")
    tabs = parse_json(data[30306].decode("utf-8"))
    if not isinstance(tabs, list) or not 1 <= len(tabs) <= 256:
        raise ValueError("Unknown timeline tab metadata")
    ids = set()
    active = []
    for index, row in enumerate(tabs):
        if (not isinstance(row, dict) or set(row) != {"index", "isActive", "pageIndex", "timelineId"}
                or type(row["index"]) is not int or row["index"] != index or row["pageIndex"] != 1
                or type(row["pageIndex"]) is not int or type(row["isActive"]) is not bool
                or not isinstance(row["timelineId"], str)
                or not _guid(row["timelineId"].encode("utf-8"), False) or row["timelineId"] in ids):
            raise ValueError("Unknown timeline tab identity or order")
        ids.add(row["timelineId"])
        if row["isActive"]:
            active.append(row["timelineId"].encode())
    if active != [data[30309]]:
        raise ValueError("Timeline active tab metadata disagrees")


def timeline_candidate(timeline, inventory, *, is_current, allow_compound=False):
    if set(timeline) <= TIMELINE_BASE:
        return {"profile": "minimal-timeline", "bus_uid": None}
    if set(timeline) != TIMELINE_PROFILE or (not is_current and not allow_compound):
        raise ValueError("Unmapped timeline metadata or nested timeline")
    width, height = inventory["resolution"]
    rate = timeline["frameRate"]
    values = (timeline["aspectRatioX"], timeline["aspectRatioY"])
    sr, channels = timeline["sampleRate"], timeline["channels"]
    if (not _int(timeline.get("type"), 0, 0) or (timeline["resolutionWidth"], timeline["resolutionHeight"]) != (width, height)
            or not isinstance(rate, dict) or set(rate) != {"num", "den"}
            or not all(_int(rate[x], 1, 1000000) for x in rate)
            or Fraction(rate["num"], rate["den"]) != Fraction(*inventory["fps"])
            or not all(_int(v, 1, 1000000) for v in values) or values[0]*height != values[1]*width
            or not _int(sr, 1, 192000) or (inventory.get("sample_rate") not in (None, sr))
            or not _int(channels, 1, 2) or timeline["format"] != "f32"
            or type(timeline["hdrMode"]) is not int or timeline["hdrMode"] != 0
            or type(timeline["hdrMode_force_16bit"]) is not int or timeline["hdrMode_force_16bit"] != 0
            or inventory.get("color_space") not in (None, 0)):
        raise ValueError("Timeline geometry, audio format or SDR metadata differs from observed profile")
    buses = timeline["audioBusInfos"]
    if (not isinstance(buses, list) or len(buses) != 1 or not isinstance(buses[0], dict)
            or set(buses[0]) != {"busUid", "gain", "balance"} or not _uid(buses[0]["busUid"])
            or type(buses[0]["gain"]) not in (int, float) or buses[0]["gain"] != 0
            or type(buses[0]["balance"]) not in (int, float) or buses[0]["balance"] != .5):
        raise ValueError("Non-neutral or unknown audio bus mapping")
    if is_current:
        _timeline_userdata(timeline["userData"])
    else:
        data=_userdata(timeline["userData"])
        required={3,50,11000,30309}
        if (not required<=set(data)<=required|{11003} or not _guid(data[3],True) or not _guid(data[11000],True)
                or not _guid(data[30309],False) or not _label(data[50],terminated=True)
                or data.get(11003,b"\x01\0\0\0")!=b"\x01\0\0\0"):
            raise ValueError("Unknown compound timeline userdata")
    return {"profile": "observed-single-sdr-timeline-candidate" if is_current else "observed-compound-sdr-timeline-candidate", "sample_rate": sr, "channels": channels,
            "bus_uid": buses[0]["busUid"], "payload_sha256": _digest({k: v for k, v in timeline.items() if k != "trackInfos"})}


def track_candidate(track, track_index, bus_uid, *, paired_visual=False):
    kind = track.get("trackType")
    if type(kind) is not int or kind not in (1, 2):
        raise ValueError("Unknown track type")
    base = TRACK_BASE | ({"mute"} if kind == 2 else set())
    if set(track) <= base:
        if bus_uid is not None and kind == 2:
            raise ValueError("Missing audio bus route")
        if type(track.get("mute", False)) is not bool:
            raise ValueError("Unknown audio mute state")
        return {"profile": "minimal-track", "visible": True, "mute": track.get("mute", False)}
    allowed = base | {"uuid", "userData", "locked"} | ({"visible"} if kind == 1 else {"busUuids"})
    if (set(track) - allowed or not _uid(track.get("uuid"))
            or ("trackTag" in track and not _int(track["trackTag"], 0, 65535))
            or type(track.get("locked", False)) is not bool or type(track.get("visible", True)) is not bool
            or type(track.get("mute", False)) is not bool):
        raise ValueError("Unknown track metadata")
    if kind == 2 and (bus_uid is None or track.get("busUuids") != [bus_uid]):
        raise ValueError("Unmapped track audio bus route")
    data = _userdata(track.get("userData"))
    expected = {12000: {32, 45} if kind == 2 else {32, 70}}
    if kind == 1:
        expected.update({21: {1}, 13: {0}, 14: {0, 1}, 15: {0}, 22: {0}})
        if data.get(12001, b"\0") not in (b"\0", b"\x01"):
            raise ValueError("Unknown visual track userdata flag")
        data.pop(12001, None)
        if 21 not in data:
            raise ValueError("Missing observed visual track userdata")
    else:
        if paired_visual:
            expected[20] = {track_index + 1}
            # Exact Lost Girls empty, muted paired track. Do not infer the
            # vendor meaning of key 19 or admit it on an audible track.
            if (track.get("mute") is True and track.get("clipList") == []
                    and data.get(19) == b"\0" * 8):
                data.pop(19)
    if (not ({12000, 20} & set(data)) or set(data) - set(expected)
            or kind == 1 and 12000 not in data):
        raise ValueError("Unmapped track userdata keys")
    for key, raw in data.items():
        if len(raw) != 4 or int.from_bytes(raw, "little") not in expected[key]:
            raise ValueError("Track userdata differs from observed UI profile")
    return {"profile": "observed-track-metadata-candidate", "visible": track.get("visible", True),
            "mute": track.get("mute", False), "payload_sha256": _digest({k: v for k, v in track.items() if k != "clipList"})}


def _empty_audio_envelope(raw):
    if not isinstance(raw, dict) or set(raw) != {"parameter"} or not _text(raw["parameter"], 4096):
        raise ValueError("Unknown audio envelope")
    if _digest(parse_json(raw["parameter"])) != _digest({"Version": 3, "ParameterType": 0, "keyframeSets": [],
                                                         "MD5": "d41d8cd98f00b204e9800998ecf8427e"}):
        raise ValueError("Nonempty or unknown audio envelope")


def neutral_audio_effects(effects, *, authored=False):
    """Strict observed neutral audio controls, allowing compound subset/order."""
    if not isinstance(effects,list) or len(effects)>len(AUDIO_EFFECTS):
        raise ValueError("Unknown audio effect chain")
    seen=set()
    stages=[]
    for e in effects:
        eid=e.get("id") if isinstance(e,dict) else None
        if not isinstance(eid,str) or not eid.startswith("audio/effect/"):
            raise ValueError("Unknown audio effect")
        name=eid.removeprefix("audio/effect/")
        if (name not in AUDIO_EFFECTS or name in seen or set(e)-{"id","display","type","placeholder",
                "placeholderStatus","thisUId","userData","paramList","paramMapList","enable"}
                or e.get("display")!=name or type(e.get("type")) is not int or e["type"]!=3
                or e.get("placeholder") is not False or type(e.get("placeholderStatus")) is not int
                or e["placeholderStatus"]!=0 or not isinstance(e.get("thisUId"),str)
                or not re.fullmatch(GUID,e["thisUId"]) or e.get("paramMapList",[])!=[]
                or (name=="ducking" and e.get("enable") is not False)
                or (name!="ducking" and e.get("enable",True) is not True)):
            raise ValueError("Audio effect has an active or unknown parameter")
        data=_userdata(e.get("userData"))
        if (not {3,7}<=set(data)<={3,7,130} or not _guid(data[3],True)
                or data[7]!=b"\x01" or data.get(130,b"{}")!=b"{}"):
            raise ValueError("Unknown audio effect userdata")
        seen.add(name)
        params=e.get("paramList",[])
        if params!=[]:
            if not authored:
                raise ValueError("Audio effect has an active or unknown parameter")
            from .filmora_audio_effects import authored_stage
            stages.append(authored_stage(name,params))
    return stages


def audio_defaults_candidate(clip, timeline_id, *, effects_profile=None, muted_omission_programme_end=None):
    from .filmora_audio_effects import PROFILE, PROFILES
    from .filmora_audio_transitions import audio_edge_stages, muted_centered_audio_candidate
    if effects_profile not in (None,*PROFILES):
        raise ValueError("Unknown explicit audio effects profile")
    chains = clip.get("effectChainList", [])
    stages=[]
    if chains != []:
        if (not isinstance(chains, list) or len(chains) != 4
                or any(not isinstance(ch, dict) or set(ch) != {"name", "effectList"} for ch in chains)
                or [ch["name"] for ch in chains] != ["Basic", "BasicFollow", "Effect", "_wes_hold_effectchain_"]
                or any(chains[i]["effectList"] != [] for i in (0, 2, 3))):
            raise ValueError("Unknown or active audio effect chains")
        stages=neutral_audio_effects(chains[1]["effectList"],authored=effects_profile in PROFILES)
    expected = {"placeholder": False, "placeholderStatus": 0, "denoiseV3Strength": 50.0,
                "audio_cloud_algorithm": {"info": [{"type": "audio"}], "version": 1}}
    for k, v in expected.items():
        if k in clip and _digest(clip[k]) != _digest(v):
            raise ValueError(f"Non-default audio metadata: {k}")
    for key in ("audioDuckingframe", "volumeKeyframe"):
        if key in clip:
            _empty_audio_envelope(clip[key])
    if "userData" in clip:
        data = _userdata(clip["userData"])
        if data:
            required = {1, 2, 3, 6, 10, 102, 103}
            if (not required <= set(data) <= required | {50,107}
                    or data.get(107,b"\0"*8)!=b"\0"*8
                    or not (_guid(data[3], True) or _guid(data[3], False))
                    or not _guid(data[10], False) or (50 in data and not _label(data[50])) or data[102] != b"\0"*4
                    or data[2] != b"\0"*4 or data[1] != (2).to_bytes(4, "little")
                    or data[103] != (4).to_bytes(4, "little") or not _int(timeline_id, 0, 2**32 - 1)
                    or data[6] != timeline_id.to_bytes(4, "little")):
                raise ValueError("Audio clip userdata differs from observed metadata")
    centered=(muted_centered_audio_candidate(clip,effects_profile,muted_omission_programme_end)
              if muted_omission_programme_end is not None else None)
    edge_clip={k:v for k,v in clip.items() if k!="postTransition"} if centered is not None else clip
    stages.extend(audio_edge_stages(edge_clip,effects_profile))
    return {"profile": (effects_profile or PROFILE) if stages else "observed-neutral-audio-default-candidate" if chains else "no-audio-effect-chain",
            **({"authored_effects":stages,"output_parity":"unverified"} if stages else {}),
            **({"muted_centered_transition":centered} if centered is not None else {}),
            "effects_sha256": _digest(chains),
            "metadata_sha256": _digest({k: clip[k] for k in AUDIO_METADATA_FIELDS if k in clip and k != "speed"})}


def observed_project_profiles(document, timelines, inventory):
    from collections import Counter

    def assess(func):
        try:
            return {"candidate": func(), "status": "candidate"}
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            return {"candidate": None, "status": str(exc)}

    root = assess(lambda: root_candidate(document, [t.get("timelineId") for t in timelines]))
    result = {"root": root, "timelines": []}
    for t in timelines:
        tid = t.get("timelineId")
        current = tid == inventory.get("current_timeline_id")
        timeline = assess(lambda: timeline_candidate(t, inventory, is_current=current))
        bus_uid = (timeline["candidate"] or {}).get("bus_uid")
        tracks, audio, track_counts, audio_counts = [], [], Counter(), Counter()
        for index, track in enumerate(t["trackInfos"]):
            paired = index+1 < len(t["trackInfos"]) and t["trackInfos"][index+1].get("trackType") == 1
            candidate = assess(lambda: track_candidate(track, index, bus_uid, paired_visual=paired))
            tracks.append({"index": index, **candidate})
            track_counts[f"{track.get('trackType')}:{'candidate' if candidate['candidate'] else 'unmapped'}"] += 1
            if track.get("trackType") == 2:
                for clip_index, c in enumerate(track["clipList"]):
                    if c.get("type") != 2:
                        continue
                    evidence = assess(lambda: audio_defaults_candidate(c, tid))
                    audio.append({"track_index": index, "clip_index": clip_index, **evidence})
                    audio_counts["candidate" if evidence["candidate"] else "unmapped"] += 1
        result["timelines"].append({"timeline_id": tid, "timeline": timeline,
                                    "track_profiles": tracks, "audio_clip_profiles": audio,
                                    "track_profile_counts": dict(track_counts),
                                    "audio_clip_profile_counts": dict(audio_counts)})
    return result
