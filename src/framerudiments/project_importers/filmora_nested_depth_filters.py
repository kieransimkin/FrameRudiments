"""Actual descriptor comparisons using native filters and explicit depth/mask DAG inputs."""
from ..effect_graph import EffectGraph


def depth_filter_graph(name,d,source_matte,visual_controls):
    controls={} if visual_controls is None else visual_controls
    permitted={"focus_plane"} if name=="CinematicFocus" else set()
    if not isinstance(controls,dict) or set(controls)-permitted:
        raise ValueError("Unknown depth/filter comparison control")
    nodes=[{"id":"a","type":"source"}]
    def add(kind,inputs,**config):
        uid=f"fx-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":inputs,**config})
        return uid
    if name in ("Bilateral Filter","Orientation Aligned Bilateral"):
        if name=="Bilateral Filter":
            radius=min(4,max(0,float(d["uEclosion"])/2))
            out=add("filter",["a"],filter_type="bilateral",filter_radius=radius,filter_range_sigma=.12)
        else:
            # Reference units only; installed iteration/pass enums are not a
            # documented kernel. Use the observed spatial and range settings
            # in bounded native units, and local luminance-edge orientation.
            radius=min(4,max(0,float(d["sigma_d"])/3))
            out=add("filter",["a"],filter_type="oriented_bilateral",filter_radius=radius,
                    filter_range_sigma=max(.005,min(1,float(d["sigma_r"])/255)),filter_anisotropy=.35)
    elif name in ("CinematicFocus","Compare Depth"):
        if not source_matte:
            raise ValueError("Explicit depth input required for installed depth comparison")
        nodes.append({"id":"source-depth","type":"source"})
        if name=="CinematicFocus":
            v=controls.get("focus_plane")
            if type(v) not in (int,float) or not 0<=v<=1:
                raise ValueError("Explicit normalized focus_plane required; vendor disparity units unverified")
            out=add("optical",["a","source-depth"],optic="depth_focus",optic_size=v,
                    optic_softness=max(.01,min(1,1-float(d["aperture"]))))
        else:
            # Comparison of two supplied depth plates, not automatic depth
            # estimation or a vendor-specific depth threshold rule.
            out=add("composite",["a","source-depth"],mode="difference")
    else:
        if not source_matte:
            raise ValueError("Explicit source matte required for installed segmentation comparison")
        nodes.append({"id":"source-matte","type":"source"})
        if name=="SegmentPostProcess":
            if d["spp_type"]!=0 or d["spp_pattern"] or d["spp_blankmask"]!=0:
                raise ValueError("Unknown vendor segment postprocess selector")
            out=add("matte",["a","source-matte"],matte_channel="luminance",
                    invert=bool(d["spp_invert"]),mask_opacity=d["spp_opacity"]/100)
        else:
            out=add("matte",["a","source-matte"],matte_channel="luminance",
                    feather=float(d.get("Edge Feather",0)),expand=float(d.get("Edge Thickness",0)))
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
