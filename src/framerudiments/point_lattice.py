"""Bounded perspective point lattice using shared camera and particle stamps."""
import math
from PIL import Image,ImageColor

from .depth_path import CAMERA_KEYS
from .io import number
from .plane_projection import PLANE_RANGES,validate_camera,rotation_matrix,project_world_point_batch

MAX_POINTS=65536
MAX_POINT_WORK=64*1024*1024


def validate_lattice(spec):
    if not isinstance(spec,dict) or set(spec)!={"counts","extents","camera","color"}:
        raise ValueError("Point lattice requires explicit counts, extents, camera and color")
    counts=spec["counts"]
    if (not isinstance(counts,list) or len(counts)!=3 or
            any(type(n) is not int or not 1<=n<=256 for n in counts) or math.prod(counts)>MAX_POINTS):
        raise ValueError("Point lattice count exceeds bounded XYZ grid")
    extents=spec["extents"]
    if not isinstance(extents,list) or len(extents)!=3:
        raise ValueError("Point lattice requires XYZ extents")
    for v in extents:
        number(v,"lattice extent",minimum=.001,maximum=100)
    camera=spec["camera"]
    if not isinstance(camera,dict) or set(camera)-CAMERA_KEYS:
        raise ValueError("Unknown point lattice camera")
    for k,v in camera.items():
        number(v,k,minimum=PLANE_RANGES[k][0],maximum=PLANE_RANGES[k][1])
    validate_camera(camera)
    if not isinstance(spec["color"],str) or len(ImageColor.getrgb(spec["color"]))!=3:
        raise ValueError("Point lattice color must be opaque")
    return spec


def projected_lattice(size,spec,angles=(0,0,0)):
    import numpy as np

    validate_lattice(spec)
    axes=[np.linspace(-d/2,d/2,n) if n>1 else np.zeros(1) for d,n in zip(spec["extents"],spec["counts"])]
    vertices=np.stack(np.meshgrid(*axes,indexing="ij"),axis=-1).reshape(-1,3)
    vertices=vertices@rotation_matrix(angles).T
    p,z=project_world_point_batch(size,vertices,spec["camera"],return_depth=True)
    return p*np.array(size),z


def render_point_lattice(image,config,value):
    import numpy as np
    from .particle_engine import _shape_mask
    from .transforms import place_rgba

    mix=value("mix")
    if not mix:
        return image.copy()
    spec=config["optic_lattice_spec"]
    diameter=value("lattice_diameter_px")
    count=math.prod(spec["counts"])
    if count*math.ceil(diameter+4)**2>MAX_POINT_WORK:
        raise ValueError("Point lattice stamp work exceeds bounded budget")
    output=Image.new("RGBA",image.size)
    if value("amount"):
        points,depth=projected_lattice(image.size,spec,(value("pitch"),value("yaw"),value("angle")))
        # Reuse the existing particle disc mask and fractional tile sampler.
        # Stable far-to-near ordering gives deterministic transparency.
        side=max(8,math.ceil(diameter*2))
        with Image.new("RGBA",(side,side),spec["color"]) as particle:
            particle.putalpha(_shape_mask("disc",side,0).point(lambda n:round(n*value("amount"))))
            for index in np.argsort(-depth,kind="stable"):
                x,y=points[index]
                pad=diameter/2+2
                if x<-pad or y<-pad or x>image.width+pad or y>image.height+pad:
                    continue
                place_rgba(output,particle,(float(x),float(y)),scale=diameter/side,anchor=(side/2,side/2))
    if mix==1:
        return output
    with image.convert("RGBa") as a,output.convert("RGBa") as b:
        result=Image.blend(a,b,mix).convert("RGBA")
    output.close()
    return result
