"""Depth-tested 3D paths on explicitly calibrated linear depth plates."""
import math

from PIL import Image,ImageChops

from .io import number
from .plane_projection import PLANE_DEFAULTS,PLANE_RANGES,project_world_points,validate_camera
from .path_mattes import validate_path_spec,trimmed_segments,stroke_coverage

CAMERA_KEYS={k for k in PLANE_DEFAULTS if k.startswith(("plane_eye_","plane_target_")) or k=="plane_fov"}


def validate_world_path(spec):
    if not isinstance(spec,dict) or set(spec)!={"points","camera","near","far"}:
        raise ValueError("World path requires explicit points, camera, near and far")
    points=spec["points"]
    if not isinstance(points,list) or not 2<=len(points)<=128:
        raise ValueError("World path requires 2..128 points")
    for p in points:
        if not isinstance(p,list) or len(p)!=3 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1000 for v in p):
            raise ValueError("World path points require bounded finite XYZ")
    camera=spec["camera"]
    if not isinstance(camera,dict) or set(camera)-CAMERA_KEYS:
        raise ValueError("Unknown world path camera property")
    for k,v in camera.items():
        number(v,k,minimum=PLANE_RANGES[k][0],maximum=PLANE_RANGES[k][1])
    validate_camera(camera)
    near=number(spec["near"],"depth near",minimum=.1,maximum=1000)
    far=number(spec["far"],"depth far",minimum=.1,maximum=1000)
    if far<=near:
        raise ValueError("Linear depth far must exceed near")
    return spec


def projected_segments(size,spec,start,end):
    validate_world_path(spec)
    points,depth=project_world_points(size,spec["points"],spec["camera"],return_depth=True)
    if any(not spec["near"]<=d<=spec["far"] for d in depth):
        raise ValueError("World path beyond calibrated scene depth range")
    path={"points":points.tolist(),"closed":False}
    validate_path_spec(path)
    trimmed=trimmed_segments(path,size,start,end,include_spans=True)
    reciprocal=1/depth
    segments=[]
    pairs=[]
    for seg,i,a,b in trimmed:
        segments.append(seg)
        left,right=reciprocal[i:i+2]
        pairs.append(((1-a)*left+a*right,(1-b)*left+b*right))
    return segments,pairs


def render_depth_path(plate,scene,config,value):
    import numpy as np

    if plate.mode!="RGBA" or scene.mode!="RGBA" or plate.size!=scene.size:
        raise ValueError("Depth path requires matching RGBA colour and linear depth plates")
    mix=value("mix")
    if not mix or not value("amount"):
        return plate.copy()
    spec=config["optic_world_path_spec"]
    segments,pairs=projected_segments(plate.size,spec,value("path_trim_start"),value("path_trim_end"))
    if scene.getchannel("A").getextrema()!=(255,255):
        raise ValueError("Scene depth must be opaque grayscale")
    out=Image.new("RGBA",plate.size)
    for top in range(0,plate.height,96):
        stop=min(top+96,plate.height)
        box=(0,top,plate.width,stop)
        with scene.crop(box) as d,plate.crop(box) as tile:
            raw=np.asarray(d)
            if np.any(raw[...,0]!=raw[...,1]) or np.any(raw[...,0]!=raw[...,2]):
                raise ValueError("Scene depth must be opaque grayscale")
            # Code 0 = near, code 255 = far, explicitly linear in camera Z.
            scene_z=spec["near"]+(spec["far"]-spec["near"])*raw[...,0].astype(np.float32)/255
            yy,xx=np.ogrid[top:stop,:plate.width]
            weight=stroke_coverage(xx+.5,yy+.5,segments,value("path_stroke_width"),
                taper=(value("path_taper_start"),value("path_taper_end")),
                alpha=(value("path_alpha_start"),value("path_alpha_end")),
                depth_pairs=pairs,scene_depth=scene_z,depth_bias=value("path_depth_bias"))
            tile.putalpha(ImageChops.multiply(tile.getchannel("A"),Image.fromarray(
                np.uint8(np.rint(255*(1-mix*value("amount")+mix*value("amount")*weight))))))
            out.paste(tile,box)
    return out
