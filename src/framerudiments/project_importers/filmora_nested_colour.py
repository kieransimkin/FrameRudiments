"""Native color signal, tensor, curve and pinned LUT comparison routes."""
from ..effect_graph import EffectGraph
from ..tone_curves import validate_tone_curves

IDENTITIES={
    "HDRToSDR":("Data/HDRToSDR.conf","823faef6-9b7e-40a9-aac2-c902a072f5b5"),
    "SDRToHDR":("Data/SDRToHDR.conf","efb44219-2e30-4eaa-8c99-633819a0e27a"),
    "Tensor Flow Map":("Data/Tensor Flow Map.conf","C1501C3A-0895-4361-B242-9B43E36B13AA"),
    "LutProcess":("Data/LutProcess.conf","905A096A-F23D-4385-A6BC-64D086E7BB31"),
    "generate_lut":("generate_lut.conf","71C2D3C0-E2BF-43C3-AFA3-BC04C11E68F4"),
}


def colour_graph(name,d,controls):
    controls={} if controls is None else controls
    if not isinstance(controls,dict):
        raise ValueError("Colour reference controls must be an object")
    if name in ("HDRToSDR","SDRToHDR"):
        allowed={"transfer","primaries","white_nits","peak_nits","hlg_gamma","tone_map"}
        if set(controls)-allowed or not {"transfer","primaries","white_nits"}<=set(controls):
            raise ValueError("Explicit transfer, primaries and white_nits required; vendor enums unverified")
        effect={"type":"raster_effect","raster_type":"hdr_to_sdr_preview" if name=="HDRToSDR" else "sdr_to_hdr_preview",
                "hdr_transfer":controls["transfer"],"hdr_primaries":controls["primaries"],
                "hdr_white_nits":controls["white_nits"],"hdr_peak_nits":controls.get("peak_nits",d["MaxCLL"]),
                "hdr_hlg_gamma":controls.get("hlg_gamma",1.2),"hdr_tone_map":controls.get("tone_map","reinhard")}
    elif name=="Tensor Flow Map":
        if controls or d["GetEFG"]!=0:
            raise ValueError("Unverified alternate vendor orientation mode")
        effect={"type":"raster_effect","raster_type":"structure_tensor","tensor_sigma":d["tensor_sigma"]}
    elif name=="LutProcess":
        if set(controls)!={"lut_asset","lut_encoding"}:
            raise ValueError("Explicit digest-pinned local LUT and encoding required")
        effect={"type":"pinned_lut","lut_asset":controls["lut_asset"],"lut_encoding":controls["lut_encoding"],
                "mix":d["Filter"]/100}
    else:
        if set(controls)!={"curves"}:
            raise ValueError("Explicit native curve knots and handles required")
        curves=validate_tone_curves(controls["curves"])
        if any(len(spec["knots"])!=d["pointsNums"] for spec in curves["channels"].values()):
            raise ValueError("Curve knot count must match observed installed generator")
        effect={"type":"optical","optic":"tone_curves","optic_curves":curves}
    graph={"nodes":[{"id":"a","type":"source"},{"id":"result","inputs":["a"],**effect}],"output":"result"}
    EffectGraph(graph)
    return graph
