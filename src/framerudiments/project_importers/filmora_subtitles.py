"""Read-only Filmora subtitle cue and adjustment/effect occurrence inventory.

No guesses about editor title typography, timing interpolation, fonts or
template rendering. The default inspection report contains no cue text;
explicit local extraction preserves the source text and templates.
"""
from collections import Counter
from hashlib import sha256
from heapq import heappop, heappush
from math import isfinite

from ..io import parse_json
from .filmora_basic import _digest
from .filmora_metadata import unit_clip_clock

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
