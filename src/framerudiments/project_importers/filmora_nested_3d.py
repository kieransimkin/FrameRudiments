"""Native planar and perspective-path comparisons; no inferred AR tracking."""
from ..effect_graph import EffectGraph
from ..plane_projection import PLANE_DEFAULTS,PLANE_RANGES,project_world_points
from ..io import number
from .filmora_nested_beams import beam_graph

IDENTITIES={
    "Nle3DTransform":("Data/Nle3DTransform.conf","087D905B-2CF2-4928-9184-76BC535D26BC"),
    "AR2D_Sticker":("Data/ARSticker.conf","FD732419-E8E2-4EE1-A766-94BD787F50D1"),
    "FormParticleUnity":("Data/FormParticleUnity.conf","5A2DD7F4-7D9C-841B-3066-3F4ABEC33C4C"),
    "Beam 3D":("Data/Beam 3D.conf","0CA7BF5C-C3E5-4BF9-B32E-DDB6FA3D230B"),
    "Beam 3D Logo":("Data/Beam 3D.conf","6A82B689-A5DE-4D6B-9CE1-56F20F7F1B65"),
}
CAMERA_KEYS={k for k in PLANE_DEFAULTS if k.startswith(("plane_eye_","plane_target_")) or k=="plane_fov"}


def native_3d_graph(name,d,progress,canvas,controls):
    controls={} if controls is None else controls
    if name=="FormParticleUnity":
        return lattice_graph(d,canvas,controls)
    if name=="Beam 3D":
        return depth_beam_graph(d,progress,canvas,controls)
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


def depth_beam_graph(d,progress,canvas,controls):
    from ..depth_path import projected_segments
    required={"world_points","color","depth_near","depth_far"}
    if not isinstance(controls,dict) or not required<=controls.keys() or set(controls)-required-CAMERA_KEYS-{"depth_bias"}:
        raise ValueError("Explicit world_points, color, depth_near and depth_far required")
    if d["UseDepthTex"]!=1:
        raise ValueError("Expected installed depth-enabled Beam 3D descriptor")
    spec={"points":controls["world_points"],"camera":{k:v for k,v in controls.items() if k in CAMERA_KEYS},
          "near":controls["depth_near"],"far":controls["depth_far"]}
    projected_segments(canvas,spec,0,1)
    color=controls["color"]
    from PIL import ImageColor
    if not isinstance(color,str) or len(ImageColor.getrgb(color))!=3:
        raise ValueError("Explicit opaque beam color required")
    graph={"nodes":[{"id":"a","type":"source"},{"id":"source-depth","type":"source"},
        {"id":"ink","type":"procedural_field","inputs":["a"],"field_type":"constant","field_output":"color",
         "field_alpha_source":"opaque","field_palette":[{"id":"a","position":0,"color":color},{"id":"b","position":1,"color":color}]},
        {"id":"beam","type":"optical","inputs":["ink","source-depth"],"optic":"depth_path_stroke",
         "optic_world_path_spec":spec,"optic_amount":1,"optic_path_stroke_width":2*d["uRadius"],
         "optic_path_trim_end":progress*d["uShowRatio"]*d["uSectionLength"],
         "optic_path_taper_start":d["uZoomStartNode"],"optic_path_taper_end":d["uZoomEndNode"],
         "optic_path_alpha_start":d["uAlphaStartNode"],"optic_path_alpha_end":d["uAlphaEndNode"],
         "optic_path_depth_bias":controls.get("depth_bias",0)}],"output":"beam"}
    EffectGraph(graph)
    return graph


def lattice_graph(d,canvas,controls):
    from ..point_lattice import projected_lattice
    required={"world_extents","color","diameter_px"}
    if not isinstance(controls,dict) or not required<=controls.keys() or set(controls)-required-CAMERA_KEYS:
        raise ValueError("Explicit world_extents, color and diameter_px required")
    inactive=("uShape","uIsRandomParticleSize","uDisperseX","uDisperseY","uDisperseZ","uTwist",
              "uIsFractalField","uEnableLightingPoint0","center_x","center_y")
    if any(d[k]!=0 for k in inactive):
        raise ValueError("Unverified nondefault installed lattice deformation or lighting")
    spec={"counts":[d[f"uParticleIn{k}"] for k in "XYZ"],"extents":controls["world_extents"],
          "color":controls["color"],"camera":{k:v for k,v in controls.items() if k in CAMERA_KEYS}}
    angles=[d[f"rotate_{axis}"] for axis in "xyz"]
    projected_lattice(canvas,spec,angles)
    graph={"nodes":[{"id":"a","type":"source"},
        {"id":"points","type":"optical","inputs":["a"],"optic":"point_lattice","optic_amount":1,
         "optic_lattice_spec":spec,"optic_pitch":angles[0],"optic_yaw":angles[1],"optic_angle":angles[2],
         "optic_lattice_diameter_px":controls["diameter_px"]}],"output":"points"}
    EffectGraph(graph)
    return graph
