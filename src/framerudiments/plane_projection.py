"""Planar perspective through the existing native camera and corner-pin math."""
import math

REFERENCE_HEIGHT=40*math.tan(math.radians(22.5))
PLANE_DEFAULTS={
    "plane_height":REFERENCE_HEIGHT,"plane_fov":45.,
    "plane_eye_x":0.,"plane_eye_y":0.,"plane_eye_z":20.,
    "plane_target_x":0.,"plane_target_y":0.,"plane_target_z":0.,
    "plane_translate_x":0.,"plane_translate_y":0.,"plane_translate_z":0.,
    "plane_rotate_x":0.,"plane_rotate_y":0.,"plane_rotate_z":0.,
    "plane_scale_x":1.,"plane_scale_y":1.,
}
PLANE_RANGES={
    "plane_height":(.01,100),"plane_fov":(5,150),
    **{k:(-100,100) for k in PLANE_DEFAULTS if any(k.startswith(p) for p in
       ("plane_eye_","plane_target_","plane_translate_"))},
    **{k:(-3600,3600) for k in PLANE_DEFAULTS if k.startswith("plane_rotate_")},
    "plane_scale_x":(.01,10),"plane_scale_y":(.01,10),
}


def plane_identity(config):
    return all(config.get(k,v)==v for k,v in PLANE_DEFAULTS.items())


def validate_camera(config):
    eye=[config.get("plane_eye_"+a,PLANE_DEFAULTS["plane_eye_"+a]) for a in "xyz"]
    target=[config.get("plane_target_"+a,0) for a in "xyz"]
    if math.dist(eye,target)<1e-6:
        raise ValueError("Perspective camera eye and target must be distinct")


def project_plane(size,config):
    import numpy as np
    from .corner_pin import inverse_homography
    validate_camera(config)
    def v(k):
        return config.get(k,PLANE_DEFAULTS[k])
    aspect=size[0]/size[1]
    height=v("plane_height")*v("plane_scale_y")
    width=v("plane_height")*aspect*v("plane_scale_x")
    points=np.array([[-width/2,height/2,0,1],[width/2,height/2,0,1],
                     [width/2,-height/2,0,1],[-width/2,-height/2,0,1]],dtype=np.float64)
    points[:,:3]=points[:,:3]@rotation_matrix([v("plane_rotate_"+k) for k in "xyz"]).T+[v("plane_translate_"+a) for a in "xyz"]
    corners=project_world_points(size,points[:,:3],config)
    if np.any(np.abs(corners)>3):
        raise ValueError("Projected corners exceed native projective bounds")
    inverse_homography(corners)
    return corners.tolist()


def rotation_matrix(angles):
    import numpy as np
    ax,ay,az=map(math.radians,angles)
    sx,sy,sz=math.sin(ax),math.sin(ay),math.sin(az)
    cx,cy,cz=math.cos(ax),math.cos(ay),math.cos(az)
    rx=np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])
    ry=np.array([[cy,0,sy],[0,1,0],[-sy,0,cy]])
    rz=np.array([[cz,-sz,0],[sz,cz,0],[0,0,1]])
    return rz@ry@rx


def project_world_points(size,points,config,*,return_depth=False):
    """Project bounded path/plane vertices using the native camera matrices."""
    try:
        count=len(points)
    except TypeError:
        raise ValueError("Expected 2..128 finite world-coordinate vertices") from None
    if count<2:
        raise ValueError("Expected 2..128 finite world-coordinate vertices")
    return project_world_point_batch(size,points,config,return_depth=return_depth,max_points=128)


def project_world_point_batch(size,points,config,*,return_depth=False,max_points=65536):
    """Use the same vectorized camera math for explicit bounded point clouds."""
    if type(max_points) is not int or not 1<=max_points<=65536:
        raise ValueError("Invalid world point batch budget")
    import numpy as np
    from .gpu_spatial_backend import _look_at,_perspective
    validate_camera(config)
    def v(k):
        return config.get(k,PLANE_DEFAULTS[k])
    points=np.asarray(points,dtype=np.float64)
    if points.ndim!=2 or points.shape[1]!=3 or not 1<=len(points)<=max_points or not np.isfinite(points).all():
        raise ValueError("Expected bounded finite world-coordinate vertices")
    view=_look_at(np,[v("plane_eye_"+a) for a in "xyz"],[v("plane_target_"+a) for a in "xyz"],[0,1,0])
    projection=_perspective(np,v("plane_fov"),size[0]/size[1])
    clip=np.column_stack((points,np.ones(len(points))))@(projection@view).T
    if not np.isfinite(clip).all() or np.any(clip[:,3]<=.1):
        raise ValueError("Perspective geometry crosses or lies behind the near plane")
    xy=clip[:,:2]/clip[:,3,None]
    projected=np.column_stack(((xy[:,0]+1)/2,(1-xy[:,1])/2))
    return (projected,clip[:,3]) if return_depth else projected
