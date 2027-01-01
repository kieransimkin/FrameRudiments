"""Read-only Filmora subtitle cue and adjustment/effect occurrence inventory.

No guesses about editor title typography, timing interpolation, fonts or
template rendering. The default inspection report contains no cue text;
explicit local extraction preserves the source text and templates.
"""
from collections import Counter
from hashlib import sha256
from heapq import heappop, heappush
from math import isfinite
from copy import deepcopy
import re

from ..io import parse_json, file_ref
from .filmora_basic import _digest, _userdata, _guid, default_basic_candidate
from .filmora_metadata import unit_clip_clock, native_pip_candidate

TICKS=10_000_000
MAX_SOURCE_BYTES=2*1024*1024
MAX_ITEMS=4096
MAX_TEMPLATES=128


def _ticks(value,label):
    if type(value) is not int or not 0<=value<=86400*TICKS:
        raise ValueError(f"Invalid subtitle {label} ticks")
    return value


def subtitle_source(clip,*,include_content=False):
    """Decode exact V1 source cue intervals and clip-trim intersections."""
    if type(clip.get("type")) is not int or clip["type"]!=22:
        raise ValueError("Expected a Filmora type-22 subtitle clip")
    raw=clip.get("subtitleSource")
    if not isinstance(raw,str) or not 1<=len(raw.encode("utf-8"))<=MAX_SOURCE_BYTES:
        raise ValueError("Subtitle source must be bounded JSON")
    d=parse_json(raw)
    if (not isinstance(d,dict) or set(d)!={"Version","Start","End","Items","Templates","AniTemplates","Layout"}
            or type(d["Version"]) is not int or d["Version"]!=1):
        raise ValueError("Unknown subtitle source schema")
    start,end=(_ticks(d[k],k) for k in ("Start","End"))
    begin,stop,trim,out=(_ticks(clip.get(k),k) for k in ("tlBegin","tlEnd","inPoint","outPoint"))
    unit_clip_clock(clip,TICKS)
    if not start<=trim<out<=end or not begin<stop:
        raise ValueError("Subtitle clip trim outside declared source time")
    for label in ("Templates","AniTemplates"):
        templates=d[label]
        if (not isinstance(templates,dict) or not 1<=len(templates)<=MAX_TEMPLATES
                or any(not isinstance(k,str) or not 1<=len(k)<=128 or not isinstance(v,dict)
                       for k,v in templates.items())):
            raise ValueError("Unknown subtitle template table")
    layout=d["Layout"]
    if (not isinstance(layout,dict) or set(layout)!={"Angle"} or type(layout["Angle"]) not in (int,float)
            or not isfinite(layout["Angle"]) or abs(layout["Angle"])>36000):
        raise ValueError("Unknown subtitle layout metadata")
    items=d["Items"]
    if not isinstance(items,list) or len(items)>MAX_ITEMS:
        raise ValueError("Subtitle item count outside bounds")
    cues=[]
    lanes={}
    for index,item in enumerate(items):
        if (not isinstance(item,dict) or set(item)!={"Start","End","Content","Layer","Template","AniTemplate","UserData"}
                or not isinstance(item["Content"],str) or not 1<=len(item["Content"])<=16384
                or "\0" in item["Content"] or type(item["Layer"]) is not int or not 0<=item["Layer"]<=127
                or not isinstance(item["UserData"],str) or len(item["UserData"])>1024
                or not isinstance(item["Template"],str) or item["Template"] not in d["Templates"]
                or not isinstance(item["AniTemplate"],str) or item["AniTemplate"] not in d["AniTemplates"]):
            raise ValueError("Unknown subtitle cue schema or missing template")
        a,b=(_ticks(item[k],k) for k in ("Start","End"))
        if not start<=a<b<=end:
            raise ValueError("Subtitle cue outside declared source time")
        left,right=max(a,trim),min(b,out)
        projected=[begin+left-trim,begin+right-trim] if left<right else None
        lanes.setdefault(item["Layer"],[]).append((a,b))
        row={"item_index":index,"source_ticks":[a,b],"timeline_ticks":projected,
             "layer":item["Layer"],"template":item["Template"],"animation_template":item["AniTemplate"],
             "text_sha256":sha256(item["Content"].encode("utf-8")).hexdigest(),
             "item_sha256":_digest(item)}
        if include_content:
            row["text"]=item["Content"]
            row["user_data"]=item["UserData"]
        cues.append(row)
    overlaps=0
    for rows in lanes.values():
        active=[]
        for a,b in sorted(rows):
            while active and active[0]<=a:
                heappop(active)
            overlaps+=len(active)
            heappush(active,b)
    result={"status":"exact-cue-intervals-style-unmapped","source_sha256":sha256(raw.encode("utf-8")).hexdigest(),
            "source_extent_ticks":[start,end],"clip_source_ticks":[trim,out],"clip_timeline_ticks":[begin,stop],
            "cue_count":len(cues),"visible_cue_count":sum(c["timeline_ticks"] is not None for c in cues),
            "lane_counts":dict(sorted(Counter(c["layer"] for c in cues).items())),
            "same_lane_overlap_count":overlaps,"templates":{k:_digest(v) for k,v in d["Templates"].items()},
            "animation_templates":{k:_digest(v) for k,v in d["AniTemplates"].items()},"layout_sha256":_digest(layout),
            "cues":cues,"output_parity":"unverified"}
    if include_content:
        result["source_templates"]=d["Templates"]
        result["source_animation_templates"]=d["AniTemplates"]
        result["source_layout"]=layout
    return result


def subtitle_inventory(timelines,*,include_content=False):
    tracks=[]
    effect_clips=[]
    for t in timelines:
        for ti,track in enumerate(t["trackInfos"]):
            for ci,clip in enumerate(track["clipList"]):
                location={"timeline_id":t.get("timelineId"),"track_index":ti,"clip_index":ci}
                if clip.get("type")==22:
                    try:
                        row=subtitle_source(clip,include_content=include_content)
                    except (ValueError,TypeError,KeyError,OverflowError,UnicodeError):
                        if include_content:
                            raise ValueError("Subtitle extraction blocked by invalid or unsupported source cue schema") from None
                        row={"status":"blocked","clip_sha256":_digest(clip)}
                    tracks.append({**location,**row})
                elif (clip.get("type")==8 and "sourceUuid" not in clip and "subtitleSource" not in clip
                        and track.get("trackType")==1):
                    effect_ids=[e["id"] for ch in clip.get("effectChainList",[])
                                if isinstance(ch,dict) and ch.get("name")=="Effect" and isinstance(ch.get("effectList"),list)
                                for e in ch["effectList"] if isinstance(e,dict) and isinstance(e.get("id"),str)]
                    if not effect_ids:
                        continue
                    effect_clips.append({**location,"status":"effect-only-occurrence-candidate",
                        "timeline_ticks":[clip.get("tlBegin"),clip.get("tlEnd")],
                        "source_ticks":[clip.get("inPoint"),clip.get("outPoint")],"effect_ids":effect_ids,
                        "clip_sha256":_digest(clip)})
    return {"ticks_per_second":TICKS,"subtitle_track_count":len(tracks),
            "cue_count":sum(t.get("cue_count",0) for t in tracks),"tracks":tracks,
            "effect_only_clip_count":len(effect_clips),"effect_only_clips":effect_clips,
            "scope":"Exact subtitle cue extraction; styling, animation and effect-only compositing remain unverified"}

def validate_subtitle_style_map(value,base):
    """Explicit mappings pin full template/animation/layout identities and fonts."""
    if not isinstance(value,list) or not 1<=len(value)<=128:
        raise ValueError("Subtitle style map needs 1..128 bindings")
    bindings={}
    keys=("template_sha256","animation_sha256","layout_sha256")
    for row in value:
        if (not isinstance(row,dict) or set(row)!=set(keys)|{"style"}
                or any(not isinstance(row[k],str) or not re.fullmatch(r"[a-f0-9]{64}",row[k]) for k in keys)
                or not isinstance(row["style"],dict) or "font" not in row["style"]):
            raise ValueError("Subtitle style binding requires three exact metadata hashes and pinned native font")
        identity=tuple(row[k] for k in keys)
        if identity in bindings:
            raise ValueError("Duplicate subtitle style binding")
        style=deepcopy(row["style"])
        pinned=file_ref(style["font"],base)
        style["font"]={k:pinned[k] for k in ("path","sha256")}
        bindings[identity]=style
    return bindings


def subtitle_layer_candidate(clip,timeline_id,canvas,bindings,*,numeric_zero_normal,transform_profile):
    """Candidate for a neutral parent and explicitly mapped native lyric styles."""
    allowed={"type","thisUId","tlBegin","tlEnd","inPoint","outPoint","subtitleSource","effectChainList",
             "pipBuf","pipBufSize","placeholder","placeholderStatus","userData","speed","allLocked"}
    if (set(clip)-allowed or type(clip.get("allLocked",False)) is not bool or clip.get("placeholder",False) is not False
            or type(clip.get("placeholderStatus",0)) is not int or clip.get("placeholderStatus",0)!=0):
        raise ValueError("Unknown subtitle clip metadata")
    if "userData" in clip:
        data=_userdata(clip["userData"])
        flags={1:29,2:0,6:timeline_id,102:4,103:0}
        if (set(data)!=set(flags)|{3,50,120,13012} or not _guid(data[3],True) or not _guid(data[13012],False)
                or any(len(data[k])!=4 or int.from_bytes(data[k],"little")!=v for k,v in flags.items())
                or not 0<len(data[50])<=1024):
            raise ValueError("Unknown subtitle clip userdata flags")
        try:
            data[50].decode("utf-8")
            thumbs=parse_json(data[120].decode("utf-8").rstrip("\0"))
        except (UnicodeError,ValueError) as exc:
            raise ValueError("Unknown subtitle display metadata") from exc
        if (not isinstance(thumbs,list) or len(thumbs)>128 or any(not isinstance(x,dict)
                or set(x)!={"defaultName","imagePath","name"} or any(not isinstance(v,str) or len(v)>4096
                for v in x.values()) for x in thumbs)):
            raise ValueError("Unknown subtitle thumbnail metadata")
    basic=default_basic_candidate(clip,canvas=canvas,transform_profile=transform_profile)
    if set(basic)-{"profile","payload_sha256","effect_ids","transform"}:
        raise ValueError("Subtitle clip has unsupported non-neutral parent effects")
    geometry=basic.get("transform",{}).get("geometry",{})
    if set(geometry)-{"scale","offset","rotation"} or geometry.get("scale",[1,1])!=[1,1] or geometry.get("offset",[0,0])!=[0,0] or geometry.get("rotation",0)!=0:
        raise ValueError("Non-neutral subtitle parent geometry requires mapping")
    if "pipBuf" in clip or "pipBufSize" in clip:
        pip=native_pip_candidate(clip,numeric_zero_normal=numeric_zero_normal)
        if pip!={"blend_mode":"normal","opacity":1}:
            raise ValueError("Non-neutral subtitle parent blend requires mapping")
    source=subtitle_source(clip,include_content=True)
    if not source["cues"]:
        raise ValueError("No subtitle cues to map")
    styles,cues,style_ids={},[],{}
    for cue in source["cues"]:
        key=(source["templates"][cue["template"]],source["animation_templates"][cue["animation_template"]],
             source["layout_sha256"])
        if key not in bindings:
            raise ValueError("Subtitle template/animation/layout needs explicit pinned native style mapping")
        if key not in style_ids:
            style_id=f"subtitle-style-{len(styles)}"
            style_ids[key]=style_id
            styles[style_id]=deepcopy(bindings[key])
        cues.append({"start":cue["source_ticks"][0],"end":cue["source_ticks"][1],"layer":cue["layer"],
                     "style":style_ids[key],"text":cue["text"]})
    layer={"type":"timed-subtitles","ticks_per_second":TICKS,"timeline_start":clip["tlBegin"],
           "timeline_end":clip["tlEnd"],"source_in":clip["inPoint"],"source_out":clip["outPoint"],
           "cues":cues,"styles":styles}
    return layer,{"profile":"explicit-native-lyric-style-binding","payload_sha256":_digest(clip),
                   "source_sha256":source["source_sha256"],"cue_count":len(cues),"output_parity":"unverified",
                   "edit_locked":clip.get("allLocked",False),
                   "style_bindings":[{"template_sha256":k[0],"animation_sha256":k[1],"layout_sha256":k[2],
                                      "native_style_sha256":_digest(styles[v])} for k,v in style_ids.items()]}
