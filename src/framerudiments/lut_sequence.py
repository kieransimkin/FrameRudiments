"""Bounded clip-clock sequences of existing local color tables."""
from fractions import Fraction
from pathlib import Path
from PIL import Image

from .io import file_ref, number
from .keyframes import exact_rational

ENCODINGS = {"tiled-64-row-major-rgb":"RGB","tiled-64-row-major-rgba-opaque":"RGBA"}


def prepare_lut_sequence(stage, project=None):
    """Validate the pins and image headers, without loading every 3D table."""
    if (not isinstance(stage,dict) or set(stage)!={"optic","frames","rate","clock","optic_mix"}
            or stage["optic"]!="pinned_lut_sequence" or stage["clock"]!="clip_loop"
            or not isinstance(stage["frames"],list) or not 1<=len(stage["frames"])<=500):
        raise ValueError("Pinned LUT sequence requires bounded frames and explicit clip clock")
    rate=exact_rational(stage["rate"],"LUT sequence frame rate")
    if not 0<rate<=240:
        raise ValueError("LUT sequence rate outside bounds")
    number(stage["optic_mix"],"LUT sequence mix",minimum=0,maximum=1)
    frames=[]
    for row in stage["frames"]:
        if not isinstance(row,dict) or set(row)!={"asset","encoding"} or row["encoding"] not in ENCODINGS:
            raise ValueError("LUT sequence needs an explicit per-frame encoding")
        ref=project.ref(row["asset"]) if project is not None else file_ref(row["asset"],Path.cwd())
        with Image.open(ref["path"]) as im:
            if im.format!="PNG" or im.size!=(512,512) or im.mode!=ENCODINGS[row["encoding"]] or getattr(im,"n_frames",1)!=1:
                raise ValueError("LUT sequence frame geometry or encoding differs")
            if im.mode=="RGBA" and im.getchannel("A").getextrema()!=(255,255):
                raise ValueError("LUT sequence RGBA frame must be opaque")
        frames.append({"asset":{k:ref[k] for k in ("path","sha256")},"encoding":row["encoding"]})
    return {**stage,"frames":frames,"rate":str(rate)}


def sample_lut_sequence(stage, seconds):
    """Sample one pinned 3D table; a regular effect-graph LUT node renders it."""
    if not isinstance(seconds,Fraction):
        raise ValueError("LUT sequence sampling requires exact clip seconds")
    ordinal=int(max(Fraction(0),seconds)*Fraction(stage["rate"]))%len(stage["frames"])
    return {"optic":"pinned_lut",**stage["frames"][ordinal],"optic_mix":stage["optic_mix"]}
