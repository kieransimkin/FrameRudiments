"""Installed utility comparison plans built entirely from existing graph nodes."""
from ..effect_graph import EffectGraph


def field_graph(name,d,progress,canvas):
    w,h=canvas
    nodes=[{"id":"a","type":"source"}]
    def add(kind,inputs,**kwargs):
        node=f"field-{len(nodes)}"
        nodes.append({"id":node,"type":kind,"inputs":inputs,**kwargs})
        return node
    def solid(colour,alpha=1):
        color=f"#{int(colour):06x}"
        return add("procedural_field",["a"],field_type="constant",field_output="color",
                   field_palette=[{"id":"start","position":0,"color":color,"opacity":alpha},
                                  {"id":"end","position":1,"color":color,"opacity":alpha}])
    def rect(source,x,y,width,height):
        # The native rectangle masks are in minimum-canvas-dimension units.
        # Use a shared mask scale, and express half extents in those units.
        half_x,half_y=width*w/(2*min(w,h)),height*h/(2*min(w,h))
        scale=max(.005,max(half_x,half_y)/10,min(.345,min(half_x,half_y)/.01))
        if scale>.685 or min(half_x,half_y)/scale<.01:
            raise ValueError("Progress section aspect outside native mask bounds")
        return add("optical",[source],optic="mask_rectangle",optic_size=(scale-.005)/.68,optic_amount=1,
                   optic_softness=0,optic_x=x+width/2-.5,optic_y=y+height/2-.5,
                   optic_scale_x=half_x/scale,optic_scale_y=half_y/scale)
    if name=="BGColor":
        out=add("composite",[solid(d["color"]),"a"],mode="over")
    elif name=="FXAA":
        out=add("optical",["a"],optic="edge_antialias",optic_amount=1,
                optic_size=(.75-.25)/2.75,optic_softness=.08/.95)
    elif name=="progressBar":
        x,y,width,height=(float(d[key]) for key in ("x","y","width","height"))
        if not (0<=x<1 and 0<=y<1 and 0<width<=1-x and 0<height<=1-y):
            raise ValueError("Installed progress bar geometry outside canvas")
        parts=["a",rect(solid(d["bkCol"],d["bkAlpha"]/255),x,y,width,height)]
        if progress>0:
            # Clip a subpixel-wide progress state to transparent rather than
            # magnifying it to the smallest valid mask width.
            fill_width=width*progress
            if fill_width*w>=1:
                parts.append(rect(solid(d["fillCol"],d["fillAlpha"]/255),x,y,fill_width,height))
        if d.get("drawSplitLine"):
            sections=list(map(float,d["sectionPoints"].split(",")))
            if len(sections)>32 or any(not 0<=p<=1 for p in sections) or sections!=sorted(set(sections)):
                raise ValueError("Invalid installed progress section points")
            for point in sections:
                if 0<point<1:
                    sw=min(float(d["splitLine"]),width/4)
                    parts.append(rect(solid(d["splitLineCol"],d["splitLineAlpha"]/255),
                                      x+width*point-sw/2,y,sw,height))
        out=add("composite",parts,mode="over")
    elif name in ("FractalNoise","UFT_FractalNoise","UFT_NoiseSimplex","Beam Shape Noise"):
        # Explicit reference FBM/value-noise family; vendor enum kernels
        # remain unverified. Map only observed numeric settings.
        size_x=float(d.get("zoomWidth",d.get("size",64)))
        size_y=float(d.get("zoomHeight",d.get("size",64)))
        contrast=float(d.get("contrast",100 if name.startswith("UFT") else 1))
        if name.startswith("UFT"):
            contrast/=100
        field=add("procedural_field",["a"],field_type="fbm" if d["complexity"]>1 else "noise",
                  field_output="grayscale",field_alpha_source="opaque" if name=="Beam Shape Noise" else "current",
                  field_scale=[size_x,size_y],field_angle=float(d.get("rotation",0)),
                  field_center=[float(d.get("turbulent_offsetx",d.get("offset_x",.5))),
                                float(d.get("turbulent_offsety",d.get("offset_y",.5)))],
                  field_offset=[float(d.get("offsetTurbulence_x",0)),float(d.get("offsetTurbulence_y",0))],
                  field_phase=float(d.get("evolution",0)),field_seed=int(d.get("randomSeed",0)),
                  field_octaves=int(d["complexity"]),field_persistence=float(d.get("subInfluence",.5)),
                  field_lacunarity=1/float(d.get("subScaling",.5)),field_contrast=contrast,
                  field_bias=float(d.get("brightness",0))/(100 if name.startswith("UFT") else 1),
                  field_invert=bool(d.get("invert",0)))
        if name=="Beam Shape Noise":
            # Only the actual keyed alpha edge is visible; no vendor path
            # reconstruction is implied. Noise is a luminance matte.
            outline=add("layer_style",["a"],style_type="outline",style_output="effect",
                        style_width=float(d["uRadius"]),style_color="#ffffff")
            masked=add("matte",[outline,field],matte_channel="luminance")
            out=add("composite",["a",masked],mode="over")
        else:
            out=field
    else:
        raise ValueError("Unknown native field comparison")
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
