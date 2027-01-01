"""Normalized projective corner pin using the shared premultiplied inverse sampler."""
import math


def inverse_homography(corners):
    import numpy as np
    # Ordered perimeter TL, TR, BR, BL; crossed, collinear and near-zero-area
    # quads aren't a valid single projective plate.
    dst=np.asarray(corners,dtype=np.float64)
    if dst.shape!=(4,2) or not np.isfinite(dst).all():
        raise ValueError("Corner pin requires four finite coordinate pairs")
    edges=np.roll(dst,-1,axis=0)-dst
    next_edges=np.roll(edges,-1,axis=0)
    cross=edges[:,0]*next_edges[:,1]-edges[:,1]*next_edges[:,0]
    if not (np.all(cross>1e-8) or np.all(cross< -1e-8)):
        raise ValueError("Corner pin requires a convex nondegenerate quadrilateral")
    src=((0,0),(1,0),(1,1),(0,1))
    system=[]
    target=[]
    for (u,v),(x,y) in zip(src,dst):
        system.extend(([u,v,1,0,0,0,-u*x,-v*x],[0,0,0,u,v,1,-u*y,-v*y]))
        target.extend((x,y))
    system=np.asarray(system,dtype=np.float64)
    if np.linalg.cond(system)>1e10:
        raise ValueError("Corner pin homography is ill-conditioned")
    try:
        matrix=np.append(np.linalg.solve(system,target),1).reshape(3,3)
        denominators=[matrix[2,0]*u+matrix[2,1]*v+1 for u,v in src]
        if min(denominators)<1e-8:
            raise ValueError("Corner pin perspective pole crosses the source")
        inverse=np.linalg.inv(matrix)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Corner pin homography is singular") from exc
    if not np.isfinite(inverse).all() or not math.isfinite(float(np.linalg.det(matrix))):
        raise ValueError("Corner pin matrix is nonfinite")
    return inverse


def inverse_coordinates(x,y,size,matrix):
    import numpy as np
    w,h=size
    # Normalized canvas-edge coordinates; pixel centres are half a pixel in.
    u,v=(x+.5)/w,(y+.5)/h
    denominator=matrix[2,0]*u+matrix[2,1]*v+matrix[2,2]
    valid=np.abs(denominator)>1e-12
    sx=np.divide(matrix[0,0]*u+matrix[0,1]*v+matrix[0,2],denominator,
                 out=np.full_like(u,-1e6),where=valid)*w-.5
    sy=np.divide(matrix[1,0]*u+matrix[1,1]*v+matrix[1,2],denominator,
                 out=np.full_like(v,-1e6),where=valid)*h-.5
    # Bound far-offscreen projections before integer conversion in the shared
    # sampler; all such points are outside the transparent source footprint.
    return np.clip(sx,-1e6,1e6),np.clip(sy,-1e6,1e6)
