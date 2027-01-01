"""Explicit candidate for observed media-less Filmora effect-only clips."""
from .filmora_basic import _digest, _guid, _userdata, default_basic_candidate
from .filmora_metadata import native_pip_candidate, unit_clip_clock

PROFILE="type8-backdrop-optics"
TICKS=10_000_000


def adjustment_candidate(clip,timeline_id,canvas,*,profile,transform_profile,effects_profile,numeric_zero_normal,effect_assets=None):
    if profile!=PROFILE or effects_profile is None:
        raise ValueError("Effect-only clip needs explicit backdrop and optical candidate profiles")
    allowed={"type","thisUId","tlBegin","tlEnd","inPoint","outPoint","effectChainList",
             "pipBuf","pipBufSize","placeholder","placeholderStatus","userData","speed"}
    if (set(clip)-allowed or type(clip.get("type")) is not int or clip["type"]!=8
            or clip.get("placeholder",False) is not False or type(clip.get("placeholderStatus",0)) is not int
            or clip.get("placeholderStatus",0)!=0):
        raise ValueError("Unknown effect-only clip metadata")
    unit_clip_clock(clip,TICKS)
    if "userData" in clip:
        data=_userdata(clip["userData"])
        flags={1:10,2:0,6:timeline_id,102:0,103:7}
        if (set(data)!=set(flags)|{3,10} or not _guid(data[3],True)
                or any(len(data[k])!=4 or int.from_bytes(data[k],"little")!=v for k,v in flags.items())
                or not 0<len(data[10])<=256 or b"\0" in data[10]):
            raise ValueError("Unknown effect-only clip userdata")
        try:
            data[10].decode("utf-8")
        except UnicodeError as exc:
            raise ValueError("Invalid effect-only display label") from exc
    chains=clip.get("effectChainList",[])
    if not any(isinstance(ch,dict) and ch.get("name")=="Effect" and ch.get("effectList") for ch in chains):
        raise ValueError("Effect-only clip requires authored optical effect chain")
    basic=default_basic_candidate(clip,canvas=canvas,transform_profile=transform_profile,effects_profile=effects_profile,effect_assets=effect_assets)
    if set(basic)-{"profile","payload_sha256","effect_ids","transform","clip_effects"}:
        raise ValueError("Unknown effect-only parent source processing")
    geometry=basic.get("transform",{}).get("geometry",{})
    if set(geometry)-{"scale","offset","rotation"} or geometry.get("scale",[1,1])!=[1,1] or geometry.get("offset",[0,0])!=[0,0] or geometry.get("rotation",0)!=0:
        raise ValueError("Non-neutral effect-only geometry requires mapping")
    opacity=1
    if "pipBuf" in clip or "pipBufSize" in clip:
        pip=native_pip_candidate(clip,numeric_zero_normal=numeric_zero_normal)
        if pip["blend_mode"]!="normal":
            raise ValueError("Non-normal effect-only blend requires mapping")
        opacity=pip["opacity"]
    stages=[e["native"] for e in basic.get("clip_effects",[]) if e["native"] is not None]
    layer={"type":"adjustment-clip","ticks_per_second":TICKS,"timeline_start":clip["tlBegin"],
           "timeline_end":clip["tlEnd"],"source_in":clip["inPoint"],"source_out":clip["outPoint"],
           "clip_optics":stages,"opacity":opacity}
    # Real effect-only curves carry absolute source-hour keys. Never reset the
    # authored 3600-second source in-point or alter trim/key values.
    evidence={"profile":PROFILE,"payload_sha256":_digest(clip),"effects":basic,
              "source_ticks":[clip["inPoint"],clip["outPoint"]],"opacity":opacity,"output_parity":"unverified"}
    return layer,evidence
