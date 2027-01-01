"""Installed six CurveColor descriptor comparisons using the existing WFP/native HSL engine."""
from hashlib import sha256
from math import isfinite

from ..io import parse_json
from ..hue_curves import validate_hue_curves
from ..effect_graph import EffectGraph
from .filmora_catalog_assets import _relative_file,_within,MAX_DESCRIPTOR
from .filmora_huecurve import _curve

IDENTITIES = {'cc_hue2hue': ('cc_hue2hue.conf', 'BA04D9DE-9939-434A-9180-A7D7BCCCDB8B', 'hue_hue'), 'cc_hue2lum': ('cc_hue2lum.conf', '8017295A-2EFB-4D39-B4CE-9A5C6110C452', 'hue_lum'), 'cc_hue2sat': ('cc_hue2sat.conf', 'EBB03609-7B60-4959-A598-5ABBBC3AADDC', 'hue_sat'), 'cc_lum2sat': ('cc_lum2sat.conf', '2996B7E9-E4B4-4CB8-848E-232C2EA8E6B9', 'lum_sat'), 'cc_sat2lum': ('cc_sat2lum.conf', 'DF200A7E-8A4E-45F3-867A-A473481BD7E3', 'sat_lum'), 'cc_sat2sat': ('cc_sat2sat.conf', '9DDD643A-AD41-443D-B118-5D5F36BD549B', 'sat_sat')}
AXES=("xLBound","xUBound","xStep","yLBound","yUBound","yStep")


def inspect_curve(folder,name):
    try:
        filename,guid,channel=IDENTITIES[name]
        path=_relative_file(folder,filename,{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc.get("GUID")!=guid or doc.get("NAME")!=name:
            return None
        params=doc["PARAMS"]
        if not isinstance(params,list) or len(params)!=6 or {p.get("NAME") for p in params}!=set(AXES):
            return None
        axes={}
        for p in params:
            if p["TYPE"]!="float" or any(type(p[k]) not in (int,float) or not isfinite(p[k]) for k in ("DEFAULT","MIN","MAX")):
                return None
            if not p["MIN"]<=p["DEFAULT"]<=p["MAX"]:
                return None
            axes[p["NAME"]]={k.lower():p[k] for k in ("DEFAULT","MIN","MAX")}
        return {"kind":"installed-cross-hsl-curve","channel":channel,"guid":guid,
                "descriptor_sha256":sha256(raw).hexdigest(),"axis_metadata":axes,
                "authored_curve_present":False,"comparison_scope":"existing-native-hsl-bezier"}
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        return None


def curve_graph(row,*,install_root,visual_controls):
    recipe=row["curve_recipe"]
    if inspect_curve(_within(install_root,row["location"]),row["name"])!=recipe:
        raise ValueError("Installed CurveColor descriptor changed since catalogue audit")
    if not isinstance(visual_controls,dict) or set(visual_controls) not in ({"native_curve"},{"curve_record"},{"neutral"}):
        raise ValueError("Explicit authored native curve, WFP curve record or neutral comparison required")
    channel=recipe["channel"]
    if "neutral" in visual_controls:
        if visual_controls["neutral"] is not True:
            raise ValueError("Neutral curve must be explicitly true")
        native={"channels":{}}
    else:
        entry=visual_controls.get("native_curve") if "native_curve" in visual_controls else _curve(channel,visual_controls["curve_record"])
        if entry is None:
            raise ValueError("No authored curve supplied; choose explicit neutral comparison")
        native=validate_hue_curves({"channels":{channel:entry}})
    graph={"nodes":[{"id":"a","type":"source"},{"id":"curve","type":"optical","inputs":["a"],
                    "optic":"hue_curves","optic_amount":1,"optic_hue_curves":native}],"output":"curve"}
    EffectGraph(graph)
    return graph
