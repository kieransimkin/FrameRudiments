"""Native planar and perspective-path comparisons; no inferred AR tracking."""
from ..effect_graph import EffectGraph
from ..plane_projection import PLANE_DEFAULTS,PLANE_RANGES,project_world_points
from ..io import number
from .filmora_nested_beams import beam_graph

IDENTITIES={
    "Nle3DTransform":("Data/Nle3DTransform.conf","087D905B-2CF2-4928-9184-76BC535D26BC"),
    "AR2D_Sticker":("Data/ARSticker.conf","FD732419-E8E2-4EE1-A766-94BD787F50D1"),
    "Beam 3D Logo":("Data/Beam 3D.conf","6A82B689-A5DE-4D6B-9CE1-56F20F7F1B65"),
}
CAMERA_KEYS={k for k in PLANE_DEFAULTS if k.startswith(("plane_eye_","plane_target_")) or k=="plane_fov"}


def native_3d_graph(name,d,progress,canvas,controls):
    controls={} if controls is None else controls
    allowed=CAMERA_KEYS|({"world_points","color"} if name=="Beam 3D Logo" else
                         set(PLANE_DEFAULTS)|({"screen_plane"} if name=="AR2D_Sticker" else set()))
    if not isinstance(controls,dict) or set(controls)-allowed:
        raise ValueError("Unknown native 3D comparison control")
    for key in set(controls)&set(PLANE_RANGES):
        number(controls[key],key,minimum=PLANE_RANGES[key][0],maximum=PLANE_RANGES[key][1])
    if name=="Beam 3D Logo":
        points=controls.get("world_points")
        if not isinstance(points,list):
            raise ValueError("Explicit world_points required for projected beam")
        projected=project_world_points(canvas,points,controls).tolist()
        if any(not 0<=p<=1 for pair in projected for p in pair):
            raise ValueError("Projected beam points must be inside native canvas")
        return beam_graph("Beam",d,progress,canvas,{"path_spec":{"points":projected,"closed":False},
                         "color":controls.get("color")})
    if name=="Nle3DTransform":
        if any(d[f"{corner}_{axis}"]!=0 for corner in ("top_left","top_right","bottom_left","bottom_right")
               for axis in "xy") or d["scale_z"]!=1:
            raise ValueError("Unverified vendor corner offsets/volume scale: use explicit native corner pin")
        values={"plane_fov":d["fieldView"]}
        for axis in "xyz":
            values.update({f"plane_eye_{axis}":d[f"cameraFrom{axis.upper()}"],
                           f"plane_target_{axis}":d[f"cameraTo{axis.upper()}"],
                           f"plane_translate_{axis}":d[f"translate_{axis}"],
                           f"plane_rotate_{axis}":d[f"rotate_{axis}"]})
        for axis in "xy":
            values["plane_scale_"+axis]=d["scale_"+axis]
        nodes=[{"id":"a","type":"source"}]
        source="a"
    else:
        if controls.get("screen_plane") is not True:
            raise ValueError("Explicit screen_plane required; vendor AR landmark binding is unverified")
        values={}
        for axis in "xyz":
            values["plane_translate_"+axis]=d["Position_"+axis.upper()]
            values["plane_rotate_"+axis]=d["Rotate_"+axis.upper()]
        values["plane_scale_x"]=values["plane_scale_y"]=d["Scale"]
        nodes=[{"id":"a","type":"source"},{"id":"sticker","type":"source"}]
        source="sticker"
    values.update({k:v for k,v in controls.items() if k in PLANE_DEFAULTS})
    nodes.append({"id":"plane","type":"spatial_warp","warp_type":"plane_project","inputs":[source],**values})
    out="plane"
    if name=="AR2D_Sticker":
        nodes.append({"id":"result","type":"composite","inputs":["a","plane"],"mode":"over"})
        out="result"
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
