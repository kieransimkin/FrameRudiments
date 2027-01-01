"""Evidence-bounded compilation of explicit forward-unit compound occurrences."""
from pathlib import Path

from .filmora_basic import _digest, _guid, _userdata, default_basic_candidate, visual_metadata_candidate
from .filmora_project import (AUDIO_METADATA_FIELDS, audio_defaults_candidate, neutral_audio_effects,
                              timeline_candidate, track_candidate, _empty_audio_envelope)
from .filmora_metadata import unit_clip_clock,native_pip_candidate,visual_overlap_counts,resolve_visual_track_order

PROFILE="isolated-unit-compounds"
BACKGROUND_PROFILE="type2-gaussian-cover-20px"
TICKS=10_000_000


def compound_background_candidate(clip,profile):
    enabled=clip.get("backgroundFillEnable",False)
    kind=clip.get("backgroundFillType")
    strength=clip.get("backgroundFillBluredness",20)
    if enabled is False and "backgroundFillType" not in clip and type(strength) is int and strength==20:
        return None
    if (profile==BACKGROUND_PROFILE and enabled is True and type(kind) is int and kind==2
            and type(clip.get("backgroundFillBluredness")) is int and strength==20):
        # Explicit trial interpretation, not a certified vendor conversion:
        # the observed type-2 token has no proven pixel-level kernel mapping.
        return {"profile":profile,"payload_sha256":_digest({k:clip[k] for k in
                ("backgroundFillEnable","backgroundFillType","backgroundFillBluredness")}),
                "native":{"mode":"source-blur","radius":20,"matte":"#000000"},
                "output_parity":"unverified"}
    raise ValueError("Unknown compound background fill; explicit observed type-2 candidate required")


def compound_parent(clip,parent_id,role,canvas,profiles,numeric_zero_normal,background_profile=None,retime_profile=None,audio_retime_profile=None):
    common={"thisUId","type","timelineId","tlBegin","tlEnd","inPoint","outPoint","effectChainList",
            "placeholder","placeholderStatus","speed","userData"}
    extra=({"isAudio","isSourceMode","pipBuf","pipBufSize","backgroundFillEnable","backgroundFillType",
            "backgroundFillBluredness"} if role=="visual" else
           {"filename","streamId","denoiseV3Strength","audioDuckingframe","volumeKeyframe"})
    if set(clip)-common-extra or clip.get("type")!=(6 if role=="visual" else 16):
        raise ValueError("Unknown compound clip metadata")
    if (clip.get("placeholder",False) is not False or type(clip.get("placeholderStatus",0)) is not int
            or clip.get("placeholderStatus",0)!=0):
        raise ValueError("Unknown compound placeholder status")
    retime=None
    if role=="visual":
        from .filmora_retime import visual_clock_candidate
        retime=visual_clock_candidate(clip,retime_profile)
    else:
        from .filmora_audio_retime import audio_clock_candidate
        retime=audio_clock_candidate(clip,audio_retime_profile)
    if "userData" in clip:
        d=_userdata(clip["userData"])
        if d:
            expected={1:19 if role=="visual" else 23,2:1,6:parent_id,102:0,103:13 if role=="visual" else 14,125:0}
            if (set(d)!=set(expected)|{3,10} or not (_guid(d[3],True) or _guid(d[3],False))
                    or not _guid(d[10],False)
                    or any(len(d[k])!=4 or int.from_bytes(d[k],"little")!=v for k,v in expected.items())):
                raise ValueError("Unknown compound clip userdata")
    result={"profile":PROFILE,"payload_sha256":_digest(clip),"retime":retime}
    if role=="audio":
        if clip.get("streamId")!=1 or clip.get("denoiseV3Strength",50.0)!=50.0:
            raise ValueError("Unknown compound audio stream or denoise")
        for name in ("audioDuckingframe","volumeKeyframe"):
            if name in clip:
                _empty_audio_envelope(clip[name])
        chains=clip.get("effectChainList",[])
        if chains:
            if (not isinstance(chains,list) or any(not isinstance(ch,dict) for ch in chains)
                    or [ch.get("name") for ch in chains]!=["Basic","BasicFollow","Effect","_wes_hold_effectchain_"]
                    or any(set(ch)!={"name","effectList"} for ch in chains)
                    or any(chains[i]["effectList"]!=[] for i in (0,2,3))):
                raise ValueError("Unknown compound audio chain")
            neutral_audio_effects(chains[1]["effectList"])
        return result
    if (type(clip.get("isAudio",0)) is not int or clip.get("isAudio",0)!=0
            or clip.get("isSourceMode",True) is not True):
        raise ValueError("Unknown compound visual source mode")
    background=compound_background_candidate(clip,background_profile)
    if background is not None:
        result["background_fill"]=background
    chains=clip.get("effectChainList",[])
    if not isinstance(chains,list):
        raise ValueError("Unknown compound visual chain")
    filtered=[]
    for ch in chains:
        if not isinstance(ch,dict) or set(ch)!={"name","effectList"} or not isinstance(ch["effectList"],list):
            raise ValueError("Invalid compound visual chain")
        if ch["name"]=="BasicFollow":
            channel=[e for e in ch["effectList"] if isinstance(e,dict) and e.get("id")=="audio/effect/change_channel"]
            neutral_audio_effects(channel)
            filtered.append({**ch,"effectList":[e for e in ch["effectList"] if e not in channel]})
        else:
            filtered.append(ch)
    basic=default_basic_candidate({**clip,"effectChainList":filtered},canvas=canvas,**profiles)
    from .filmora import source_grade_fields
    result["source_grade"]=source_grade_fields(basic)
    geometry=basic.get("transform",{}).get("geometry",{}).copy()
    if "pipBuf" in clip or "pipBufSize" in clip:
        pip=native_pip_candidate(clip,numeric_zero_normal=numeric_zero_normal)
        if pip["blend_mode"]!="normal":
            raise ValueError("Compound parent non-normal blend needs mapping")
        geometry["opacity"]=pip["opacity"]
    result["geometry"]=geometry
    result["clip_optics"]=[e["native"] for e in basic.get("clip_effects",[]) if e["native"] is not None]
    result["effects"]=basic
    return result


class CompoundCompiler:
    """Compile child visual sequences once; map paired audio intervals separately."""
    def __init__(self,timelines,inventory,media,pinned,*,profiles,still_fit,numeric_zero_normal,track_order,omit_muted_audio,background_profile=None,subtitle_bindings=None,adjustment_profile=None,retime_profile=None,audio_retime_profile=None,frame_interpolation_profile=None,transition_profile=None,source_archive=None,cutout_profile=None):
        self.timelines={t["timelineId"]:t for t in timelines}
        self.inv=inventory
        self.media=media
        self.pinned=pinned
        self.profiles=profiles
        self.still_fit=still_fit
        self.numeric_zero_normal=numeric_zero_normal
        self.track_order=track_order
        self.background_profile=background_profile
        self.subtitle_bindings=subtitle_bindings
        self.adjustment_profile=adjustment_profile
        self.retime_profile=retime_profile
        self.audio_retime_profile=audio_retime_profile
        self.frame_interpolation_profile=frame_interpolation_profile
        self.transition_profile=transition_profile
        self.source_archive=source_archive
        self.cutout_profile=cutout_profile
        self.omit_muted_audio=omit_muted_audio
        self.cache={}
        self.graph=inventory["nested_timeline_graph"]
        self.nodes={n["id"]:n for n in self.graph["nodes"]}
        self.receipts=[]
        self.expanded=0
        self.occurrence_nodes=0

    def media_ref(self,clip):
        from . import pin
        sid=clip.get("sourceUuid")
        if not isinstance(sid,str) or sid not in self.media:
            raise ValueError("Explicit local media mapping required for child source UUID")
        if sid not in self.pinned:
            self.pinned[sid]=pin(self.media[sid])
        return self.pinned[sid]

    def sequence(self,tid,path):
        from .filmora import CLIP_FIELDS,visual_media_candidate
        from .filmora_basic import OBSERVED_VISUAL_METADATA_FIELDS
        from .filmora_interpolation import FIELDS as INTERPOLATION_FIELDS, interpolation_candidate
        from .filmora_transitions import FIELDS as TRANSITION_FIELDS, transition_candidate, group_centered_dissolves
        if tid in path or len(path)>4 or tid not in self.timelines:
            raise ValueError("Compound reference cycle or depth exceeded")
        if tid in self.cache:
            return self.cache[tid]
        transition_candidates={}
        t=self.timelines[tid]
        if t.get("type")!=0:
            raise ValueError("Compound target is not a supported source sequence")
        canvas=(t.get("resolutionWidth",self.inv["resolution"][0]),t.get("resolutionHeight",self.inv["resolution"][1]))
        profile=timeline_candidate(t,{**self.inv,"resolution":list(canvas)},is_current=False,allow_compound=True)
        extent=self.nodes[tid]["observed_extent_ticks"]
        rows,audio=[],[]
        for i,tr in enumerate(t["trackInfos"]):
            kind=tr.get("trackType")
            paired=i+1<len(t["trackInfos"]) and t["trackInfos"][i+1].get("trackType")==1
            track=track_candidate(tr,i,profile["bus_uid"],paired_visual=paired)
            if kind==1 and not track["visible"]:
                continue
            for j,c in enumerate(tr["clipList"]):
                self.expanded+=1
                if self.expanded>4096:
                    raise ValueError("Compound compile clip budget exceeded")
                retime=None
                if kind==1 and c.get("type") in (1,6):
                    from .filmora_retime import visual_clock_candidate
                    retime=visual_clock_candidate(c,self.retime_profile)
                elif kind==2 and c.get("type") in (2,16):
                    from .filmora_audio_retime import audio_clock_candidate
                    retime=audio_clock_candidate(c,self.audio_retime_profile)
                else:
                    unit_clip_clock(c,TICKS)
                begin,end,trim,out=(c[k] for k in ("tlBegin","tlEnd","inPoint","outPoint"))
                if end>extent:
                    raise ValueError("Child clip exceeds sequence extent")
                if kind==1 and c.get("type")==8 and self.adjustment_profile is not None:
                    from .filmora_adjustment import adjustment_candidate
                    layer,evidence=adjustment_candidate(c,tid,canvas,profile=self.adjustment_profile,
                        transform_profile=self.profiles.get("transform_profile"),effects_profile=self.profiles.get("effects_profile"),effect_assets=self.profiles.get("effect_assets"),
                        numeric_zero_normal=self.numeric_zero_normal)
                    rows.append((begin,end,i,j,layer))
                    self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,"adjustment":evidence})
                    continue
                if kind==1 and c.get("type")==22 and self.subtitle_bindings is not None:
                    from .filmora_subtitles import subtitle_layer_candidate
                    layer,evidence=subtitle_layer_candidate(c,tid,canvas,self.subtitle_bindings,
                        numeric_zero_normal=self.numeric_zero_normal,transform_profile=self.profiles.get("transform_profile"))
                    rows.append((begin,end,i,j,layer))
                    self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,"subtitle":evidence})
                    continue
                if c.get("type") in (6,16):
                    layer,entries,evidence=self.occurrence(c,tid,kind,canvas,track["mute"],(*path,tid))
                    self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,**evidence})
                    if layer is not None:
                        rows.append((begin,end,i,j,layer))
                    audio.extend(entries)
                    continue
                allowed=CLIP_FIELDS|(({"pipBuf","pipBufSize","speed","picSequence"}|OBSERVED_VISUAL_METADATA_FIELDS|INTERPOLATION_FIELDS|TRANSITION_FIELDS)
                  if kind==1 else AUDIO_METADATA_FIELDS)
                if (set(c)-allowed or c.get("type")!=kind
                        or c.get("streamId") not in ((0,) if kind==1 else (0,1))):
                    raise ValueError("Unsupported child clip type or metadata")
                if kind==1:
                    if c.get("picSequence",False) is not False:
                        raise ValueError("Child image sequence unsupported")
                    basic=default_basic_candidate(c,canvas=canvas,**self.profiles)
                    metadata=visual_metadata_candidate(c,tid,source_archive=self.source_archive,cutout_profile=self.cutout_profile)
                    if metadata.get("disabled_cutout") or metadata.get("active_cutout") or metadata.get("observed_auxiliary_flags"):
                        self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,"visual_metadata":metadata})
                    interpolation=interpolation_candidate(c,self.frame_interpolation_profile)
                    transition=transition_candidate(c,self.transition_profile,TICKS,assets=self.media)
                    if transition and transition.get("transition_audio"):
                        raise ValueError("Nested transition sound requires compound audio occurrence mapping")
                    transition_candidates[(i,j)]=transition
                    if transition is not None:
                        self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,"transition":transition})
                    if interpolation is not None:
                        self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,"source_interpolation":interpolation})
                    layer=visual_media_candidate(c,self.media_ref(c),basic,canvas,self.inv["resources"].get(c["sourceUuid"],{}),
                                                 still_fit=self.still_fit,numeric_zero_normal=self.numeric_zero_normal,retime=retime,interpolation=interpolation,transition=transition,metadata=metadata)
                    rows.append((begin,end,i,j,layer))
                else:
                    audio_defaults_candidate(c,tid)
                    if track["mute"] and self.omit_muted_audio:
                        continue
                    ref=self.media_ref(c)
                    if Path(ref["path"]).suffix.lower()!=".wav":
                        raise ValueError("Nested audio needs pinned PCM WAV")
                    audio.append((begin,end,trim,out,ref,track["mute"],False,retime["native"] if retime else None))
                    if retime is not None:
                        self.receipts.append({"parent":tid,"track_index":i,"clip_index":j,"audio_retime":retime})
        if not rows:
            raise ValueError("Compound source sequence contains no supported visible layers")
        rows,transition_groups=group_centered_dissolves(rows,transition_candidates,canvas,TICKS)
        for group in transition_groups:
            self.receipts.append({"parent":tid,"source_dissolve_group":group})
        overlaps=visual_overlap_counts([(b,i,e) for b,e,i,_,_ in rows])
        if overlaps["same_track"]:
            raise ValueError("Compound source has unmapped same-track overlaps")
        if self.track_order is None:
            if overlaps["different_track"]:
                raise ValueError("Compound source visual overlap needs explicit nested track order")
            rows.sort(key=lambda x:(x[0],x[2],x[3]))
        else:
            rank={v:i for i,v in enumerate(resolve_visual_track_order({x[2] for x in rows},self.track_order))}
            rows.sort(key=lambda x:(rank[x[2]],x[0],x[3]))
        layers=[{"id":f"sequence-{tid}-clip-{i}",**row[-1]} for i,row in enumerate(rows)]
        result=(layers,audio,canvas,extent)
        self.cache[tid]=result
        return result

    def occurrence(self,clip,parent,track_kind,parent_canvas,muted,path):
        role="visual" if track_kind==1 else "audio"
        candidate=compound_parent(clip,parent,role,parent_canvas,self.profiles,self.numeric_zero_normal,self.background_profile,self.retime_profile,self.audio_retime_profile)
        tid=clip["timelineId"]
        begin,end,trim,out=(clip[k] for k in ("tlBegin","tlEnd","inPoint","outPoint"))
        if role=="audio" and muted and self.omit_muted_audio:
            return None,[],{"child":tid,"role":role,"parent_profile":candidate,"omitted":"explicit-muted"}
        layers,audio,size,extent=self.sequence(tid,path)
        from ..video_clip import ClipClock
        clock=ClipClock(TICKS,begin,end,trim,out,retime=candidate["retime"]["native"] if candidate["retime"] is not None else None)
        if clock.source_end*TICKS>extent:
            raise ValueError("Compound trim exceeds actual source duration")
        evidence={"child":tid,"role":role,"timeline_ticks":[begin,end],"source_ticks":[trim,out],
                  "parent_profile":candidate}
        if role=="visual":
            if size[0]*parent_canvas[1]!=size[1]*parent_canvas[0]:
                raise ValueError("Different compound source aspect ratio needs qualified fit mapping")
            def measure(rows):
                return sum(1+measure(row["layers"]) if row["type"]=="timeline-group" else 1 for row in rows)
            def depth(rows):
                return max((1+depth(row["layers"]) if row["type"]=="timeline-group" else 0 for row in rows),default=0)
            if len(path)+depth(layers)>4:
                raise ValueError("Compound visual occurrence nesting exceeds bound")
            count=measure(layers)
            self.occurrence_nodes+=count
            if count>64 or self.occurrence_nodes>4096:
                raise ValueError("Compound visual occurrence expansion exceeds bound")
            layer={"type":"timeline-group","ticks_per_second":TICKS,"timeline_start":begin,"timeline_end":end,
                   "source_in":trim,"source_out":out,"source_duration_ticks":extent,"source_size":list(size),
                   "layers":layers,"geometry":candidate["geometry"],"clip_optics":candidate["clip_optics"],
                   **candidate["source_grade"]}
            if "background_fill" in candidate:
                layer["canvas_fill"]=candidate["background_fill"]["native"]
            if candidate["retime"] is not None:
                from .filmora_retime import validate_static_retimed_effects
                validate_static_retimed_effects(layer)
                layer["retime"]=candidate["retime"]["native"]
            return layer,[],evidence
        if candidate["retime"] is not None:
            from .filmora_audio_retime import compound_retime_entries
            entries=compound_retime_entries(audio,begin,end,candidate["retime"]["native"])
            entries=[(*entry[:5],muted or entry[5],*entry[6:]) for entry in entries]
            evidence["audio_leaf_occurrences"]=len(entries)
            evidence["audio_clock_composition"]="exact-affine-leaf-varispeed-not-pitch-preserving"
            return None,entries,evidence
        entries=[]
        for cb,ce,si,so,ref,child_muted,tail,retime in audio:
            left,right=max(cb,trim),min(ce,out)
            if left>=right:
                continue
            if retime is not None:
                from .filmora_audio_retime import clipped_retime
                retime=clipped_retime(retime,cb,ce,left,right)
            entries.append((begin+left-trim,begin+right-trim,si+left-cb,si+right-cb,ref,muted or child_muted,tail,retime))
        evidence["audio_leaf_occurrences"]=len(entries)
        return None,entries,evidence
