"""Explicit comparison candidates for observed Filmora source interpolation.

The editor's numeric token is not independently decoded; native floor and
linear blend are competing comparison hypotheses, not vendor parity.
"""
from urllib.parse import urlsplit,unquote

from .filmora_basic import _digest

PROFILES=("token3-floor-comparison","token3-linear-blend-comparison","token3-optical-flow-comparison")
FIELDS={"frameInterpType","proxyFilename"}


def interpolation_candidate(clip,profile):
    selected={k:clip[k] for k in FIELDS if k in clip}
    if not selected:
        return None
    if profile not in PROFILES:
        raise ValueError("Frame interpolation/proxy metadata needs an explicit comparison profile")
    token=selected.get("frameInterpType")
    if "frameInterpType" in selected and (type(token) is not int or token!=3):
        raise ValueError("Unknown Filmora frame interpolation token")
    if "proxyFilename" in selected:
        raw=selected["proxyFilename"]
        if not isinstance(raw,str) or not 1<=len(raw)<=32768 or "\0" in raw:
            raise ValueError("Invalid declared Filmora proxy URI")
        uri=urlsplit(raw)
        path=unquote(uri.path)
        if (uri.scheme!="file" or uri.query or uri.fragment or uri.netloc
                or not path.startswith("/") or ".." in path.replace("\\","/").split("/") or "\0" in path):
            raise ValueError("Unmapped Filmora proxy URI")
    mode=dict(zip(PROFILES,("floor","linear-blend","optical-flow")))[profile] if token is not None else None
    return {"profile":profile,"payload_sha256":_digest(selected),"frame_interpolation_token":token,
            "native":mode,"proxy_declared":"proxyFilename" in selected,"proxy_opened":False,
            "source_policy":"explicit-original-media-map","output_parity":"unverified"}
