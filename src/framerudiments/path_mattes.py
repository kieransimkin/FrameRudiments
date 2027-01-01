"""Bounded parametric shape coverage for the existing optical matte tile loop."""
import math


def _regular(n,inner=None):
    # Fit actual vertex extents to the authored bounding rectangle. This
    # avoids a hidden aspect or whitespace change for e.g. a five-point star.
    total=n if inner is None else 2*n
    vertices=[(math.cos(math.tau*i/total-math.pi/2)*(1 if inner is None or i%2==0 else inner),
               math.sin(math.tau*i/total-math.pi/2)*(1 if inner is None or i%2==0 else inner))
              for i in range(total)]
    lo_x=min(v[0] for v in vertices)
    hi_x=max(v[0] for v in vertices)
    lo_y=min(v[1] for v in vertices)
    hi_y=max(v[1] for v in vertices)
    return [((x-lo_x)/(hi_x-lo_x),(y-lo_y)/(hi_y-lo_y)) for x,y in vertices]


def _polygon_distance(x,y,vertices):
    import numpy as np
    x,y=np.broadcast_arrays(x,y)
    distance=np.full(x.shape,np.inf,dtype=np.float32)
    inside=np.zeros(x.shape,dtype=bool)
    for (ax,ay),(bx,by) in zip(vertices,vertices[1:]+vertices[:1]):
        dx,dy=bx-ax,by-ay
        length=dx*dx+dy*dy
        if length<=1e-12:
            continue
        t=np.clip(((x-ax)*dx+(y-ay)*dy)/length,0,1)
        distance=np.minimum(distance,np.hypot(x-ax-t*dx,y-ay-t*dy))
        if abs(dy)>1e-12:
            inside ^= ((ay>y)!=(by>y)) & (x < ax+(y-ay)*dx/dy)
    return np.where(inside,-distance,distance)


def path_coverage(mode,x,y,canvas,value):
    import numpy as np
    width,height=value("path_width")*canvas[0],value("path_height")*canvas[1]
    if width<=0 or height<=0:
        return np.zeros(np.broadcast_shapes(x.shape,y.shape),dtype=np.float32)
    if mode=="path_ellipse":
        distance=(np.hypot(x/(width/2),y/(height/2))-1)*min(width,height)/2
    elif mode in ("path_rectangle","path_slider"):
        if mode=="path_slider":
            progress=value("path_progress")
            if progress<=0:
                return np.zeros(np.broadcast_shapes(x.shape,y.shape),dtype=np.float32)
            x=x+width*(1-progress)/2
            width*=progress
        radius=value("path_corner")*min(width,height)/2
        u=np.abs(x)-width/2+radius
        v=np.abs(y)-height/2+radius
        distance=np.hypot(np.maximum(u,0),np.maximum(v,0))+np.minimum(np.maximum(u,v),0)-radius
    else:
        if mode=="path_polygon":
            vertices=_regular(round(value("path_sides")))
        elif mode=="path_star":
            vertices=_regular(round(value("path_sides")),value("path_inner_ratio"))
        elif mode=="path_triangle":
            vertices=[(0,1),(value("path_top_offset"),0),(1,1)]
        elif mode=="path_arrow":
            shaft=value("path_shaft")/2
            head=1-value("path_head")
            vertices=[(0,.5-shaft),(head,.5-shaft),(head,0),(1,.5),
                      (head,1),(head,.5+shaft),(0,.5+shaft)]
        else:
            raise ValueError("Unknown native path shape")
        pixels=[((a-.5)*width,(b-.5)*height) for a,b in vertices]
        distance=_polygon_distance(x,y,pixels)
    return np.clip(.5-distance,0,1)


MAX_PATH_POINTS=128


def validate_path_spec(spec):
    if not isinstance(spec,dict) or set(spec)!={"points","closed"} or type(spec["closed"]) is not bool:
        raise ValueError("Explicit path needs points and boolean closed")
    pts=spec["points"]
    if not isinstance(pts,list) or not 2<=len(pts)<=MAX_PATH_POINTS:
        raise ValueError("Explicit path needs 2..128 vertices")
    for v in pts:
        if (not isinstance(v,list) or len(v)!=2 or
            any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=1 for x in v)):
            raise ValueError("Path coordinates must be normalized finite pairs")
    if spec["closed"] and len(pts)<3:
        raise ValueError("Closed path needs at least three vertices")
    if any(a==b for a,b in zip(pts,pts[1:])) or spec["closed"] and pts[0]==pts[-1]:
        raise ValueError("Path must not repeat adjacent or closing vertices")
    return spec


def trimmed_segments(spec,size,start,end,offset=0,reverse=False):
    """Extract straight segments by physical pixel arc length, not vertex count."""
    validate_path_spec(spec)
    points=[(a*size[0],b*size[1]) for a,b in spec["points"]]
    if reverse:
        # A closed path keeps its authored starting point while reversing.
        points=[points[0],*reversed(points[1:])] if spec["closed"] else list(reversed(points))
    if spec["closed"]:
        points.append(points[0])
    lengths=[math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:])]
    total=sum(lengths)
    if total<=0 or start==end:
        return []
    if spec["closed"]:
        span=end-start if end>=start else end-start+1
        if span>=1:
            ranges=[(0,1)]
        else:
            lo=(start+offset)%1
            hi=lo+span
            ranges=[(lo,hi)] if hi<=1 else [(lo,1),(0,hi-1)]
    else:
        lo,hi=max(0,start+offset),min(1,end+offset)
        if hi<=lo:
            return []
        ranges=[(lo,hi)]
    segments=[]
    cursor=0
    for (a,b),length in zip(zip(points,points[1:]),lengths):
        if length<=0:
            continue
        for lo,hi in ranges:
            x=max(cursor,lo*total)
            y=min(cursor+length,hi*total)
            if y>x:
                def at(v):
                    f=(v-cursor)/length
                    return (a[0]+(b[0]-a[0])*f,a[1]+(b[1]-a[1])*f)
                segments.append((at(x),at(y)))
        cursor+=length
    return segments


def stroke_coverage(x,y,segments,width):
    import numpy as np
    x,y=np.broadcast_arrays(x,y)
    if not segments or width<=0:
        return np.zeros(x.shape,dtype=np.float32)
    d=np.full(x.shape,np.inf,dtype=np.float32)
    # Cull segments outside this tile's footprint before distance arithmetic.
    pad=width/2+.5
    left,right=float(x.min())-pad,float(x.max())+pad
    top,bottom=float(y.min())-pad,float(y.max())+pad
    for (ax,ay),(bx,by) in segments:
        if max(ax,bx)<left or min(ax,bx)>right or max(ay,by)<top or min(ay,by)>bottom:
            continue
        dx,dy=bx-ax,by-ay
        length=dx*dx+dy*dy
        if length<=1e-12:
            continue
        t=np.clip(((x-ax)*dx+(y-ay)*dy)/length,0,1)
        d=np.minimum(d,np.hypot(x-ax-t*dx,y-ay-t*dy))
    return np.clip(width/2+.5-d,0,1)
