"""Explicit Filmora standard edge Dissolve comparison, not vendor parity."""
import base64
import binascii
import json
import uuid
from fractions import Fraction

from .filmora_basic import _digest
from ..effect_graph_blend import BLEND_MODES

PROFILE="standard-edge-dissolve-comparison"
CENTERED_PROFILE="standard-dissolve-hold-trim-comparison"
OPTICAL_PROFILE="observed-optical-transitions-hold-trim-comparison"
PROFILES=(PROFILE,CENTERED_PROFILE,OPTICAL_PROFILE)
FIELDS={"preTransition","postTransition"}
TRANSITION_ID="2981D185-D52E-44f4-ABD5-3CE83890E32E"
RESOURCE={"id":39146,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
          "res_sub_type":0,"res_type":2,"smart_res_relative_path":"","related_slug":"",
          "name":"Dissolve","source":0,"resourceRate":-1,"user_string":{}}


def validate_standard_dissolve(q,direction):
    known_guids={b"{E7FC0AAA-D8DD-4ff2-B435-B0052E3B28F0}"}
    if direction==3:
        known_guids.update({b"{8C8BB7B0-CD50-49c6-ADE2-2E6F73E3F493}",b"{544708E1-2937-4e06-8B2A-2A56BE383860}",b"{83D96EDE-D951-4f75-9D14-F572638E17B3}"})
    try:
        validate_transition_resource(q,direction,TRANSITION_ID,"Dissolve",RESOURCE,known_guids)
    except ValueError:
        # Exact observed centered version omits the source field only.
        if direction!=3:
            raise
        without_source={k:v for k,v in RESOURCE.items() if k!="source"}
        validate_transition_resource(q,direction,TRANSITION_ID,"Dissolve",without_source,{b"{544708E1-2937-4e06-8B2A-2A56BE383860}"})


def validate_transition_resource(q,direction,identity,display,resource,known_guids):
    if (not isinstance(q,dict) or set(q)!={"display","id","includeTrimFrames","placeholder","placeholderStatus",
            "thisUId","tlBegin","tlEnd","type","userData","virtualTransitionId"}
            or q["id"]!=identity or q["virtualTransitionId"]!=identity or q["display"]!=display
            or type(q["type"]) is not int or q["type"]!=5 or q["includeTrimFrames"] is not False
            or q["placeholder"] is not False or type(q["placeholderStatus"]) is not int or q["placeholderStatus"]!=0):
        raise ValueError("Unmapped Filmora transition identity or settings")
    try:
        uuid.UUID(q["thisUId"])
    except (TypeError,ValueError,AttributeError) as exc:
        raise ValueError("Invalid transition occurrence UUID") from exc
    data={}
    if not isinstance(q["userData"],list) or len(q["userData"])!=4:
        raise ValueError("Unknown transition metadata")
    for row in q["userData"]:
        if (not isinstance(row,dict) or set(row)!={"key","data","size"} or type(row["key"]) is not int
                or row["key"] not in (3,8,12,80) or row["key"] in data or type(row["size"]) is not int
                or not 0<row["size"]<=4096 or not isinstance(row["data"],str) or len(row["data"])>8192):
            raise ValueError("Unknown transition metadata")
        try:
            value=base64.b64decode(row["data"],validate=True)
        except (ValueError,binascii.Error) as exc:
            raise ValueError("Malformed transition metadata") from exc
        if len(value)!=row["size"]:
            raise ValueError("Transition metadata size mismatch")
        data[row["key"]]=value
    if (data[3] not in {v.ljust(64,b"\0") for v in known_guids}
            or data[8]!=direction.to_bytes(4,"little") or data[80]!=b"\x01\0\0\0"
            or json.loads(data[12])!=resource):
        raise ValueError("Unmapped transition resource or direction")


def edge_dissolve_candidate(clip,profile,ticks_per_second):
    selected={key:clip[key] for key in FIELDS if key in clip}
    if not selected:
        return None
    if profile!=PROFILE:
        raise ValueError("Authored transition requires explicit comparison profile")
    start,end=clip["tlBegin"],clip["tlEnd"]
    if type(start) is not int or type(end) is not int or not 0<=start<end:
        raise ValueError("Invalid transition parent clock")
    points={start:1,end:1}
    windows={}
    receipts=[]
    for key in ("preTransition","postTransition"):
        if key not in selected:
            continue
        q=selected[key]
        pre=key=="preTransition"
        validate_standard_dissolve(q,1 if pre else 2)
        a,b=q["tlBegin"],q["tlEnd"]
        if (type(a) is not int or type(b) is not int or not start<=a<b<=end
                or (a!=start if pre else b!=end)):
            raise ValueError("Centered or non-edge transition needs a two-source mapping")
        windows[key]=(a,b)
        points.update({a:0,b:1} if pre else {a:1,b:0})
        receipts.append({"field":key,"display":q["display"],"transition_id":q["id"],"timeline_ticks":[a,b],
                         "payload_sha256":_digest(q)})
    if len(windows)==2 and windows["preTransition"][1]>windows["postTransition"][0]:
        raise ValueError("Overlapping clip-edge transitions are not mapped")
    native={"clock":"clip","envelope":{"keys":[{"time":str(Fraction(t-start,ticks_per_second)),"value":str(v)} for t,v in sorted(points.items())]}}
    return {"profile":PROFILE,"native":native,"transitions":receipts,"output_parity":"unverified",
            "comparison":"linear-alpha-to-current-backdrop"}


def _resource(number,name,*,sale,source,rate,smart=0,sub=0,resource_path=True):
    return {"id":number,"infoType":7,"is_custom":0,"smart_resource":smart,"sale_mode":sale,
            "source":source,"res_sub_type":sub,"res_type":2,**({"smart_res_relative_path":""} if resource_path else {}),"related_slug":"",
            "name":name,"resourceRate":rate,"user_string":{}}


OPTICAL_RESOURCES={
    "525A2F77-AE65-4D88-8E86-B2D25E63D4B3":("RGB Spin","rgb_spin",b"{D93F8FE9-AFD0-4613-BA4D-158DD0C2A29F}",
        _resource(59030370,"RGB_Spin",sale=1,source=5,rate=-1)),
    "A8A82DED-3417-46B3-A6F0-0EAE189F53BB":("Rotary Zoom","spin_zoom",b"{E0C20AEF-C84E-4960-86DD-8F51BE6D3AEF}",
        _resource(1925290,"Rotary_Zoom_478082",sale=1,source=5,rate=6)),
    "0F5A6C6F-8359-4ECD-B828-B5ACEF9155BE":("Phantom parallax zoom 02","phantom_in",b"{D8443497-1B93-470c-844B-787370043C6F}",
        _resource(1925310,"Phantom_parallax_zoom_in_672913",sale=1,source=5,rate=6,smart=1)),
    "DD893BBE-B3E6-4702-848B-27F44C9871C9":("ColourDistance","colour_distance",b"{7B193916-353B-492a-B624-3AC1DB3F8206}",
        _resource(39118,"Colour_Distance",sale=0,source=0,rate=-1)),
    "0987B8A4-3D48-4EFF-933C-4378A1F518FE":("Parallax Smooth Zoom In","cross_zoom",b"{1B35ACC9-6DB7-47df-8D8F-EB975D8D31B9}",
        _resource(1938550,"Parallax_Smooth_Zoom_In_822950",sale=0,source=5,rate=6,smart=1)),
}


# Explicit observed Dmitri resource versions, exact paired marker and direction.
# Native named optical comparisons only; no vendor shader is reproduced.
DMITRI_OPTICAL_RESOURCES={
    "332477CB-A441-4b5d-A2D4-BF842B7298B2":("morph","coverage_morph",[
        (2,b"{4306EC88-758D-459f-8CCC-F628E58A0A53}",_resource(39181,"Morph",sale=0,source=0,rate=-1))]),
    "C7C1627B-49C1-4863-B17F-A5D3DBD1FCDB":("Dissolve 02","soft_dissolve",[(2,b"{5AAFD23F-3C4D-4663-8E3C-5521247DEC1E}",_resource(1479502,"Dissolve_02",sale=1,source=5,rate=6))]),
    "8E84F124-DC5B-475B-A8B8-518393DB1AE4":("Fade Dissolve Up","rise_dissolve",[
        (1,b"{128B5D6F-4308-49e7-BEDA-8CBD60D6405C}",_resource(15734546,"Fade_Dissolve_Up",sale=1,source=0,rate=-1,sub=201)),
        (1,b"{54208C8D-4BE6-4f6c-9440-1F5CEDE2F47B}",_resource(15734546,"Fade_Dissolve_Up",sale=1,source=0,rate=6,sub=201)),
        (2,b"{54208C8D-4BE6-4f6c-9440-1F5CEDE2F47B}",_resource(15734546,"Fade_Dissolve_Up",sale=1,source=0,rate=6,sub=201)),
        (1,b"{624DAC77-6D34-4614-92EB-8473331ED63A}",_resource(15734546,"Fade_Dissolve_Up",sale=1,source=0,rate=-1,sub=201))]),
    "AF3B9CF3-CB2F-4FC4-A9C7-6A1A9CA8B5B7":("Blur Dissolve Transition","blur_dissolve",[
        (1,b"{E3D120A0-E49B-4912-B17F-1FDEAEA06440}",_resource(31011814,"Blur_Dissolve_Transition",sale=1,source=0,rate=6,sub=201)),
        (3,b"{5DD480ED-AF33-4adf-9648-A7A3F43051AC}",_resource(31011814,"Blur_Dissolve_Transition",sale=1,source=0,rate=-1,sub=201))]),
    "83039FFB-A8B2-470E-B8B0-5AF2383A28ED":("Fade Dissolve","soft_dissolve",[(1,b"{F8A88E5E-C543-4015-8E43-8F4F87F0B111}",_resource(15660294,"Fade_Dissolve",sale=1,source=0,rate=6,sub=201))]),
    "09009453-4474-4742-959D-1EA7EE351CCC":("dispersionblur","dispersion",[(2,b"{31B3488F-5E70-4b06-86F5-E30F7D3AD681}",_resource(39145,"Dispersion_Blur",sale=0,source=1,rate=-1))]),
    "CD7399B5-7AEB-4249-8474-5764398FECC9":("Epic Shockwave Pack Transition 06","shockwave",[(1,b"{E7B7D376-18FB-4d90-93F7-8D36CF6C182B}",_resource(2388572,"Epic_Shockwave_Pack_Transition_06",sale=1,source=1,rate=-1))]),
    "F6D14E9E-3C55-4A59-AB16-F3481F4A4E82":("Epic Shockwave Pack Transition 11","shockwave",[(2,b"{2E562212-752D-4e37-974A-33F18E42AFFE}",_resource(2388484,"Epic_Shockwave_Pack_Transition_11",sale=1,source=1,rate=-1))]),
    "9D40242C-9282-4BB3-9BFF-DBD6F4D82B6C":("Abstract Glass Transition 03","glass_pan",[(2,b"{D117613F-2C96-4c82-B195-0EC321EC1055}",_resource(1488542,"Abstract_Glass_Transition_03",sale=1,source=1,rate=6,resource_path=False))]),
    "CB8E0E8B-F4F1-4DDA-84BC-0F919258FDDD":("Exposure Zoom","exposure_zoom",[(2,b"{EB60B771-6880-42fd-9B31-192F48B44B26}",_resource(1872554,"Exposur_Zoom_165154",sale=1,source=5,rate=6))]),
    "29f23b28-0d38-2bd6-9fee-a8b6608e3e5c":("Floral Pack - Transition 1","petal",[(2,b"{8A07B511-D0AD-44c7-8D4C-42C049358C4C}",_resource(57660,"Floral_Transition_1",sale=0,source=1,rate=-1))]),
    "220BA8EC-80AC-4D0C-8AED-347B0A04CD7A":("Y2K Pink Star Transition 01","star_iris",[(3,b"{76E63E46-0D54-4db3-AA12-D0857484FF14}",_resource(6496654,"Y2K_Pink_Star_Transition_01",sale=1,source=0,rate=6))]),
    "3B49DBEE-9A15-4844-B613-E2C2497EA236":("fade_black","dip_black",[(2,b"{72C596CA-8B33-4094-BB15-7544980AAB3F}",_resource(39154,"Fade",sale=0,source=0,rate=-1))]),
    "94112611-4489-4716-B785-D1A78544DB15":("Color Dissolve 2","colour_distance",[(1,b"{C1923527-4136-4ad4-BE80-20EC02AC752F}",_resource(1653434,"2_Color_Dissolve_2",sale=1,source=0,rate=6))]),
    "04C6C71A-E9ED-466C-AA18-90A451309927":("Color Dissolve 1","colour_distance",[
        (2,b"{E5C10D99-DE25-4f6a-81FF-9BC6B9EF5E0D}",_resource(1668882,"2_Color_Dissolve_1",sale=0,source=0,rate=6)),
        (2,b"{605D028E-4BD2-4699-814C-CC8E9375D333}",_resource(1668882,"2_Color_Dissolve_1",sale=0,source=0,rate=6))]),
}


# The complete embedded recipe is fingerprinted, not executed or reconstructed.
# The two observed templates contain only the two source placeholders and
# optical effects. Versions with additional input assets remain unmapped.
PUSH_PULL_RESOURCE=_resource(58902666,"Quick_Push_And_Pull_Transition_01",sale=1,source=0,rate=4,smart=1,sub=203)
EMBEDDED_TRANSITIONS={
    "1cf3c11a713c4ee8751c046ebc6a9960d896ab8d321365e6da0444856be94b95":("push_pull",[
        (3,b"{4F82810F-D13F-4730-800E-CB9B3F165B8F}",PUSH_PULL_RESOURCE),
        (2,b"{4F82810F-D13F-4730-800E-CB9B3F165B8F}",PUSH_PULL_RESOURCE),
        (3,b"{96CD5D88-6154-4934-B25B-76B73B25E06E}",{**PUSH_PULL_RESOURCE,"resourceRate":-1}),
        (1,b"{96CD5D88-6154-4934-B25B-76B73B25E06E}",{**PUSH_PULL_RESOURCE,"resourceRate":-1})]),
    "31159b7abb8edbd08ad7750b464b55f0e9357df06cd9bacd0f614cc71d5e6a5e":("fast_blur_zoom",[
        (1,b"{69807CE3-A560-4aa2-A17C-0C0019932DA3}",_resource(30869518,"Fast_Blur_Zoom",sale=1,source=1,rate=-1))]),
}
VLOG_MASK_ID="B9DE5D35-4C24-489A-A656-822DB775B1AF"
VLOG_MASK_SHA256="5abce057405ea472654a0eeacf6e54906f06f23020dd9e33b98261aff639ed3c"
VLOG_MASK_GEOMETRY=(1920,1080,50,25)
VLOG_MASK_RESOURCE=_resource(119113,"My_Daily_Vlog_Vol2_Pack_Transition_02",sale=0,source=1,rate=-1)
VLOG_MASK_MARKER=b"{BA50249B-AFD3-4bcf-922A-9BC8FFCB480D}"
VLOG_MASK_DISPLAY="My Daily Vlog Vol2 Pack Transition 02_L0"
SFX_GLITCH_ID="3EFA3A80-BA33-4078-B112-C3788B4B86BD"
SFX_GLITCH_SHA256="953329b39b4349562201f20a71df8d172e345f855b4cf5cf6a36b2b24ba00baa"
SFX_GLITCH_RESOURCE={**_resource(34783374,"Glitch_SFX_02",sale=1,source=5,rate=-1),"res_type":98}
SFX_GLITCH_MARKER=b"{23C00CB1-3DBB-4572-9A35-7721C5418CBF}"
SFX_GLITCH_DISPLAY="SFX Trans Glitch 02"
DATA_SIGNAL_ID="61431FEB-3C24-4B8A-AEA9-08C424312E3F"
DATA_SIGNAL_AUX_SHA256="ec08a6bc3ef72b60a8710eac2bfac282d95bdce4d35f38839fe3e19f553479f0"
DATA_SIGNAL_RESOURCE=_resource(61704350,"Data_Signal_Crack",sale=1,source=1,rate=-1,sub=203)


def _embedded_optical_style(q,direction):
    raw=q.get("timeline_json_")
    if (q.get("id")!="" or q.get("display")!="" or type(q.get("timelineId")) is not int or not 0<q["timelineId"]<=1_000_000
            or not isinstance(raw,str) or not 1<=len(raw)<=65536 or _digest(raw) not in EMBEDDED_TRANSITIONS):
        raise ValueError("Unmapped embedded Filmora transition recipe")
    style,variants=EMBEDDED_TRANSITIONS[_digest(raw)]
    virtual=q.get("virtualTransitionId")
    try:
        uuid.UUID(virtual)
    except (ValueError,TypeError,AttributeError) as exc:
        raise ValueError("Invalid embedded transition occurrence identity") from exc
    standard={k:v for k,v in q.items() if k not in ("timelineId","timeline_json_")}
    standard["id"]=virtual
    for observed,marker,resource in variants:
        if observed!=direction:
            continue
        try:
            validate_transition_resource(standard,direction,virtual,"",resource,{marker})
            return style
        except ValueError:
            pass
    raise ValueError("Unmapped embedded transition resource version or direction")


def _signal_style(q,direction):
    from .filmora_basic import _userdata
    from ..io import parse_json
    data=_userdata(q["userData"])
    if (set(data)!={3,8,12,80,2002} or direction!=1
            or _digest(parse_json(data[2002].decode("utf-8")))!=DATA_SIGNAL_AUX_SHA256):
        raise ValueError("Unmapped signal transition resource chain or direction")
    standard={**q,"userData":[row for row in q["userData"] if row["key"]!=2002]}
    validate_transition_resource(standard,direction,DATA_SIGNAL_ID,"Data_Signal_Crack",
        DATA_SIGNAL_RESOURCE,
        {b"{507B66C3-1417-4eab-9B33-ADD00412C94D}"})
    return "signal_crack"


def _catalog_builtin_style(q,direction):
    from .filmora_catalog import BUILTIN_TRANSITIONS
    from .filmora_basic import _userdata
    eid=q.get("id")
    if eid not in BUILTIN_TRANSITIONS:
        raise ValueError("Unknown installed builtin transition")
    rid,slug,name,style=BUILTIN_TRANSITIONS[eid]
    data=_userdata(q["userData"])
    if set(data)!={3,8,12,80}:
        raise ValueError("Unmapped builtin transition metadata")
    resource=json.loads(data[12])
    if not isinstance(resource,dict):
        raise ValueError("Invalid builtin transition resource")
    # Actual installed .conf identity plus exact numeric catalogue ID/slug.
    # Only the standard source-backed declaration form is admitted. Unknown
    # controls or non-default resource flags must be inspected separately.
    required={"id","infoType","is_custom","smart_resource","sale_mode","res_sub_type","res_type",
              "related_slug","name","resourceRate","user_string"}
    if (set(resource)-required-{"smart_res_relative_path","source"} or not required<=set(resource)
            or type(resource["id"]) is not int or resource["id"]!=rid or resource["name"]!=slug
            or any(type(resource[k]) is not int for k in
                   ("infoType","is_custom","smart_resource","sale_mode","res_sub_type","res_type","resourceRate"))
            or (resource["infoType"],resource["is_custom"],resource["smart_resource"],resource["sale_mode"],
                resource["res_sub_type"],resource["res_type"])!=(7,0,0,0,0,2)
            or resource["resourceRate"] not in (-1,4,6)
            or resource["related_slug"]!="" or resource["user_string"]!={}
            or resource.get("smart_res_relative_path","")!=""
            or ("source" in resource and (type(resource["source"]) is not int or resource["source"] not in (0,1)))):
        raise ValueError("Unmapped builtin transition identity or resource settings")
    def normalized(value):
        return "".join(c for c in value.casefold() if c.isalnum())
    display=q.get("display")
    if not isinstance(display,str) or normalized(display) not in {normalized(name),normalized(slug)}:
        raise ValueError("Unmapped builtin transition display")
    marker=data[3].rstrip(b"\0")
    try:
        if not (marker.startswith(b"{") and marker.endswith(b"}") and len(marker)==38):
            raise ValueError("Invalid builtin transition template marker")
        uuid.UUID(marker[1:-1].decode("ascii"))
    except (ValueError,UnicodeError) as exc:
        raise ValueError("Invalid builtin transition template marker") from exc
    validate_transition_resource(q,direction,eid,display,resource,{marker})
    return style


def _is_optical(q):
    from .filmora_catalog import BUILTIN_TRANSITIONS
    return isinstance(q,dict) and (q.get("id") in OPTICAL_RESOURCES.keys()|DMITRI_OPTICAL_RESOURCES.keys()|BUILTIN_TRANSITIONS.keys()|{DATA_SIGNAL_ID,VLOG_MASK_ID,SFX_GLITCH_ID}
                                   or q.get("id")=="" and "timeline_json_" in q)


def _optical_style(q,direction):
    eid=q.get("id")
    if eid=="" and "timeline_json_" in q:
        return _embedded_optical_style(q,direction)
    if eid==DATA_SIGNAL_ID:
        return _signal_style(q,direction)
    if eid in DMITRI_OPTICAL_RESOURCES:
        display,style,variants=DMITRI_OPTICAL_RESOURCES[eid]
        for observed,marker,resource in variants:
            if direction!=observed:
                continue
            try:
                validate_transition_resource(q,direction,eid,display,resource,{marker})
                return style
            except ValueError:
                pass
        raise ValueError("Unmapped Dmitri optical transition resource version or direction")
    if eid not in OPTICAL_RESOURCES:
        return _catalog_builtin_style(q,direction)
    display,style,marker,resource=OPTICAL_RESOURCES[eid]
    validate_transition_resource(q,direction,eid,display,resource,{marker})
    return style


def _transition_candidate_core(clip,profile,ticks_per_second):
    if profile not in (CENTERED_PROFILE,OPTICAL_PROFILE):
        return edge_dissolve_candidate(clip,profile,ticks_per_second)
    q=clip.get("postTransition")
    cut=clip["tlEnd"]
    if not isinstance(q,dict) or not (type(q.get("tlBegin")) is int and type(q.get("tlEnd")) is int
            and q["tlBegin"]<cut<q["tlEnd"]):
        return edge_dissolve_candidate(clip,PROFILE,ticks_per_second)
    style="dissolve"
    if profile==OPTICAL_PROFILE and _is_optical(q):
        style=_optical_style(q,3)
    else:
        validate_standard_dissolve(q,3)
    a,b=q["tlBegin"],q["tlEnd"]
    if a<clip["tlBegin"] or abs(a+b-2*cut)>1:
        raise ValueError("Centered dissolve is not at the exact authored cut")
    rest={k:v for k,v in clip.items() if k!="postTransition"}
    edge=edge_dissolve_candidate(rest,PROFILE,ticks_per_second)
    if edge is not None and rest["preTransition"]["tlEnd"]>a:
        raise ValueError("Overlapping edge and centered dissolves are unsupported")
    return {"profile":profile,"native":edge["native"] if edge else None,"edge":edge,
            "centered":{"begin_ticks":a,"end_ticks":b,"cut_ticks":cut,"payload_sha256":_digest(q),"style":style},
            "comparison":f"native-{style}-hold-inward-trim-endpoints","output_parity":"unverified"}


def _glitch_sound(q,direction,assets):
    from pathlib import Path
    from . import pin
    from .filmora_audio_effects import authored_stage
    from ..audio_decode import verify_decoded_audio
    if direction!=2 or "paramList" not in q:
        raise ValueError("Unmapped Glitch SFX edge or gain")
    stage=authored_stage("volume",q["paramList"])
    if not -100<=Fraction(stage["controls"]["VolumeGain"])<=20:
        raise ValueError("Glitch SFX gain outside declared range")
    validate_transition_resource({k:v for k,v in q.items() if k!="paramList"},direction,SFX_GLITCH_ID,
                                 SFX_GLITCH_DISPLAY,SFX_GLITCH_RESOURCE,{SFX_GLITCH_MARKER})
    source_key=f"transition-audio:{SFX_GLITCH_ID}"
    decode_key=f"transition-audio-decode:{SFX_GLITCH_ID}"
    if not isinstance(assets,dict) or not {source_key,decode_key}<=set(assets):
        raise ValueError("Glitch SFX requires explicit local original audio and selected-stream decode receipt")
    try:
        original=pin(assets[source_key])
        if original["sha256"]!=SFX_GLITCH_SHA256:
            raise ValueError("Glitch SFX original fingerprint differs from installed resource")
        receipt_ref=pin(assets[decode_key])
        ref,_,decoded,receipt=verify_decoded_audio(receipt_ref,Path(assets[decode_key]).resolve().parent,original=original)
    except OSError as exc:
        raise ValueError("Glitch SFX local audio binding unavailable") from exc
    if (receipt["stream"]["index"]!=0 or receipt["stream"]["codec_name"]!="mp3"
            or receipt["decoded"]["sample_rate"]!=44100 or receipt["decoded"]["channels"]!=2):
        raise ValueError("Glitch SFX decoded stream identity differs")
    return {"original":original,"decoded":decoded,"decode_receipt":ref,
            "source_rate":receipt["decoded"]["sample_rate"],"source_samples":receipt["decoded"]["sample_count"],
            "gain_stage":stage,"policy":"fit-full-installed-audio-to-transition-varispeed-native-comparison",
            "output_parity":"unverified"}


def transition_candidate(clip,profile,ticks_per_second,*,assets=None):
    if profile!=OPTICAL_PROFILE:
        return _transition_candidate_core(clip,profile,ticks_per_second)
    rest=clip.copy()
    edges=[]
    sounds=[]
    for field in ("preTransition","postTransition"):
        q=rest.get(field)
        if not _is_optical(q):
            continue
        if q.get("id") in OPTICAL_RESOURCES.keys()-{"0987B8A4-3D48-4EFF-933C-4378A1F518FE"}:
            continue
        if field=="postTransition" and type(q.get("tlEnd")) is int and q["tlEnd"]>clip["tlEnd"]:
            continue  # centered optical resource is validated in the core
        pre=field=="preTransition"
        mask_fields={}
        sound=None
        from .filmora_energy_burst import is_energy_burst,energy_burst_candidate
        if is_energy_burst(q):
            mask_fields=energy_burst_candidate(q,1 if pre else 2,assets)
            style="compound_graph"
        elif q.get("id")==SFX_GLITCH_ID:
            sound=_glitch_sound(q,1 if pre else 2,assets)
            style="sfx_rgb_glitch"
        elif q.get("id")==VLOG_MASK_ID:
            from . import pin
            from ..pinned_overlay import validated_single
            direction=1 if pre else 2
            if direction!=2:
                raise ValueError("Unmapped Vlog mask direction")
            validate_transition_resource(q,direction,VLOG_MASK_ID,VLOG_MASK_DISPLAY,VLOG_MASK_RESOURCE,{VLOG_MASK_MARKER})
            binding=f"transition-mask:{VLOG_MASK_ID}"
            if not isinstance(assets,dict) or binding not in assets:
                raise ValueError(f"Explicit local transition mask binding required: {binding}")
            try:
                ref=pin(assets[binding])
            except OSError as exc:
                raise ValueError("Local transition mask asset unavailable") from exc
            if ref["sha256"]!=VLOG_MASK_SHA256:
                raise ValueError("Unrecognized Vlog transition mask fingerprint")
            ref,source=validated_single(ref,"rgb")
            if (source.width,source.height,source.frame_count,source.nominal_rate)!=VLOG_MASK_GEOMETRY:
                raise ValueError("Unexpected Vlog transition mask geometry")
            style="pinned_mask"
            mask_fields={"mask_asset":ref,"mask_channel":"red"}
        else:
            style=_optical_style(q,1 if pre else 2)
        a,b=q["tlBegin"],q["tlEnd"]
        if (type(a) is not int or type(b) is not int or not clip["tlBegin"]<=a<b<=clip["tlEnd"]
                or (a!=clip["tlBegin"] if pre else b!=clip["tlEnd"])):
            raise ValueError("Unmapped optical edge transition bounds")
        edges.append({"field":field,"style":style,"begin_ticks":a,"end_ticks":b,"payload_sha256":_digest(q),**mask_fields})
        if sound is not None:
            sounds.append({**sound,"begin_ticks":a,"end_ticks":b,"payload_sha256":_digest(q)})
        rest.pop(field)
    core=_transition_candidate_core(rest,profile,ticks_per_second)
    if not edges:
        return core
    if core is not None and core.get("native") is not None:
        # Promote ordinary edge opacity to a transparent-backdrop graph join
        # when another optical edge is present. Never apply both mechanisms.
        standard=core.get("edge") or core
        for row in standard["transitions"]:
            edges.append({"field":row["field"],"style":"dissolve","begin_ticks":row["timeline_ticks"][0],
                          "end_ticks":row["timeline_ticks"][1],"payload_sha256":row["payload_sha256"]})
        core={**core,"native":None}
    result=core or {"profile":profile,"native":None,"output_parity":"unverified"}
    windows=[(q["begin_ticks"],q["end_ticks"]) for q in edges]
    if result.get("centered"):
        q=result["centered"]
        windows.append((q["begin_ticks"],q["end_ticks"]))
    windows.sort()
    if any(a[1]>b[0] for a,b in zip(windows,windows[1:])):
        raise ValueError("Source transition windows overlap")
    return {**result,"optical_edges":edges,"edge_comparison":"native-optical-transition-to-transparent-backdrop",
            **({"transition_audio":sounds} if sounds else {})}


def group_centered_dissolves(rows,candidates,canvas,ticks):
    """Collapse each connected same-track dissolve chain into one native group."""
    def source_mode(row):
        source=row[4]
        mode=source.get("blend_mode","normal")
        if source.get("type") not in ("image-clip","video-clip") or not isinstance(mode,str) or mode not in BLEND_MODES:
            raise ValueError("Source transition needs a source-backed clip with supported blend")
        return mode

    groups=[]
    receipts=[]
    for track in sorted({row[2] for row in rows}):
        track_rows=sorted((r for r in rows if r[2]==track),key=lambda r:(r[0],r[3]))
        i=0
        while i<len(track_rows):
            chain=[track_rows[i]]
            declarations=[]
            while True:
                first=chain[-1]
                candidate=candidates.get((track,first[3])) or {}
                q=candidate.get("centered")
                if q is None:
                    break
                j=i+len(chain)
                if j>=len(track_rows):
                    raise ValueError("Centered dissolve has no adjacent incoming clip")
                second=track_rows[j]
                if not (first[1]==second[0]==q["cut_ticks"] and first[0]<=q["begin_ticks"]<first[1]<q["end_ticks"]<=second[1]):
                    raise ValueError("Centered dissolve bounds do not match the adjacent clip pair")
                if source_mode(first)!=source_mode(second):
                    raise ValueError("Centered dissolve requires a shared source blend mode")
                incoming=candidates.get((track,second[3])) or {}
                if incoming.get("native") is not None:
                    raise ValueError("Incoming clip has another authored edge effect; composition unverified")
                if declarations and q["begin_ticks"]<declarations[-1]["end_ticks"]:
                    raise ValueError("Centered dissolve windows overlap")
                declarations.append({"from":f"source-{first[3]}","to":f"source-{second[3]}",
                    "begin_ticks":q["begin_ticks"],"end_ticks":q["end_ticks"],"outside_trim":"hold-inward-endpoint",
                    **({"style":q["style"]} if q.get("style","dissolve")!="dissolve" else {})})
                chain.append(second)
            for row in chain:
                candidate=candidates.get((track,row[3])) or {}
                for q in candidate.get("optical_edges",[]):
                    source_mode(row)
                    label=f"source-{row[3]}"
                    pre=q["field"]=="preTransition"
                    declarations.append({"from":None if pre else label,"to":label if pre else None,
                        "begin_ticks":q["begin_ticks"],"end_ticks":q["end_ticks"],"outside_trim":"transparent-backdrop","style":q["style"],
                        **{key:q[key] for key in ("mask_asset","mask_channel","compound_recipe") if key in q}})
            declarations.sort(key=lambda q:q["begin_ticks"])
            if any(a["end_ticks"]>b["begin_ticks"] for a,b in zip(declarations,declarations[1:])):
                raise ValueError("Source transition windows overlap")
            if not declarations:
                groups.append(chain[0])
            else:
                begin,end=chain[0][0],chain[-1][1]
                mode=source_mode(chain[0])
                # Transition the isolated, straight-RGBA source surfaces first;
                # the same authored blend applies once to the containing backdrop.
                # Do not blend either source against a transparent intermediate.
                children=[{"id":f"source-{r[3]}",**r[4],**({"blend_mode":"normal"} if mode!="normal" else {})} for r in chain]
                layer={"type":"timeline-group","ticks_per_second":ticks,"timeline_start":begin,"timeline_end":end,
                    "source_in":begin,"source_out":end,"source_duration_ticks":end,"source_size":list(canvas),
                    "geometry":{"fit":"exact"},"layers":children,
                    "source_dissolves":declarations,**({"blend_mode":mode} if mode!="normal" else {})}
                groups.append((begin,end,track,chain[0][3],layer))
                receipts.append({"track_index":track,"clip_indices":[r[3] for r in chain],"source_dissolves":declarations,
                    **({"blend_mode":mode,"blend_policy":"isolated-transition-then-shared-backdrop-comparison"} if mode!="normal" else {})})
            i+=len(chain)
    return groups,receipts
