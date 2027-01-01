"""Explicit Filmora source UUID / stream token to decoded local audio binding."""
from pathlib import Path

from ..io import read_json, fields
from ..audio_decode import verify_decoded_audio

SCHEMA="framerudiments.filmora-audio-stream-map.v1"


def stream_bindings(path):
    path=Path(path).resolve(strict=True)
    data=read_json(path)
    fields(data,{"schema","bindings"},"Filmora audio stream map")
    if data.get("schema")!=SCHEMA or not isinstance(data.get("bindings"),list) or not 1<=len(data["bindings"])<=128:
        raise ValueError("Invalid Filmora audio stream map")
    result={}
    for row in data["bindings"]:
        fields(row,{"source_uuid","filmora_stream_id","container_stream_index","decode_receipt"},"audio stream binding")
        if (not isinstance(row.get("source_uuid"),str) or not row["source_uuid"]
                or type(row.get("filmora_stream_id")) is not int or row["filmora_stream_id"] not in (0,1)
                or type(row.get("container_stream_index")) is not int or not 0<=row["container_stream_index"]<=4095):
            raise ValueError("Invalid Filmora stream identifier")
        key=(row["source_uuid"],row["filmora_stream_id"])
        if key in result:
            raise ValueError("Duplicate Filmora audio stream binding")
        result[key]=(row,path.parent)
    return result


def resolve_stream(bindings, source_uuid, stream_id, original, resource=None):
    key=(source_uuid,stream_id)
    if key not in bindings:
        raise ValueError("Embedded audio needs an explicit source/stream decode receipt")
    row,base=bindings[key]
    ref,_,decoded,receipt=verify_decoded_audio(row["decode_receipt"],base,original=original)
    if receipt["stream"]["index"]!=row["container_stream_index"]:
        raise ValueError("Mapped container stream index differs from exact decode receipt")
    declaration=None
    if resource and "audStreamInfo" in resource:
        rows=resource["audStreamInfo"]
        if not isinstance(rows,list):
            raise ValueError("Invalid Filmora declared embedded audio inventory")
        matches=[x for x in rows if isinstance(x,dict) and x.get("audStreamId")==stream_id]
        if len(matches)!=1:
            raise ValueError("Missing or ambiguous Filmora declared embedded audio stream")
        row=matches[0]
        declaration={"sample_rate":row.get("sampleRate"),"channels":row.get("channels")}
        if (declaration["sample_rate"],declaration["channels"])!=(receipt["decoded"]["sample_rate"],receipt["decoded"]["channels"]):
            raise ValueError("Embedded decode rate/layout differs from Filmora declared stream")
    return decoded,ref,{"source_uuid":source_uuid,"filmora_stream_id":stream_id,
                        "container_stream_index":row["container_stream_index"],
                        "original_sha256":original["sha256"],"decode_receipt_sha256":ref["sha256"],
                        "decoded_sha256":decoded["sha256"],"stream":receipt["stream"],
                        "policy":receipt["policy"],"declared_audio":declaration,"output_parity":"unverified"}
