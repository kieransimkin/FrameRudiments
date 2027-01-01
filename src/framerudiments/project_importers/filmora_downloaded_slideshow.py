"""Explicit native smooth perspective comparison for installed slideshow shaders."""
import math
from ..effect_graph import EffectGraph
from ..io import number
from ..interpolation import smootherstep
from ..plane_projection import PLANE_DEFAULTS,PLANE_RANGES,project_plane

POSE_KEYS={k for k in PLANE_DEFAULTS if k.startswith(("plane_translate_","plane_rotate_","plane_scale_"))}


def slideshow_graph(mode,defaults,progress,canvas,controls):
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Slideshow needs bounded target canvas")
    if not isinstance(controls,dict) or set(controls)!={"start_pose","end_pose"}:
        raise ValueError("Explicit start_pose and end_pose required; vendor motion curves unavailable")
    poses=[]
    for k in ("start_pose","end_pose"):
        pose=controls[k]
        if not isinstance(pose,dict) or set(pose)-POSE_KEYS:
            raise ValueError("Unknown native slideshow pose")
        poses.append({k:number(pose.get(k,PLANE_DEFAULTS[k]),k,minimum=PLANE_RANGES[k][0],
                              maximum=PLANE_RANGES[k][1]) for k in POSE_KEYS})
    if poses[0]==poses[1]:
        raise ValueError("Author two distinct native perspective poses")
    t=smootherstep(progress)
    values={}
    for k,a in poses[0].items():
        b=poses[1][k]
        values[k]=a*math.exp(t*math.log(b/a)) if k.startswith("plane_scale_") else a+(b-a)*t
    project_plane(canvas,values)
    nodes=[{"id":"a","type":"source"},{"id":"plane","type":"spatial_warp","inputs":["a"],
                                      "warp_type":"plane_project",**values}]
    out="plane"
    if mode=="slideshow-style":
        # Speed is recorded from descriptor; requested progress is normalized
        # shot position, never an inferred vendor playback multiplier.
        velocity=16*progress**2*(1-progress)**2
        nodes.extend([{"id":"blur","type":"optical","inputs":[out],"optic":"directional",
                       "optic_amount":defaults["Blur"]/100*.25*velocity,"optic_angle":0},
                      {"id":"glow","type":"filter","inputs":["blur"],"filter_type":"bloom",
                       "filter_radius":3,"filter_strength":defaults["Glow"]/100}])
        out="glow"
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
