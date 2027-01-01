"""Explicit native portrait and pose components for opaque Filmora services."""
from ..effect_graph import EffectGraph
from ..io import number

AI_IDENTITIES={
    ("service-effect","ai_background_effect"):("description.json","video/effect/background_effect"),
    ("service-effect","ai_portrait_effect"):("description.json","video/effect/aiportrait"),
    ("service-effect","ai_portrait_transform"):("ai_portrait_transform/description.json","video/effect/ai_portrait_transform"),
    ("service-effect","ai_pose_binding"):("description.json","video/effect/ai_pose_binding"),
    ("service-effect","ai_combine_effect_end"):("description.json","video/effect/ai_combine_effect_end"),
}
AI_WORKFLOW={"ai_combine_effect_end"}


def pose_corners(canvas,controls):
    """Fit two explicit correspondence pairs in pixel metric, not vendor pose IDs."""
    if not isinstance(controls,dict) or set(controls)!={"source_points","target_points"}:
        raise ValueError("Explicit source_points and target_points required")
    w,h=canvas
    def points(key):
        value=controls[key]
        if not isinstance(value,list) or len(value)!=2 or any(not isinstance(p,list) or len(p)!=2 for p in value):
            raise ValueError("Two normalized pose correspondence points required")
        return [complex(number(p[0],key,minimum=0,maximum=1)*w,
                        number(p[1],key,minimum=0,maximum=1)*h) for p in value]
    a,b=points("source_points")
    c,d=points("target_points")
    if abs(b-a)<1 or abs(d-c)<1:
        raise ValueError("Pose correspondence points must be distinct by at least one pixel")
    ratio=(d-c)/(b-a)
    if not .05<=abs(ratio)<=10:
        raise ValueError("Pose correspondence scale exceeds native bounds")
    mapped=[c+ratio*(z-a) for z in (0,w,complex(w,h),complex(0,h))]
    return [[z.real/w,z.imag/h] for z in mapped]


def ai_service_graph(name,defaults,canvas,source_matte,controls):
    if name in AI_WORKFLOW:
        raise ValueError("AI combine boundary has no standalone visual comparison")
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("AI service comparison needs bounded canvas")
    nodes=[{"id":"a","type":"source"}]
    def add(uid,kind,inputs=(),**cfg):
        node={"id":uid,"type":kind,**cfg}
        if inputs:
            node["inputs"]=list(inputs)
        nodes.append(node)
        return uid
    if name=="ai_pose_binding":
        corners=pose_corners(canvas,controls)
        add("pose-plate","source")
        add("bound","spatial_warp",["pose-plate"],warp_type="corner_pin",warp_border="transparent",
            **{"warp_"+key:p for key,p in zip(("top_left","top_right","bottom_right","bottom_left"),corners)})
        result=add("result","composite",["a","bound"],mode="over")
    else:
        if not source_matte:
            raise ValueError("Explicit source matte required for AI service comparison")
        add("source-matte","source")
        if name in ("ai_background_effect","ai_portrait_effect"):
            if controls not in (None,{}):
                raise ValueError("Explicit processed plate and alpha matte required; no vendor controls inferred")
            add("processed","source")
            inputs=["processed","a","source-matte"] if name=="ai_background_effect" else ["a","processed","source-matte"]
            result=add("result","optical",inputs,optic="masked_mix")
        elif name=="ai_portrait_transform":
            allowed={"Position_x":(-.5,1.5),"Position_y":(-.5,1.5),"Scale_x":(10,1000),
                     "Scale_y":(10,1000),"Rotation":(-3600,3600),"nPortraitAlpha":(0,100),
                     "EnableTransform":(0,1)}
            controls={} if controls is None else controls
            if not isinstance(controls,dict) or set(controls)-allowed.keys():
                raise ValueError("Unknown portrait transform comparison control")
            d={**defaults,**controls}
            for k,(lo,hi) in allowed.items():
                number(d[k],k,minimum=lo,maximum=hi)
            if d["EnableTransform"] not in (0,1) or d["EnableShadow"]!=0:
                raise ValueError("Unsupported portrait transform switch or shadow")
            result=add("subject","matte",["a","source-matte"],matte_channel="alpha")
            if d["EnableTransform"]:
                # Use the established transparent native transform, with
                # rotation in image plane and translation in canvas units.
                result=add("transformed","optical",[result],optic="transform",
                           optic_x=d["Position_x"]-.5,optic_y=d["Position_y"]-.5,
                           optic_scale_x=d["Scale_x"]/100,optic_scale_y=d["Scale_y"]/100,
                           optic_angle=d["Rotation"])
            result=add("result","opacity",[result],opacity=d["nPortraitAlpha"]/100)
        else:
            raise ValueError("Unknown AI service comparison")
    graph={"nodes":nodes,"output":result}
    EffectGraph(graph)
    return graph
