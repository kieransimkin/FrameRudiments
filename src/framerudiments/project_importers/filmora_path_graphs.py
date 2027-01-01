"""Graphic service effect comparisons: generate alpha plates for existing styles."""
from ..effect_graph import EffectGraph

MODES={"path_graphic_arrow":"path_arrow","path_graphic_circle":"path_ellipse",
       "path_graphic_line":"path_rectangle","path_graphic_polygon":"path_polygon",
       "path_graphic_rect":"path_rectangle","path_graphic_star":"path_star",
       "path_graphic_triangle":"path_triangle","path_slider":"path_slider"}
RANGES={"start_x":(0,1),"start_y":(0,1),"width":(0,1),"height":(0,1),
        "sides":(3,10),"points":(3,10),"rect_height":(0,100),"triangle_ratio":(0,100),
        "inner_radius":(0,100),"inner_radius_ratio":(0,100),"corner_radius":(0,100),
        "inner_corner_radius":(0,100),"outer_corner_radius":(0,100),"top_offset":(0,100),
        "progress":(0,1),"corner_type":(0,1)}


def path_graph(name,defaults,canvas,controls=None):
    import math
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Path comparison needs bounded canvas")
    controls={} if controls is None else controls
    if not isinstance(controls,dict) or set(controls)-set(defaults):
        raise ValueError("Unknown path control")
    d={**defaults,**controls}
    for k,v in d.items():
        if k not in RANGES or type(v) not in (int,float) or not math.isfinite(v) or not RANGES[k][0]<=v<=RANGES[k][1]:
            raise ValueError("Path control outside native bounds")
    for key in ("sides","points"):
        if key in d and d[key]!=int(d[key]):
            raise ValueError("Path vertex count must be integral")
    if any(d.get(k,0)!=0 for k in ("inner_radius","inner_corner_radius","outer_corner_radius","corner_type")):
        raise ValueError("Vendor polygon rounding or corner enumeration is unverified")
    x,y,w,h=(d[k] for k in ("start_x","start_y","width","height"))
    if x+w>1 or y+h>1:
        raise ValueError("Path bounds must fit normalized canvas")
    optic=MODES[name]
    node={"id":"shape","type":"optical","inputs":["plate"],"optic":optic,"optic_amount":1,
          "optic_x":x+w/2-.5,"optic_y":y+h/2-.5,"optic_path_width":w,"optic_path_height":h}
    if name in ("path_graphic_rect","path_slider"):
        node["optic_path_corner"]=d["corner_radius"]/100
    if name=="path_graphic_polygon":
        node["optic_path_sides"]=d["sides"]
    if name=="path_graphic_star":
        node.update(optic_path_sides=d["points"],optic_path_inner_ratio=d["inner_radius_ratio"]/100)
    if name=="path_graphic_triangle":
        node["optic_path_top_offset"]=d["top_offset"]/100
    if name=="path_graphic_arrow":
        node.update(optic_path_shaft=d["rect_height"]/100,optic_path_head=d["triangle_ratio"]/100)
    if name=="path_slider":
        node["optic_path_progress"]=d["progress"]
    nodes=[{"id":"a","type":"source"},{"id":"plate","type":"procedural_field","inputs":["a"],
             "field_type":"constant","field_value":1},node]
    graph={"nodes":nodes,"output":"shape"}
    EffectGraph(graph)
    return graph


def corner_pin_graph(defaults,canvas,controls=None):
    import math
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Corner pin comparison needs bounded canvas")
    controls={} if controls is None else controls
    if not isinstance(controls,dict) or set(controls)-set(defaults):
        raise ValueError("Unknown corner pin control")
    d={**defaults,**controls}
    if any(type(v) not in (int,float) or not math.isfinite(v) or not -3<=v<=3 for v in d.values()):
        raise ValueError("Corner pin control outside installed bounds")
    graph={"nodes":[{"id":"a","type":"source"},{"id":"pin","type":"spatial_warp","inputs":["a"],
           "warp_type":"corner_pin","warp_border":"transparent",
           "warp_top_left":[d["left_upx"],d["left_upy"]],
           "warp_top_right":[d["right_upx"],d["right_upy"]],
           "warp_bottom_right":[d["right_downx"],d["right_downy"]],
           "warp_bottom_left":[d["left_downx"],d["left_downy"]]}],"output":"pin"}
    EffectGraph(graph)
    return graph


def stroke_path_graph(name,defaults,canvas,controls):
    from ..path_mattes import validate_path_spec
    import math
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Path comparison needs bounded canvas")
    permitted={"path_spec","stroke_width","start","end","offset","reverse"}
    if not isinstance(controls,dict) or "path_spec" not in controls or set(controls)-permitted:
        raise ValueError("Explicit path_spec and optional native stroke/trim controls required")
    spec=validate_path_spec(controls["path_spec"])
    if name=="path_render" and defaults["type"]!=0:
        raise ValueError("Vendor path render selector unverified")
    if name=="shape_render" and (defaults["show_line"]!=1 or defaults["start_shape"]!=0 or defaults["end_shape"]!=0):
        raise ValueError("Vendor shape endpoints unverified")
    if name=="path_trim" and (defaults["direction"]!=0 or defaults["scope"]!=0 or defaults["mode"]!=1):
        raise ValueError("Vendor path trim selector unverified")
    # Descriptor percentage/degree defaults transfer directly; custom controls
    # are explicitly native normalized units, not guessed vendor enum values.
    values={"stroke_width":controls.get("stroke_width",3),
            "start":controls.get("start",defaults.get("start",0)/100),
            "end":controls.get("end",defaults.get("end",100)/100),
            "offset":controls.get("offset",defaults.get("offset",0)/360),
            "reverse":controls.get("reverse",0)}
    ranges={"stroke_width":(0,128),"start":(0,1),"end":(0,1),"offset":(-1,1),"reverse":(0,1)}
    for k,v in values.items():
        if type(v) not in (int,float) or not math.isfinite(v) or not ranges[k][0]<=v<=ranges[k][1]:
            raise ValueError("Native path control outside bounds")
    graph={"nodes":[{"id":"a","type":"source"},{"id":"plate","type":"procedural_field","inputs":["a"],
                     "field_type":"constant","field_value":1},
                   {"id":"stroke","type":"optical","inputs":["plate"],"optic":"path_trim_stroke","optic_amount":1,
                    "optic_path_spec":spec,"optic_path_trim_start":values["start"],"optic_path_trim_end":values["end"],
                    "optic_path_trim_offset":values["offset"],"optic_path_reverse":values["reverse"],
                    "optic_path_stroke_width":values["stroke_width"]}],"output":"stroke"}
    EffectGraph(graph)
    return graph
