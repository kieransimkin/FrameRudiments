"""Pinned local 3D LUTs using the same native Pillow trilinear cube sampler."""
from functools import lru_cache
from hashlib import sha256
from math import isfinite
from pathlib import Path
import re

from PIL import Image, ImageFilter

MAX_LUT_BYTES=16*1024*1024
EXTENDED_DISPLAY_CUBE="cube-3d-red-fastest-extended-display"
LUT_ENCODINGS={"cube-3d-red-fastest",EXTENDED_DISPLAY_CUBE,"tiled-64-row-major-rgb","tiled-64-row-major-rgba-opaque",
               "rgb-curve-256x1","rgb-curve-256x3-row-rgb"}


def _identity(path):
    st=path.stat()
    if not path.is_file() or not 0<st.st_size<=MAX_LUT_BYTES:
        raise ValueError("Invalid or oversized local LUT asset")
    return st.st_size,st.st_mtime_ns,st.st_ctime_ns


def load_lut(ref,encoding):
    if (not isinstance(ref,dict) or set(ref)!={"path","sha256"} or not isinstance(ref["path"],str)
            or not isinstance(ref["sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",ref["sha256"])):
        raise ValueError("LUT requires an exact pinned local file")
    p=Path(ref["path"]).resolve(strict=True)
    return _load(str(p),ref["sha256"],encoding,_identity(p))


@lru_cache(maxsize=2)
def _load(path,digest,encoding,identity):
    p=Path(path)
    raw=p.read_bytes()
    if sha256(raw).hexdigest()!=digest or _identity(p)!=identity:
        raise ValueError("Pinned LUT asset changed")
    if encoding in ("cube-3d-red-fastest",EXTENDED_DISPLAY_CUBE):
        # Explicit nonnegative extended signal table. Retain its over-range
        # vertices through interpolation; the RGB8 display saturates only
        # the resulting output. This is not a floating HDR mastering path.
        upper=2 if encoding==EXTENDED_DISPLAY_CUBE else 1
        size=None
        values=[]
        seen=set()
        for line in raw.decode("utf-8-sig").splitlines():
            line=line.strip()
            if not line or line.startswith("#"):
                continue
            parts=line.split()
            key=parts[0]
            if key in ("TITLE","LUT_3D_SIZE","DOMAIN_MIN","DOMAIN_MAX"):
                if key in seen or values:
                    raise ValueError("Duplicate or misplaced cube header")
                seen.add(key)
                if key=="TITLE":
                    if not re.fullmatch(r'TITLE\s+"[^"\r\n]*"',line):
                        raise ValueError("Invalid cube title")
                elif key=="LUT_3D_SIZE":
                    if len(parts)!=2 or not parts[1].isdigit() or not 2<=int(parts[1])<=65:
                        raise ValueError("Cube size must be 2..65")
                    size=int(parts[1])
                elif len(parts)!=4 or tuple(map(float,parts[1:]))!=((0.,)*3 if key=="DOMAIN_MIN" else (1.,)*3):
                    raise ValueError("Only unit-domain 3D cubes are supported")
                continue
            if size is None or len(parts)!=3 or len(values)>=size**3*3:
                raise ValueError("Invalid cube RGB row or missing 3D size")
            row=list(map(float,parts))
            if any(not isfinite(v) or not 0<=v<=upper for v in row):
                raise ValueError("Cube output outside bounded "+("extended display" if upper==2 else "normalized RGB"))
            values.extend(row)
        if size is None or len(values)!=size**3*3:
            raise ValueError("Cube row count differs from declared size")
    elif encoding in ("tiled-64-row-major-rgb","tiled-64-row-major-rgba-opaque"):
        from io import BytesIO
        import numpy as np
        with Image.open(BytesIO(raw)) as image:
            expected="RGB" if encoding=="tiled-64-row-major-rgb" else "RGBA"
            if image.format!="PNG" or image.mode!=expected or image.size!=(512,512) or getattr(image,"n_frames",1)!=1:
                raise ValueError("64-step tiled LUT requires an explicit single 512x512 RGB/RGBA PNG")
            if expected=="RGBA" and image.getchannel("A").getextrema()!=(255,255):
                raise ValueError("Tiled RGBA LUT must be fully opaque")
            # Blue slices in row-major tiles, green rows, red columns.
            with image.convert("RGB") as rgb:
                values=(np.asarray(rgb,dtype=np.float32).reshape(8,64,8,64,3).transpose(0,2,1,3,4).reshape(-1)/255).tolist()
            size=64
    elif encoding in ("rgb-curve-256x1","rgb-curve-256x3-row-rgb"):
        from io import BytesIO
        height=1 if encoding=="rgb-curve-256x1" else 3
        with Image.open(BytesIO(raw)) as image:
            if image.format not in ("PNG","BMP") or image.mode not in ("RGB","RGBA","P") or image.size!=(256,height) or getattr(image,"n_frames",1)!=1:
                raise ValueError("RGB curve requires a single explicitly sized 256x1 or 256x3 image")
            with image.convert("RGBA") as rgba:
                if rgba.getchannel("A").getextrema()!=(255,255):
                    raise ValueError("RGB LUT curve must be fully opaque")
                # Independent per-channel lookup, with an explicit common
                # row or R/G/B rows. The graph applies alpha/mix as for 3D.
                return tuple(rgba.getpixel((x,0 if height==1 else ch))[ch] for ch in range(3) for x in range(256))
    else:
        raise ValueError("Unknown local LUT encoding")
    return ImageFilter.Color3DLUT(size,values)


def render_lut(image,ref,encoding,mix=1):
    if type(mix) not in (int,float) or not isfinite(mix) or not 0<=mix<=1:
        raise ValueError("Invalid LUT mix")
    if image.mode!="RGBA":
        raise ValueError("Native LUT requires straight RGBA")
    lut=load_lut(ref,encoding)
    if not mix:
        return image.copy()
    with image.convert("RGB") as rgb,(rgb.point(lut) if isinstance(lut,tuple) else rgb.filter(lut)) as graded:
        result=(graded.copy() if mix==1 else Image.blend(rgb,graded,mix)).convert("RGBA")
        result.putalpha(image.getchannel("A"))
    return result


LUT_NODE_FIELDS = {"lut_asset", "lut_encoding"}


def validate_lut_node(node, *, asset_base=None):
    """Resolve a digest-pinned LUT without guessing an encoding or a path base."""
    if set(node) - {"id", "type", "inputs", "opacity", "mix", *LUT_NODE_FIELDS}:
        raise ValueError("Unknown pinned LUT node property")
    ref = node.get("lut_asset")
    if not isinstance(ref, dict) or set(ref) != {"path", "sha256"} or not isinstance(ref["path"], str):
        raise ValueError("Pinned LUT node needs a local asset reference")
    path = Path(ref["path"])
    if not path.is_absolute():
        if asset_base is None:
            raise ValueError("Relative LUT asset needs a project base")
        path = Path(asset_base) / path
    ref = {**ref, "path": str(path.resolve(strict=True))}
    mix = node.get("mix", 1)
    if type(mix) not in (int, float) or not isfinite(mix) or not 0 <= mix <= 1:
        raise ValueError("Invalid LUT mix")
    encoding = node.get("lut_encoding")
    if encoding not in LUT_ENCODINGS:
        raise ValueError("Unknown local LUT encoding")
    load_lut(ref, encoding)
    return {**node, "lut_asset": ref}


def prepare_project_lut_assets(project, spec):
    """Register graph LUT pins in the normal project input ledger."""
    from copy import deepcopy
    if not isinstance(spec, dict) or not isinstance(spec.get("nodes"), list):
        return spec
    if not any(isinstance(n, dict) and n.get("type") == "pinned_lut" for n in spec["nodes"]):
        return spec
    prepared = deepcopy(spec)
    for i, node in enumerate(prepared["nodes"]):
        if isinstance(node, dict) and node.get("type") == "pinned_lut":
            node = validate_lut_node(node, asset_base=project.base)
            ref = project.ref(node["lut_asset"])
            prepared["nodes"][i] = {**node, "lut_asset": {"path": ref["path"], "sha256": ref["sha256"]}}
    return prepared
