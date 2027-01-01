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


def _wave_points(points, amplitude, cycles, phase, closed):
    """Bounded continuous transverse displacement of the authored polyline.

    Blend vertex normals so adjacent segments meet at identical positions.
    The phase is in turns and advances over physical source arc length.
    """
    if amplitude==0:
        return points
    if closed and not float(cycles).is_integer():
        raise ValueError("Closed wavy paths require integer cycles")
    points=points+[points[0]] if closed else points
    deltas=[(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:])]
    lengths=[math.hypot(dx,dy) for dx,dy in deltas]
    total=sum(lengths)
    normals=[(-dy/length,dx/length) for (dx,dy),length in zip(deltas,lengths)]
    def joint(a,b):
        x,y=a[0]+b[0],a[1]+b[1]
        length=math.hypot(x,y)
        return (x/length,y/length) if length>1e-8 else b
    vertices=[joint(normals[-1],normals[0]) if closed else normals[0]]
    vertices.extend(joint(a,b) for a,b in zip(normals,normals[1:]))
    vertices.append(vertices[0] if closed else normals[-1])
    out=[]
    position=0.
    samples=max(32,math.ceil(cycles*16))
    for i,(a,b,length) in enumerate(zip(points,points[1:],lengths)):
        steps=max(1,math.ceil(samples*length/total))
        for k in range(steps+int(i==len(lengths)-1 and not closed)):
            t=k/steps
            angle=math.tau*(cycles*(position+t*length)/total+phase)
            nx=(1-t)*vertices[i][0]+t*vertices[i+1][0]
            ny=(1-t)*vertices[i][1]+t*vertices[i+1][1]
            shift=amplitude*math.sin(angle)
            out.append((a[0]+(b[0]-a[0])*t+nx*shift,a[1]+(b[1]-a[1])*t+ny*shift))
        position+=length
    return out


def trimmed_segments(spec,size,start,end,offset=0,reverse=False,*,wave=(0,3,0),arc_order=False,include_spans=False):
    """Extract straight segments by physical pixel arc length, not vertex count."""
    validate_path_spec(spec)
    points=[(a*size[0],b*size[1]) for a,b in spec["points"]]
    if include_spans and (wave[0]!=0 or reverse or spec["closed"]):
        raise ValueError("Segment provenance currently requires a straight open forward path")
    points=_wave_points(points,*wave,spec["closed"])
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
    for index,((a,b),length) in enumerate(zip(zip(points,points[1:]),lengths)):
        if length<=0:
            continue
        for lo,hi in ranges:
            x=max(cursor,lo*total)
            y=min(cursor+length,hi*total)
            if y>x:
                def at(v):
                    if v==cursor:
                        return a
                    if v==cursor+length:
                        return b
                    f=(v-cursor)/length
                    return (a[0]+(b[0]-a[0])*f,a[1]+(b[1]-a[1])*f)
                segment=(at(x),at(y))
                if include_spans:
                    segment=(segment,index,(x-cursor)/length,(y-cursor)/length)
                segments.append((ranges.index((lo,hi)),segment))
        cursor+=length
    if arc_order:
        segments.sort(key=lambda pair:pair[0])
    return [segment for _,segment in segments]


def stroke_coverage(x,y,segments,width,*,taper=(1,1),alpha=(1,1),depth_pairs=None,scene_depth=None,depth_bias=0):
    import numpy as np
    x,y=np.broadcast_arrays(x,y)
    if not segments or width<=0:
        return np.zeros(x.shape,dtype=np.float32)
    d=np.full(x.shape,np.inf,dtype=np.float32)
    if (depth_pairs is None)!=(scene_depth is None) or depth_pairs is not None and len(depth_pairs)!=len(segments):
        raise ValueError("Depth stroke requires matching reciprocal depths and scene plate")
    variable=taper!=(1,1) or alpha!=(1,1) or depth_pairs is not None
    lengths=[math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in segments]
    total=sum(lengths)
    coverage=np.zeros(x.shape,dtype=np.float32) if variable else None
    cursor=0.
    # Cull segments outside this tile's footprint before distance arithmetic.
    pad=width/2+.5
    left,right=float(x.min())-pad,float(x.max())+pad
    top,bottom=float(y.min())-pad,float(y.max())+pad
    for i,(((ax,ay),(bx,by)),arc) in enumerate(zip(segments,lengths)):
        start=cursor
        cursor+=arc
        if max(ax,bx)<left or min(ax,bx)>right or max(ay,by)<top or min(ay,by)>bottom:
            continue
        dx,dy=bx-ax,by-ay
        length=dx*dx+dy*dy
        if length<=1e-12:
            continue
        t=np.clip(((x-ax)*dx+(y-ay)*dy)/length,0,1)
        distance=np.hypot(x-ax-t*dx,y-ay-t*dy)
        if variable:
            position=(start+t*arc)/total
            taper_at=np.where(position<=.5,taper[0]+2*position*(1-taper[0]),
                              taper[1]+2*(1-position)*(1-taper[1]))
            opacity=alpha[0]+position*(alpha[1]-alpha[0])
            candidate=np.where(taper_at>0,np.clip(width/2*taper_at+.5-distance,0,1)*opacity,0)
            if depth_pairs is not None:
                u,v=depth_pairs[i]
                camera_depth=1/((1-t)*u+t*v)
                candidate=np.where(camera_depth<=scene_depth+depth_bias,candidate,0)
            coverage=np.maximum(coverage,candidate)
        else:
            d=np.minimum(d,distance)
    return coverage if variable else np.clip(width/2+.5-d,0,1)


def flatten_cubic_path(segments,closed):
    """Convert bounded absolute cubic control vertices into native path spec.

    Keep straight edges exact and distribute the existing 128-vertex
    budget evenly across curved edges. At most 32 samples per curve.
    Each segment contains (start, control1, control2, end); use None for
    both controls on a straight edge. Closed paths own their final join.
    """
    if not isinstance(segments,list) or not 1<=len(segments)<=127 or type(closed) is not bool:
        raise ValueError("Expected bounded cubic path segments")
    for seg in segments:
        if not isinstance(seg,(tuple,list)) or len(seg)!=4 or (seg[1] is None)!=(seg[2] is None):
            raise ValueError("Expected paired cubic controls")
        for p in (q for q in seg if q is not None):
            if len(p)!=2 or any(type(v) not in (float,int) or not math.isfinite(v) or not 0<=v<=1 for v in p):
                raise ValueError("Cubic path vertices must be normalized")
    if any(a[-1]!=b[0] for a,b in zip(segments,segments[1:])) or closed and segments[-1][-1]!=segments[0][0]:
        raise ValueError("Cubic path must be contiguous")
    curves=sum(seg[1] is not None for seg in segments)
    straight=len(segments)-curves
    budget=MAX_PATH_POINTS-straight-(not closed)
    steps=min(32,budget//curves) if curves else 1
    if steps<1:
        raise ValueError("Cubic path exceeds vertex budget")
    pts=[]
    for a,b,c,d in segments:
        if b is None:
            pts.append(list(a))
            continue
        for i in range(steps):
            t=i/steps
            pts.append([min(1,max(0,(1-t)**3*x+3*(1-t)**2*t*y+3*(1-t)*t*t*z+t**3*v))
                        for x,y,z,v in zip(a,b,c,d)])
    if not closed:
        pts.append(list(segments[-1][-1]))
    return validate_path_spec({"points":pts,"closed":closed})


def filled_path_coverage(x,y,vertices):
    """Render exact native _polygon_distance antialias coverage for a path."""
    import numpy as np
    return np.clip(.5-_polygon_distance(x,y,vertices),0,1)


def rounded_rectangle_path(canvas, corners):
    """Normalized bounded path with independent physical corner radii.

    Corner values are fractions of half the shorter canvas edge, clockwise
    from top left. The existing polygon matte rasterizer handles coverage.
    """
    if (not isinstance(canvas,(tuple,list)) or len(canvas)!=2 or any(type(v) is not int or v<1 for v in canvas)
            or not isinstance(corners,(tuple,list)) or len(corners)!=4
            or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in corners)):
        raise ValueError("Rounded rectangle requires four finite normalized corner radii")
    w,h=canvas
    points=[]
    for f,(x,y),start in zip(corners,((0,0),(w,0),(w,h),(0,h)),(180,270,0,90),strict=True):
        r=f*min(w,h)/2
        if r==0:
            arc=[(x/w,y/h)]
        else:
            cx=x+r if x==0 else x-r
            cy=y+r if y==0 else y-r
            arc=[(min(1,max(0,(cx+r*math.cos(math.radians(start+i*90/12)))/w)),
                  min(1,max(0,(cy+r*math.sin(math.radians(start+i*90/12)))/h))) for i in range(13)]
        for a,b in arc:
            point=[round(a,14),round(b,14)]
            if not points or point!=points[-1]:
                points.append(point)
    if points[0]==points[-1]:
        points.pop()
    return validate_path_spec({"points":points,"closed":True})
