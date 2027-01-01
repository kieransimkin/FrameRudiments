"""Native raster text/mark relief comparisons, not vendor mesh programs."""
from ..effect_graph import EffectGraph
from ..io import number

IDENTITIES={
    "3DTextEdgeBeam":("Data/3DTextEdgeBeam.conf","CB6B9622-87BD-42A2-A813-DBF5E377C5F3"),
    "LogoShadowEdgeGrid":("Data/LogoShadowEdgeGrid.conf","08634BD5-10F8-4EF8-99E7-CBAAA51E47B0"),
    "TextEdgeGrid":("Data/TextEdgeGrid.conf","3A55B9FB-DDB6-4B0A-8576-36F7AFF27989"),
    "TextVolumeShineEdgeGrid":("Data/TextVolumeShineEdgeGrid.conf","48F18D68-5098-4EC0-A149-6816440BDF13"),
    "VectorText3DWhiteMode":("Data/VectorText3D.conf","9E3AF76F-D1B1-4F80-BD21-0DABC5D2E02D"),
}


def descriptor_route(name,doc):
    # Require the installed route as well as GUID. Empty parameters are not
    # evidence of any particular mesh topology or a vendor default.
    if doc.get("NAME")!=name:
        return False
    if name=="VectorText3DWhiteMode":
        return doc.get("OPENGL_TYPE")=="VectorText3D" and doc.get("NEED_TYPE")=="VectorPath"
    if name.endswith("EdgeGrid"):
        return doc.get("OPENGL_TYPE")=="EdgeGrid"
    return doc.get("OPENGL")=="3DTextEdgeBeam.frag"


def relief_graph(name,d,controls):
    controls={} if controls is None else controls
    required={"unit_plate","color","edge_width_px"}
    if name.endswith("EdgeGrid"):
        required|={"grid_px","grid_line_px"}
    if name!="TextEdgeGrid":
        required|={"extrusion_px","extrusion_angle"}
    if name in ("3DTextEdgeBeam","TextVolumeShineEdgeGrid"):
        required.add("glow_px")
    if name=="VectorText3DWhiteMode":
        required|={"bevel_px","vector_plate"}
    if not isinstance(controls,dict) or set(controls)!=required or controls.get("unit_plate") is not True:
        raise ValueError("Explicit unit_plate and native text relief dimensions/colors required")
    if name=="LogoShadowEdgeGrid" and (d["AnimationType"]!=0 or d["AnimationExitType"]!=0):
        raise ValueError("Nondefault vendor logo animation requires independent mapping")
    if name=="VectorText3DWhiteMode":
        if controls.get("vector_plate") is not True or d["albedo"]!=16777215:
            raise ValueError("Explicit pre-rendered vector alpha and white albedo required")
        if any(d[k]!=0 for k in ("AnimationType","AnimationExitType","ShatterPieces","enable_image_albedo",
                                 "enable_image_metalness","enable_image_normal","enable_image_roughness")):
            raise ValueError("Unverified vendor animated or image-textured material mode")
    nodes=[{"id":"a","type":"source"}]
    def add(kind,inputs,**config):
        key=f"relief-{len(nodes)}"
        nodes.append({"id":key,"type":kind,"inputs":inputs,**config})
        return key
    def style(source,kind,**config):
        return add("layer_style",[source],style_type=kind,**config)
    color=controls["color"]
    width=controls["edge_width_px"]
    source="a"
    if name=="VectorText3DWhiteMode":
        # Existing authored vector alpha is white-filled, never inferred
        # from RGB. The two-dimensional relief is explicitly a component.
        source=add("procedural_field",["a"],field_type="constant",field_output="color",
            field_alpha_source="current",field_palette=[{"id":"a","position":0,"color":"white"},
                {"id":"b","position":1,"color":"white"}])
        source=style(source,"bevel",style_width=width,bevel_depth=controls["bevel_px"])
    if name!="TextEdgeGrid":
        base=style(source,"long_shadow" if name=="LogoShadowEdgeGrid" else "extrusion",
                   style_output="effect",style_color=color,**({"extrude_color":color} if name!="LogoShadowEdgeGrid" else {}),
                   extrude_length=controls["extrusion_px"],extrude_angle=controls["extrusion_angle"])
    else:
        base=source
    if name.endswith("EdgeGrid"):
        # The installed route identifies EdgeGrid, but not the mesh. Make an
        # explicit native orthogonal grid confined to derived edge coverage.
        edge=style(base,"outline",style_output="effect",style_color=color,
                   outline_position="center",style_width=width)
        cell=number(controls["grid_px"],"grid period",minimum=2,maximum=512)
        line=number(controls["grid_line_px"],"grid line",minimum=.5,maximum=cell/2)
        stripes=[add("procedural_field",["a"],field_type="stripes",field_output="grayscale",
                     field_alpha_source="opaque",field_scale=[cell,cell],field_angle=angle,
                     field_duty=line/cell,field_softness=.15) for angle in (0,90)]
        grid=add("composite",stripes,mode="lighten")
        masked=add("matte",[edge,grid],matte_channel="luminance")
    if name=="TextEdgeGrid":
        out=add("composite",[masked,source],mode="over")
    elif name=="LogoShadowEdgeGrid":
        out=add("composite",[base,masked,source],mode="over")
    elif name=="TextVolumeShineEdgeGrid":
        shine=style(base,"edge_light",style_output="effect",style_width=width,outline_position="center")
        glow=style(shine,"outer_glow",style_output="effect",style_color=color,style_blur=controls["glow_px"])
        out=add("composite",[glow,base,shine,masked,source],mode="over")
    elif name=="3DTextEdgeBeam":
        edge=style(base,"outline",style_output="effect",style_width=width,style_color=color)
        glow=style(edge,"outer_glow",style_output="effect",style_color=color,style_blur=controls["glow_px"])
        out=add("composite",[glow,base,edge,source],mode="over")
    else:
        out=add("composite",[base,source],mode="over")
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
