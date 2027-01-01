"""Native explicit-history temporal comparisons using observed frame plates."""
from ..effect_graph import EffectGraph
from ..io import number

IDENTITIES={
    "MotionBlur":("Data/motion_blur.conf","1CB976CB-FDD7-4669-A06F-D3AFB3A58456"),
    "Beam Accum":("Data/Beam Accum.conf","9307DDCB-3D35-6E93-B108-D38A71A7361F"),
    "BackGround Accumulation":("Data/BackGround Accumulation.conf","186D593A-3CAF-0AFC-145A-01DF7D00A695"),
    "BackGround BurningBase":("Data/BackGround BurningBase.conf","ACB83110-B1AA-5340-C6B0-F754527248EB"),
    "BackGround Queue Accum":("Data/BackGround Queue Accum.conf","B45A98DD-5EEA-14E3-9A2F-BF8BBF715305"),
}


def history_graph(name,d,canvas,controls):
    controls={} if controls is None else controls
    allowed={"history_count","strength","falloff"} if name=="MotionBlur" else {"history_count","decay","shift_x_px","shift_y_px"}
    if not isinstance(controls,dict) or set(controls)-allowed:
        raise ValueError("Unknown native history comparison control")
    count=controls.get("history_count")
    if type(count) is not int or not 1<=count<=8:
        raise ValueError("Explicit history_count (1..8 actual prior plates) required")
    nodes=[{"id":"a","type":"source"},*({"id":f"history-{j}","type":"source"} for j in range(1,count+1))]
    def add(kind,inputs,**config):
        uid=f"history-fx-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":inputs,**config})
        return uid
    if name=="MotionBlur":
        out=add("optical",["a",*[f"history-{j}" for j in range(1,count+1)]],
                optic="history_shutter",optic_amount=controls.get("strength",.8),
                optic_history_falloff=controls.get("falloff",1))
    else:
        decay=number(controls.get("decay",d.get("accum_ratio",d.get("uBlend",.75))),"history decay",minimum=0,maximum=1)
        dx=number(controls.get("shift_x_px",d.get("motion_x",0)),"x shift in reference pixels",minimum=-128,maximum=128)
        dy=number(controls.get("shift_y_px",d.get("motion_y",0)),"y shift in reference pixels",minimum=-128,maximum=128)
        colors=([d["color"],d["color1"]] if name=="BackGround BurningBase" else
                [d["color"],d["color1"],d["color2"]] if name=="BackGround Queue Accum" else [])
        layers=[]
        for age in range(count,0,-1):
            previous=f"history-{age}"
            if dx or dy:
                if abs(dx*age)>canvas[0] or abs(dy*age)>canvas[1]:
                    raise ValueError("History reference shift exceeds fixed canvas")
                previous=add("optical",[previous],optic="transform",optic_x=dx*age/canvas[0],optic_y=dy*age/canvas[1])
            if colors:
                color=f'#{int(colors[(age-1)%len(colors)]):06x}'
                previous=add("layer_style",[previous],style_type="color_overlay",style_color=color,style_strength=1)
                if name=="BackGround Queue Accum":
                    previous=add("layer_style",[previous],style_type="outer_glow",style_color=color,
                                 style_blur=d["uEclosion"],style_strength=.4)
                else:
                    previous=add("layer_style",[previous],style_type="outer_glow",style_color=color,
                                 style_blur=d["enhance"],style_strength=.4)
            opacity=decay**age*(d.get("alpha",100)/100)
            layers.append(add("opacity",[previous],opacity=opacity))
        out=add("composite",[*layers,"a"],mode="over")
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
