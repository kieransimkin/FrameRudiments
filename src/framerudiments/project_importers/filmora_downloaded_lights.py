"""Native coloured light comparison using existing alpha-preserving gradients."""
import math
from ..effect_graph import EffectGraph


def relight_comparison(d,source_matte=False):
    nodes=[{"id":"a","type":"source"}]
    def add(kind,*inputs,**controls):
        uid=f"light-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":list(inputs),**controls})
        return uid
    out="a"
    for i in range(1,9):
        def val(key):
            return d[key+str(i)]
        if val("LightEnable")==0:
            continue
        if val("LightEnable")!=1 or val("LightType") not in (0,1) or val("MainBody") not in (0,1,2):
            raise ValueError("Unverified relight selector")
        subject=val("MainBody")
        if subject and not source_matte:
            raise ValueError("Explicit source matte required for selective relight")
        if val("Highlight")!=0:
            raise ValueError("Unverified vendor highlight transfer")
        centre=[val("PositionXX")/100,val("PositionYY")/100]
        # Native point lights use a radial falloff; directional light uses
        # a linear field oriented from its explicit position towards centre.
        # Distance and radius are comparison scale controls, not world depth.
        angle=math.degrees(math.atan2(.5-centre[1],.5-centre[0]))
        scale=max(.01,val("LightRadius")/50 * max(.1,1+val("LightDistance")/100))
        colour=f'#{int(val("LightColor")):06x}'
        lit=add("layer_style",out,style_type="gradient_overlay",style_blend="screen",
                overlay_space="canvas",gradient_space="srgb",gradient_interpolation="smoothstep",
                gradient_kind="radial" if val("LightType")==1 else "linear",gradient_center=centre,
                gradient_scale=scale,gradient_angle=angle,
                gradient_stops=[{"id":"lit","position":0,"color":colour,"opacity":1},
                                {"id":"dark","position":1,"color":"#000000","opacity":0}],
                style_strength=val("LightIntensity")*d["Intensity"]/10000)
        if subject:
            if not any(node["id"]=="source-matte" for node in nodes):
                nodes.append({"id":"source-matte","type":"source"})
            # Explicit alpha matte: invert branch order for background.
            out=add("optical",*( [out,lit,"source-matte"] if subject==1 else [lit,out,"source-matte"]),
                    optic="masked_mix")
        else:
            out=lit
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
