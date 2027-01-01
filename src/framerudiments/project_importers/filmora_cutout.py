"""Explicit still cutout comparison backed by the actual authored static mask."""
import base64
import zlib
from math import isfinite
from .filmora_basic import _digest
from .filmora_ivos import decode_ivos, MAX_MASK_BYTES
from ..io import parse_json
from . import pin

PROFILE = "ivos-still-neon-glow-comparison"


def active_cutout_candidate(clip, data, source_archive, profile):
    if profile != PROFILE:
        raise ValueError("Active source cutout requires native mask rendering and an explicit preset comparison profile")
    if source_archive is None:
        raise ValueError("Active source cutout requires the original archive")
    state = parse_json(clip["intelligenceSegmentSerializeToJson"])
    required = {"version":"2.0", "enable":True, "invert_mask":False, "color_r":85, "color_g":229,
                "color_b":197, "color_a":127, "working_mode":2, "preview_mode":1, "fr.den":1,
                "fr.num":60, "fr.duration":166667}
    other = {"feather", "boarder", "inpoint", "outpoint", "current_inpoint", "current_outpoint",
             "interactive_infos", "section_infos"}
    if (not isinstance(state,dict) or set(state)!=set(required)|other
            or any(_digest(state[k])!=_digest(v) for k,v in required.items())
            or any(type(state[k]) not in (int,float) or not isfinite(state[k]) or not 0<=state[k]<=64 for k in ("feather","boarder"))
            or any(type(state[k]) is not int for k in ("inpoint","outpoint","current_inpoint","current_outpoint"))
            or state["inpoint"]!=clip["inPoint"] or state["outpoint"]!=clip["outPoint"]
            or state["current_inpoint"]!=state["inpoint"] or state["current_outpoint"]!=state["outpoint"]):
        raise ValueError("Unknown active cutout controls")
    pixels,receipt=decode_ivos(source_archive,clip["maskFileName"])
    if receipt["flag"]!=1:
        raise ValueError("Active cutout conflicts with stored mask flag")
    infos=state["interactive_infos"]
    sections=state["section_infos"]
    if not isinstance(infos,list) or len(infos)!=1 or not isinstance(sections,list) or len(sections)>4096:
        raise ValueError("Cutout must have one static source result")
    row=infos[0]
    empty={"width":0,"height":0,"pitch":0,"data_size":0}
    if (not isinstance(row,dict) or set(row)!={"time","source_time","update_cnt","result_cnt","status","positive","negative","result"}
            or type(row["time"]) is not int or row["time"]!=state["inpoint"] or type(row["source_time"]) is not int or row["source_time"]!=0
            or type(row["update_cnt"]) is not int or row["update_cnt"]!=2 or type(row["result_cnt"]) is not int or row["result_cnt"]!=2
            or type(row["status"]) is not int or row["status"]!=3 or _digest(row["positive"])!=_digest(empty) or _digest(row["negative"])!=_digest(empty)):
        raise ValueError("Unknown static cutout result metadata")
    result=row["result"]
    if (not isinstance(result,dict) or set(result)!={"width","height","pitch","data_size","base64"}
            or any(type(result[k]) is not int for k in ("width","height","pitch","data_size"))
            or (result["width"],result["height"],result["pitch"])!=(receipt["width"],receipt["height"],receipt["stride"])
            or result["pitch"]!=result["width"] or not 0<result["data_size"]<=MAX_MASK_BYTES or not isinstance(result["base64"],str)):
        raise ValueError("Invalid duplicate cutout raster")
    raw=base64.b64decode(result["base64"],validate=True)
    dec=zlib.decompressobj()
    try:
        duplicate=dec.decompress(raw,len(pixels)+1)
    except zlib.error as exc:
        raise ValueError("Invalid duplicate cutout compression") from exc
    if len(raw)!=result["data_size"] or not dec.eof or dec.unused_data or dec.unconsumed_tail or duplicate!=pixels:
        raise ValueError("Interactive mask differs from the exact IVOS alpha")
    for section in sections:
        if (not isinstance(section,dict) or set(section)!={"begin","end","direction","status"}
                or any(type(v) is not int for v in section.values()) or section["direction"]!=0 or section["status"]!=0
                or not state["inpoint"]<=section["begin"]<section["end"]<=state["outpoint"]):
            raise ValueError("Unknown cutout section metadata")
    metadata=parse_json(data[30316].decode("utf-8"))
    if not isinstance(metadata,dict) or set(metadata)!={"smart_cutout"} or not isinstance(metadata["smart_cutout"],str):
        raise ValueError("Unknown active cutout preset metadata")
    preset=parse_json(metadata["smart_cutout"])
    expected={"effect_payment_attri":"free","effect_slug_name":"Neon_Border","panel_effect_module":"smart_cutout",
              "primary_category":"subject_smart_cutout_preset","primary_category_id":809530,"res_id":"59908162",
              "second_category":"","second_category_id":0,"third_category":"","third_category_id":0}
    if _digest(preset)!=_digest(expected):
        raise ValueError("Unmapped smart cutout preset")
    # Explicit static comparison, NOT the vendor's dynamic accumulated afterimage.
    # Source matte controls are interpreted in source pixels, with independently
    # verified stored bytes. Preset defaults seen in installed manifest: RGB
    # 249,30,78, enhance 3.5, alpha 50. The temporal shader is not reproduced.
    matte={"asset":pin(source_archive),"encoding":"filmora-ivos-v5","member":clip["maskFileName"],
           "member_sha256":receipt["member_sha256"],"alpha_sha256":receipt["alpha_sha256"],
           "expand":state["boarder"],"feather":state["feather"],"invert":False}
    style={"style_type":"outer_glow","style_color":"#f91e4e","style_width":3.5,"style_blur":3.5,"style_strength":.5}
    return {"policy":PROFILE,"mask":receipt,"interactive_alpha_identical":True,"state_sha256":_digest(state),
            "preset_sha256":_digest(preset),"raw_controls":{"boarder":state["boarder"],"feather":state["feather"]},
            "preset_comparison":"static-native-outer-glow-not-vendor-dynamic-afterimage","native_matte":matte,
            "native_style":style,"output_parity":"unverified"}
