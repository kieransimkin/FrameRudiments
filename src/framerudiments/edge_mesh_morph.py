"""Continuous two-image morph using an edge-fitted shared triangular handle grid.

The same topology is fitted to both sources, then every vertex follows one
continuous linear path. Every output triangle samples both registered source
triangles. No generated intermediates, timed reveals, or independent patch fades.
"""
import math

import numpy as np
from PIL import Image

from .effect_graph_transition_geometry import _sample
from .structure_morph import ANALYSIS_MAX, TILE_ROWS, _analysis, StructureMorph

GRID_CELLS=12
MIN_AREA_RATIO=.06


def _edges(cv2,gray):
    smooth=cv2.GaussianBlur(gray,(0,0),1.5)
    gx=cv2.Sobel(smooth,cv2.CV_32F,1,0)
    gy=cv2.Sobel(smooth,cv2.CV_32F,0,1)
    magnitude=np.hypot(gx,gy)
    upper=max(15.,float(np.percentile(magnitude,83)))
    mask=cv2.Canny(smooth,upper*.4,upper,L2gradient=True)>0
    strength=np.clip(magnitude/max(upper,1),0,3)/3
    norm=np.maximum(magnitude*magnitude,1e-6)
    orientation=np.stack(((gx*gx-gy*gy)/norm,2*gx*gy/norm),axis=-1)
    distance=cv2.distanceTransform((~mask).astype(np.uint8),cv2.DIST_L2,5) if mask.any() else None
    return mask,strength,orientation,distance


def _candidates(edge,centre,radius):
    mask,strength,orientation,_=edge
    h,w=mask.shape
    x,y=centre
    start_radius=radius
    if not mask.any():
        return centre[None,:],np.array([.55]),np.zeros((1,2)),radius,False
    # A featureless grid cell is not a reason to leave a handle at an arbitrary
    # position. Search outward until an actual contour is available. Different
    # handles may choose the same connected contour; the topology proof, not
    # a one-to-one constraint, determines their minimum separation.
    while True:
        x0,x1=max(0,math.floor(x-radius)),min(w,math.ceil(x+radius)+1)
        y0,y1=max(0,math.floor(y-radius)),min(h,math.ceil(y+radius)+1)
        yy,xx=np.where(mask[y0:y1,x0:x1])
        yy,xx=yy+y0,xx+x0
        points=np.stack((xx,yy),axis=-1).astype(np.float64)
        distance=np.sum((points-centre)**2,axis=1)/radius**2
        valid=distance<=1
        points,yy,xx,distance=points[valid],yy[valid],xx[valid],distance[valid]
        if len(points):
            break
        radius=min(math.hypot(w,h)+1,radius*1.8)
    cost=distance-.38*strength[yy,xx]
    order=np.argsort(cost,kind="stable")
    selected=[]
    for i in order:
        if all(np.linalg.norm(points[i]-points[j])>=max(2.,start_radius*.12) for j in selected):
            selected.append(i)
        if len(selected)==8:
            break
    return points[selected],cost[selected],orientation[yy[selected],xx[selected]],radius,True


def _contour_paths(cv2,edge,limit=24,samples=32):
    """Trace real edge components as curves rather than independent pixels."""
    contours,_=cv2.findContours(edge[0].astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)
    h,w=edge[0].shape
    paths=[]
    for contour in contours:
        pts=contour[:,0].astype(np.float64)
        if len(pts)<12:
            continue
        closed=np.vstack((pts,pts[0]))
        dist=np.concatenate(([0.],np.cumsum(np.linalg.norm(np.diff(closed,axis=0),axis=1))))
        if dist[-1]<min(w,h)*.08:
            continue
        query=np.linspace(0,dist[-1],samples,endpoint=False)
        sampled=np.column_stack([np.interp(query,dist,closed[:,k]) for k in range(2)])
        extent=np.ptp(sampled,axis=0)
        if np.linalg.norm(extent)<min(w,h)*.04:
            continue
        centre=sampled.mean(axis=0)
        scale=max(1.,float(np.linalg.norm(extent)))
        normalized=(sampled-centre)/scale
        paths.append((dist[-1],sampled,normalized,centre,scale))
    return sorted(paths,key=lambda item:-item[0])[:limit]


def _matched_paths(cv2,ea,eb):
    a,b=_contour_paths(cv2,ea),_contour_paths(cv2,eb)
    h,w=ea[0].shape
    candidates=[]
    for i,aa in enumerate(a):
        for j,bb in enumerate(b):
            centre_distance=float(np.sum(((aa[3]-bb[3])/np.array([w,h]))**2))
            size_delta=abs(math.log(aa[4]/bb[4]))
            if centre_distance>.50 or size_delta>2.2:
                continue
            # Cyclic curve start and direction are extractor artefacts; fit both
            # explicitly. Corresponding samples now share the same curve label.
            choices=[]
            for reverse in (False,True):
                normalized=bb[2][::-1] if reverse else bb[2]
                original=bb[1][::-1] if reverse else bb[1]
                for shift in range(len(normalized)):
                    shape=float(np.mean(np.sum((aa[2]-np.roll(normalized,shift,axis=0))**2,axis=1)))
                    choices.append((shape,reverse,shift,original))
            shape,reverse,shift,ordered=min(choices,key=lambda row:row[0])
            cost=1.8*centre_distance+.45*shape+.08*size_delta
            candidates.append((cost,i,j,aa[1],np.roll(ordered,shift,axis=0)))
    used_a,used_b=set(),set()
    matches=[]
    for cost,i,j,ap,bp in sorted(candidates,key=lambda row:row[0]):
        if cost>.075 or i in used_a or j in used_b:
            continue
        matches.append((ap,bp,cost))
        used_a.add(i)
        used_b.add(j)
    return matches


def _mass_grid(cv2,edge,nx,ny):
    """Fit the large-scale lattice to contour density, retaining positive spacing."""
    mask,strength,_,_=edge
    h,w=mask.shape
    mass=cv2.GaussianBlur(mask.astype(np.float32)*(.2+strength),(0,0),
                          max(1.,min(w,h)/30))
    def coords(values,count,length):
        uniform=np.linspace(0,length-1,count+1)
        if float(values.sum())<1e-6:
            return uniform
        # Uniform mass floor avoids collapsing featureless areas into tiny
        # cells, while cumulative edge mass carries major structure changes.
        values=values/max(float(values.mean()),1e-6)+.12
        cdf=np.concatenate(([0.],np.cumsum(values,dtype=np.float64)))
        cdf/=cdf[-1]
        adaptive=np.interp(np.linspace(0,1,count+1),cdf,np.arange(length+1))
        adaptive=np.clip(adaptive-.5,0,length-1)
        return .86*adaptive+.14*uniform
    ys,xs=coords(mass.sum(axis=1),ny,h),coords(mass.sum(axis=0),nx,w)
    y,x=np.meshgrid(ys,xs,indexing="ij")
    # Follow contour density within broad row/column bands as well as the
    # global silhouette. This permits nonseparable motion, still on one grid.
    rows=np.arange(h)
    cols=np.arange(w)
    for j,centre in enumerate(ys[1:-1],1):
        weights=np.exp(-.5*((rows-centre)/max(1,h/ny*1.4))**2)
        x[j]=.50*xs+.50*coords(weights@mass,nx,w)
    for i,centre in enumerate(xs[1:-1],1):
        weights=np.exp(-.5*((cols-centre)/max(1,w/nx*1.4))**2)
        y[:,i]=.65*ys+.35*coords(mass@weights,ny,h)
    grid=np.stack((x,y),axis=-1)
    # Frame corners and perimeter are fixed in the two-image working space.
    grid[0,:,0]=grid[-1,:,0]=np.linspace(0,w-1,nx+1)
    grid[:,0,1]=grid[:,-1,1]=np.linspace(0,h-1,ny+1)
    return grid.reshape(-1,2)


def _triangles(nx,ny):
    result=[]
    stride=nx+1
    for y in range(ny):
        for x in range(nx):
            a=y*stride+x
            b,c,d=a+1,a+stride,a+stride+1
            # Same edge sharing and orientation in every mesh.
            if (x+y)%2:
                result.extend(((a,b,c),(b,d,c)))
            else:
                result.extend(((a,b,d),(a,d,c)))
    return np.asarray(result,dtype=np.int32)


def _cross(a,b):
    return a[...,0]*b[...,1]-a[...,1]*b[...,0]


def _area_ratios(a,b,tri,base):
    """Exact quadratic area extrema across every continuous intermediate mesh."""
    first,last=a[tri],b[tri]
    e=first[:,1]-first[:,0]
    f=first[:,2]-first[:,0]
    de=(last[:,1]-last[:,0])-e
    df=(last[:,2]-last[:,0])-f
    c0=_cross(e,f)
    c1=_cross(de,f)+_cross(e,df)
    c2=_cross(de,df)
    t=np.clip(np.divide(-c1,2*c2,out=np.zeros_like(c1),where=np.abs(c2)>1e-12),0,1)
    minimum=np.minimum(np.minimum(c0,c0+c1+c2),c0+c1*t+c2*t*t)
    nominal=_cross(base[tri][:,1]-base[tri][:,0],base[tri][:,2]-base[tri][:,0])
    return minimum/nominal


def _minimum_area_ratio(a,b,tri,base):
    return float(np.min(_area_ratios(a,b,tri,base)))


def _relax_local(safe_a,safe_b,desired_a,desired_b,tri,base):
    """Relax only handles involved in a failing triangle, not the whole grid."""
    scale=np.ones(len(base))
    for _ in range(80):
        a=safe_a+(desired_a-safe_a)*scale[:,None]
        b=safe_b+(desired_b-safe_b)*scale[:,None]
        ratios=_area_ratios(a,b,tri,base)
        bad=ratios<MIN_AREA_RATIO
        if not bad.any():
            return a,b,scale
        scale[np.unique(tri[bad])]*=.72
    # Proven safe baseline; no foldovers are permitted even on a flat contour.
    return safe_a.copy(),safe_b.copy(),np.zeros(len(base))


def _area_terms(a,b,tri,base):
    first,last=a[tri],b[tri]
    e=first[:,1]-first[:,0]
    f=first[:,2]-first[:,0]
    de=(last[:,1]-last[:,0])-e
    df=(last[:,2]-last[:,0])-f
    nominal=_cross(base[tri][:,1]-base[tri][:,0],base[tri][:,2]-base[tri][:,0])
    return _cross(e,f)/nominal,(_cross(de,f)+_cross(e,df))/nominal,_cross(de,df)/nominal


def _nonfolding_with_endpoint_collapses(a,b,tri,base):
    """A face may collapse to a line at ONE endpoint, never in the interior."""
    c0,c1,c2=_area_terms(a,b,tri,base)
    cend=c0+c1+c2
    eps=1e-8
    if np.any(c0< -eps)|np.any(cend< -eps)|np.any((c0<=eps)&(cend<=eps)):
        return False
    t=np.divide(-c1,2*c2,out=np.zeros_like(c1),where=c2>eps)
    interior=(c2>eps)&(t>eps)&(t<1-eps)
    values=c0+c1*t+c2*t*t
    return not np.any(interior&(values<=eps))



def _mask_boundary_landmarks(cv2,first,second,size):
    """Coherent silhouette correspondence from two reviewed region masks."""
    w,h=size
    def path(mask):
        with mask.convert("L") as gray, gray.resize(size,Image.Resampling.BILINEAR) as scaled:
            binary=np.uint8(np.asarray(scaled)>127)
        contours,_=cv2.findContours(binary,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)
        if not contours:
            return None
        contour=max(contours,key=cv2.contourArea)[:,0].astype(np.float64)
        if len(contour)<6:
            return None
        curve=np.vstack((contour,contour[0]))
        dist=np.concatenate(([0.],np.cumsum(np.linalg.norm(np.diff(curve,axis=0),axis=1))))
        if dist[-1]<=0:
            return None
        step=np.linspace(0,dist[-1],48,endpoint=False)
        return np.column_stack([np.interp(step,dist,curve[:,k]) for k in range(2)])
    a,b=path(first),path(second)
    if a is None or b is None:
        return []
    scale=np.array([w-1,h-1])
    aa=a/scale
    options=[]
    for reverse in (False,True):
        bb=b[::-1] if reverse else b
        for shift in range(len(bb)):
            aligned=np.roll(bb,shift,axis=0)/scale
            # Absolute position discourages topologically inverted matches.
            score=float(np.mean(np.sum((aa-aligned)**2,axis=1)))
            options.append((score,aligned))
    _,bb=min(options,key=lambda row:row[0])
    result=[]
    for p,q in zip(aa[::2],bb[::2]):
        # Frame-clipped mask boundary is not an independently moving contour.
        if min(*p,*q)<.025 or max(*p,*q)>.975:
            continue
        result.append({"from":p.tolist(),"to":q.tolist()})
    return result


def _signed_distance(cv2,mask,size):
    with mask.convert("L") as gray:
        with gray.resize(size,Image.Resampling.BILINEAR) as scaled:
            inside=(np.asarray(scaled)>127).astype(np.uint8)
    if inside.min()==inside.max():
        return None
    outside=1-inside
    return cv2.distanceTransform(inside,cv2.DIST_L2,5)-cv2.distanceTransform(outside,cv2.DIST_L2,5)


def _region_visibility(cv2,da,db,map_a,map_b,p,working_size,analysis_size,conf_a=None,conf_b=None):
    """Geometric visibility of an interpolated signed-distance boundary.

    The same foreground is interpolated as a contour, not a layer opacity.
    Unmatched pixels are assigned to the material on the corresponding side
    of the moving surface. Only the narrow coverage edge is antialiased.
    """
    w,h=working_size
    sw,sh=analysis_size
    def sample(distance,coords):
        x=(coords[...,0]+.5)*sw/w-.5
        y=(coords[...,1]+.5)*sh/h-.5
        return cv2.remap(distance,x,y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    a,b=sample(da,map_a),sample(db,map_b)
    # Positive distance is inside. The morph of these fields represents the
    # evolving contour. The feather is a spatial pixel width, not a timer.
    evolving=(1-p)*a+p*b
    width=max(sw/w,sh/h)*1.2
    t=np.clip((evolving+width)/(2*width),0,1)
    foreground=t*t*(3-2*t)
    # In regions with matching membership, prefer the surface with greater
    # geometric interior support. This is a contour-based visibility frontier
    # rather than an independently timed patch reveal. Only verified same-
    # surface motion is blended through the full transition.
    support=p*np.abs(b)-(1-p)*np.abs(a)
    r=np.clip((support+width)/(2*width),0,1)
    visible=r*r*(3-2*r)
    if conf_a is not None and conf_b is not None:
        reliable=np.clip((np.minimum(sample(conf_a,map_a),sample(conf_b,map_b))-.18)/.62,0,1)
        visible=reliable*p+(1-reliable)*visible
    return np.where((a>=0)==(b>=0),visible,np.where(b>=0,foreground,1-foreground)).astype(np.float32)


def _edge_distance(cv2,distance,points):
    if distance is None or not len(points):
        return None
    return float(cv2.remap(distance,points[:,0,None].astype(np.float32),
                           points[:,1,None].astype(np.float32),cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_REPLICATE).mean())


def validate_mesh_controls(config):
    style=config.get("transition_style")
    default="local" if style=="edge_mesh_region_morph" else ("strong" if style=="edge_mesh_strong_morph" else "network")
    match_mode=config.get("mesh_match_mode",default)
    if match_mode not in ("local","network","strong"):
        raise ValueError("mesh_match_mode must be local, network or strong")
    if style=="edge_mesh_strong_morph" and match_mode!="strong":
        raise ValueError("edge_mesh_strong_morph requires strong match mode")
    cells=config.get("mesh_cells",16 if match_mode in ("network","strong") else GRID_CELLS)
    if type(cells) is not int or not 4<=cells<=24:
        raise ValueError("mesh_cells must be an integer from 4 to 24")
    anchors=config.get("mesh_landmarks",[])
    if not isinstance(anchors,list) or len(anchors)>48:
        raise ValueError("mesh_landmarks must contain at most 48 paired contour points")
    for row in anchors:
        if not isinstance(row,dict) or set(row)!={"from","to"}:
            raise ValueError("Each mesh landmark needs a from and to contour coordinate")
        for point in row.values():
            if (not isinstance(point,(tuple,list)) or len(point)!=2
                    or any(type(v) not in (float,int) or not math.isfinite(v) or not 0<=v<=1 for v in point)):
                raise ValueError("Mesh landmark coordinates must be normalized x,y in [0,1]")
    occlusion=config.get("mesh_occlusion",False)
    if type(occlusion) is not bool:
        raise ValueError("mesh_occlusion must be boolean")
    return cells,anchors,occlusion,match_mode


def _snap_near(edge,point,radius):
    mask=edge[0]
    h,w=mask.shape
    x,y=point
    x0,x1=max(0,math.floor(x-radius)),min(w,math.ceil(x+radius)+1)
    y0,y1=max(0,math.floor(y-radius)),min(h,math.ceil(y+radius)+1)
    yy,xx=np.where(mask[y0:y1,x0:x1])
    points=np.stack((xx+x0,yy+y0),axis=1)
    if not len(points):
        raise ValueError("Authored landmark has no nearby detected contour")
    distance=np.linalg.norm(points-point,axis=1)
    index=int(np.argmin(distance))
    if distance[index]>radius:
        raise ValueError("Authored landmark has no nearby detected contour")
    return points[index].astype(np.float64),float(distance[index])


def _landmark_rows(a,b,base,tri,ea,eb,anchors,w,h,interior):
    """Fit paired contour landmarks with a bounded elastic least squares solve."""
    if not anchors:
        return a,b,None
    rows=[]
    target_a=[]
    target_b=[]
    snap_errors=[]
    scale=np.array([w-1,h-1])
    for anchor in anchors:
        # A nominated contour point can be supplied by a visual analyst or
        # feature matcher. Snap locally; do not invent an edge position.
        radius=max(3.,min(w,h)*.045)
        ap,ae=_snap_near(ea,np.asarray(anchor["from"])*scale,radius)
        bp,be=_snap_near(eb,np.asarray(anchor["to"])*scale,radius)
        common=(ap+bp)*.5
        vertices=base[tri]
        e=vertices[:,1]-vertices[:,0]
        f=vertices[:,2]-vertices[:,0]
        delta=common-vertices[:,0]
        det=_cross(e,f)
        u=_cross(delta,f)/det
        v=_cross(e,delta)/det
        matches=np.flatnonzero((u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7))
        if not len(matches):
            raise ValueError("Landmark pair lies outside the common mesh")
        k=matches[0]
        row=np.zeros(len(base))
        row[tri[k]]=(1-u[k]-v[k],u[k],v[k])
        rows.append(row)
        target_a.append(ap)
        target_b.append(bp)
        snap_errors.append([ae,be])
    rows=np.asarray(rows)
    target_a,target_b=np.asarray(target_a),np.asarray(target_b)
    # Keep the boundary fixed. Penalize deviations from the already fitted
    # mesh and differential neighbor motion so landmark edits spread smoothly.
    boundary=np.setdiff1d(np.arange(len(base)),interior)
    graph=np.zeros((len(base),len(base)),dtype=np.float64)
    for i,j,k in tri:
        for x,y in ((i,j),(i,k),(j,k)):
            graph[x,y]=graph[y,x]=1
    lap=np.diag(graph.sum(axis=1))-graph
    weights=30.
    matrix=np.concatenate((np.eye(len(interior)),3.5*lap[:,interior],weights*rows[:,interior]),axis=0)
    def solve(existing,targets):
        rhs=np.concatenate((np.zeros((len(interior),2)),np.zeros((len(base),2)),
                           weights*(targets-rows@existing)),axis=0)
        solved=existing.copy()
        solved[interior]+=np.linalg.lstsq(matrix,rhs,rcond=None)[0]
        solved[boundary]=existing[boundary]
        return solved
    desired_a,desired_b=solve(a,target_a),solve(b,target_b)
    p,q,relax=_relax_local(a,b,desired_a,desired_b,tri,base)
    factor=float(relax[interior].mean())
    def residual(left,right):
        return float(np.concatenate((np.linalg.norm(rows@left-target_a,axis=1),
                                     np.linalg.norm(rows@right-target_b,axis=1))).mean())
    return p,q,{"count":len(rows),"relaxation_scale":factor,"snap_errors":snap_errors,
               "mean_residual_before":residual(a,b),"mean_residual_after":residual(p,q)}


def _inverse_lattice(vertices,base,tri,shape):
    """For every analysis pixel, map its containing triangle to common space."""
    h,w=shape
    result=np.zeros((h,w,2),np.float64)
    assigned=np.zeros((h,w),bool)
    for face in tri:
        v=vertices[face]
        x0,y0=np.maximum(0,np.floor(v.min(axis=0)).astype(int))
        x1,y1=np.minimum([w-1,h-1],np.ceil(v.max(axis=0)).astype(int))
        x,y=np.meshgrid(np.arange(x0,x1+1),np.arange(y0,y1+1))
        delta=np.stack((x,y),axis=-1)-v[0]
        e,f=v[1]-v[0],v[2]-v[0]
        det=_cross(e,f)
        u=_cross(delta,f)/det
        z=_cross(e,delta)/det
        region=np.s_[y0:y1+1,x0:x1+1]
        accept=(u>=-1e-8)&(z>=-1e-8)&(u+z<=1+1e-8)&(~assigned[region])
        b=base[face]
        mapped=b[0]+u[...,None]*(b[1]-b[0])+z[...,None]*(b[2]-b[0])
        result[region][accept]=mapped[accept]
        assigned[region][accept]=True
    if not assigned.all():
        raise ValueError("Coarse mesh failed to cover the full lattice")
    return result


def _coarse_structure_grid(cv2,gray,edge,nx,ny):
    """Use broad, persistent contrast changes rather than just fine texture."""
    h,w=gray.shape
    sigma=max(1.,min(w,h)/28.)
    coarse=_edges(cv2,cv2.GaussianBlur(gray,(0,0),sigma))
    medium=_edges(cv2,cv2.GaussianBlur(gray,(0,0),sigma*.45))
    fine=_mass_grid(cv2,edge,nx,ny)
    if coarse[0].sum()<max(24,min(w,h)//3):
        return .6*_mass_grid(cv2,medium,nx,ny)+.4*fine
    return .78*_mass_grid(cv2,coarse,nx,ny)+.17*_mass_grid(cv2,medium,nx,ny)+.05*fine


def _fit_network(a,b,base,tri,ea,eb,interior,strong=False):
    """Distribution-weighted whole-network fit on the same shared mesh."""
    from .edge_network_matching import match_edge_network
    ca=_inverse_lattice(a,base,tri,ea[0].shape) if strong else None
    cb=_inverse_lattice(b,base,tri,eb[0].shape) if strong else None
    matched=match_edge_network(ea,eb,ca,cb)
    if matched is None:
        return a,b,{"method":"insufficient-contours","all_detected_edges_assigned":False}
    target_a,target_b,weights,evidence=matched
    common=(target_a+target_b)*.5 if not strong else (
        ca[target_a[:,1].astype(int),target_a[:,0].astype(int)]+
        cb[target_b[:,1].astype(int),target_b[:,0].astype(int)])*.5
    # Every midpoint lies in one triangle of the regular reference mesh.
    # Build sparse three-vertex barycentric rows and accumulate the normal
    # equations directly. This avoids a pixels-by-handles dense allocation.
    width,height=base.max(axis=0)
    nx=len(np.unique(base[:,0]))-1
    ny=len(np.unique(base[:,1]))-1
    gx=np.clip(common[:,0]*nx/width,0,nx)
    gy=np.clip(common[:,1]*ny/height,0,ny)
    ix=np.minimum(gx.astype(int),nx-1)
    iy=np.minimum(gy.astype(int),ny-1)
    faces=2*(iy*nx+ix)
    # Determine the containing face from the actual topology (works with
    # either diagonal orientation).
    def barycentric(face):
        vertices=base[tri[face]]
        e=vertices[:,1]-vertices[:,0]
        f=vertices[:,2]-vertices[:,0]
        delta=common-vertices[:,0]
        det=_cross(e,f)
        u=_cross(delta,f)/det
        v=_cross(e,delta)/det
        return np.stack((1-u-v,u,v),axis=1)
    coordinates=barycentric(faces)
    other=np.min(coordinates,axis=1)<-1e-8
    faces+=other
    coordinates=barycentric(faces)
    if coordinates.min()<-1e-7:
        raise ValueError("Matched edge pair lies outside the common grid")
    nodes=tri[faces]
    # Smooth displacement with a sparse distribution-weighted data term.
    connectivity=np.zeros((len(base),len(base)))
    for i,j,k in tri:
        for x,y in ((i,j),(i,k),(j,k)):
            connectivity[x,y]=connectivity[y,x]=1
    lap=np.diag(connectivity.sum(axis=1))-connectivity
    data_weight,identity_weight,smooth_weight=(14.,.35,1.7) if strong else (6.,.65,3.5)
    squared=(data_weight*weights)**2
    normal=identity_weight**2*np.eye(len(base))+smooth_weight**2*(lap.T@lap)
    for j in range(3):
        for k in range(3):
            np.add.at(normal,(nodes[:,j],nodes[:,k]),squared*coordinates[:,j]*coordinates[:,k])
    matrix=normal[np.ix_(interior,interior)]
    def projected(existing):
        return np.sum(existing[nodes]*coordinates[...,None],axis=1)
    def solve(existing,targets):
        delta=(targets-projected(existing))*squared[:,None]
        rhs=np.zeros_like(existing)
        for j in range(3):
            np.add.at(rhs,nodes[:,j],coordinates[:,j,None]*delta)
        result=existing.copy()
        result[interior]+=np.linalg.solve(matrix,rhs[interior])
        return result
    desired_a,desired_b=solve(a,target_a),solve(b,target_b)
    p,q,relax=_relax_local(a,b,desired_a,desired_b,tri,base)
    def residual(left,right):
        return float(np.concatenate((np.linalg.norm(projected(left)-target_a,axis=1),
                                     np.linalg.norm(projected(right)-target_b,axis=1))).mean())
    evidence["mean_pair_fit_residual_before"]=residual(a,b)
    evidence["mean_pair_fit_residual_after"]=residual(p,q)
    evidence["mean_handle_relaxation"]=float(relax[interior].mean())
    # An unsuccessful global fit must not degrade a proven local mesh.
    if evidence["mean_pair_fit_residual_after"]>evidence["mean_pair_fit_residual_before"]:
        evidence["applied"]=False
        return a,b,evidence
    evidence["applied"]=True
    return p,q,evidence


class EdgeMeshMorph:
    """A fixed correspondence mesh reused across arbitrary progress/seeks."""

    def __init__(self,a,b,*,cells=None,landmarks=None,occlusion=False,source_mask=None,target_mask=None,match_mode=None):
        match_mode=match_mode if match_mode is not None else ("local" if occlusion else "network")
        cells,landmarks,occlusion,match_mode=validate_mesh_controls({"mesh_cells":cells if cells is not None else (16 if match_mode in ("network","strong") else GRID_CELLS),"mesh_landmarks":landmarks if landmarks is not None else [],"mesh_occlusion":occlusion,"mesh_match_mode":match_mode})
        self.match_mode=match_mode
        self.occlusion=occlusion
        if (source_mask is None)!=(target_mask is None) or (occlusion and source_mask is None):
            raise ValueError("Region-guided mesh occlusion requires both reviewed endpoint masks")
        if source_mask is not None and (source_mask.size!=a.size or target_mask.size!=b.size):
            raise ValueError("Region masks need the corresponding image dimensions")
        if (a.mode!="RGBA" or b.mode!="RGBA" or a.size!=b.size or min(a.size)<16
                or a.width*a.height>8_294_400 or type(cells) is not int or not 4<=cells<=24):
            raise ValueError("Edge mesh requires equal RGBA images (16px minimum, up to 4K) and 4..24 grid cells")
        import cv2
        self.size=a.size
        self.a,self.b=a,b
        self.alpha_a=np.asarray(a,dtype=np.uint8)
        self.alpha_b=np.asarray(b,dtype=np.uint8)
        w,h=a.size
        scale=min(1,ANALYSIS_MAX/max(w,h))
        sw,sh=max(16,round(w*scale)),max(16,round(h*scale))
        self.analysis_size=sw,sh
        nx,ny=max(4,round(cells*sw/max(sw,sh))),max(4,round(cells*sh/max(sw,sh)))
        self.grid=nx,ny
        gy,gx=np.meshgrid(np.linspace(0,sh-1,ny+1),np.linspace(0,sw-1,nx+1),indexing="ij")
        base=np.stack((gx,gy),axis=-1).reshape(-1,2)
        self.base=base
        self.triangles=_triangles(nx,ny)
        inner=np.ones((ny+1,nx+1),bool)
        inner[[0,-1],:]=False
        inner[:,[0,-1]]=False
        interior=np.flatnonzero(inner.ravel())
        av,bv=base.copy(),base.copy()
        # Checked local flow (or coarse saliency transport for unrelated images)
        # supplies a broad prior. The actual vertices snap to measured contours.
        prior=StructureMorph(a,b,align_coverage=False,coarse_handoff=False)
        try:
            self.prior_report=prior.report()
            first,second=_analysis(a,(sw,sh)),_analysis(b,(sw,sh))
            ea,eb=_edges(cv2,first),_edges(cv2,second)
            def resize_prior(field):
                if field is None:
                    return None
                oh,ow=field.shape[:2]
                if (ow,oh)==(sw,sh):
                    return field
                result=cv2.resize(field,(sw,sh),interpolation=cv2.INTER_LINEAR)
                if field.ndim==3:
                    result*=np.array([sw/ow,sh/oh],dtype=np.float32)
                return result
            prior_a,prior_b=resize_prior(prior.field_a),resize_prior(prior.field_b)
            mass_a,mass_b=_mass_grid(cv2,ea,nx,ny),_mass_grid(cv2,eb,nx,ny)
            paths=_matched_paths(cv2,ea,eb) if not landmarks else []
            pa=np.concatenate([r[0] for r in paths]) if paths else np.empty((0,2))
            pb=np.concatenate([r[1] for r in paths]) if paths else np.empty((0,2))
            pm=(pa+pb)*.5
            self.matched_contour_count=len(paths)
            self.curve_guided_handles=0
            radius=.58*min((sw-1)/nx,(sh-1)/ny)
            expanded=[0,0]
            labels=[cv2.connectedComponents(edge[0].astype(np.uint8))[1] for edge in (ea,eb)]
            component_counts=[{},{}]
            for i in interior:
                x,y=base[i]
                ix,iy=round(x),round(y)
                # Fit both endpoint handles jointly within the same topological cell.
                va=prior_a[iy,ix] if prior_a is not None else np.zeros(2)
                vb=prior_b[iy,ix] if prior_b is not None else np.zeros(2)
                ca=np.clip(mass_a[i]+.28*vb,(0,0),(sw-1,sh-1))
                cb=np.clip(mass_b[i]+.28*va,(0,0),(sw-1,sh-1))
                if len(pm):
                    delta=np.linalg.norm(pm-(ca+cb)*.5,axis=1)
                    match=int(np.argmin(delta))
                    if delta[match]<radius*.7:
                        # A full matching contour supplies consistent corresponding
                        # endpoints, not two individually selected unrelated edges.
                        ca=.40*pa[match]+.60*ca
                        cb=.40*pb[match]+.60*cb
                        self.curve_guided_handles+=1
                ap,ac,ao,ar,afound=_candidates(ea,ca,radius)
                bp,bc,bo,br,bfound=_candidates(eb,cb,radius)
                expanded[0]+=int(ar>radius)
                expanded[1]+=int(br>radius)
                orient=1-np.clip(ao@bo.T,-1,1)
                predicted=(cb-ca)
                pair_distance=np.sum((bp[None]-ap[:,None]-predicted)**2,axis=2)/max(ar,br)**2
                cost=ac[:,None]+bc[None,:]+.14*orient+.20*pair_distance
                ai,bi=np.unravel_index(np.argmin(cost),cost.shape)
                av[i],bv[i]=ap[ai],bp[bi]
                for side,(point,found) in enumerate(((av[i],afound),(bv[i],bfound))):
                    if found:
                        label=int(labels[side][round(point[1]),round(point[0])])
                        component_counts[side][label]=component_counts[side].get(label,0)+1
            self.expanded_search=expanded
            self.shared_contour_max=[max(c.values(),default=0) for c in component_counts]
            conf_a,conf_b=resize_prior(prior.conf_a),resize_prior(prior.conf_b)
        finally:
            prior.close()
        # Relax toward the regular grid only as much as required to keep every
        # triangle positively oriented over the *whole* continuous morph.
        global_factor=1.
        for _ in range(30):
            coarse_a=base+(mass_a-base)*global_factor
            coarse_b=base+(mass_b-base)*global_factor
            if _minimum_area_ratio(coarse_a,coarse_b,self.triangles,base)>=MIN_AREA_RATIO:
                break
            global_factor*=.9
        p,q,relax=_relax_local(coarse_a,coarse_b,av,bv,self.triangles,base)
        factor=float(relax[interior].mean())
        mask_landmarks=[]
        if source_mask is not None and self.occlusion:
            for row in _mask_boundary_landmarks(cv2,source_mask,target_mask,(sw,sh)):
                try:
                    for edge,point in ((ea,row["from"]),(eb,row["to"])):
                        _snap_near(edge,np.asarray(point)*[sw-1,sh-1],max(3.,min(sw,sh)*.045))
                except ValueError:
                    continue
                mask_landmarks.append(row)
        self.network_report=None
        if match_mode=="network":
            p,q,self.network_report=_fit_network(p,q,base,self.triangles,ea,eb,interior)
        elif match_mode=="strong":
            major_a=_coarse_structure_grid(cv2,first,ea,nx,ny)
            major_b=_coarse_structure_grid(cv2,second,eb,nx,ny)
            major_a,major_b,major_relax=_relax_local(base,base,major_a,major_b,self.triangles,base)
            p,q,self.network_report=_fit_network(major_a,major_b,base,self.triangles,ea,eb,interior,strong=True)
            self.network_report["coarse_structure_motion_px"]=float(np.linalg.norm(major_b-major_a,axis=1).mean())
            self.network_report["coarse_structure_relaxation"]=float(major_relax[interior].mean())
        self.mask_landmark_count=len(mask_landmarks)
        p,q,self.landmark_fit=_landmark_rows(p,q,base,self.triangles,ea,eb,(landmarks+mask_landmarks)[:48],sw,sh,interior)
        self.analysis_a,self.analysis_b=p,q
        self.minimum_area_ratio=_minimum_area_ratio(p,q,self.triangles,base)
        self.nonfolding=_nonfolding_with_endpoint_collapses(p,q,self.triangles,base)
        if not self.nonfolding or self.minimum_area_ratio<MIN_AREA_RATIO:
            raise ValueError("Mesh has a folded or interior-degenerate face")
        self.region_distances=None
        if source_mask is not None and self.occlusion:
            da,db=_signed_distance(cv2,source_mask,(sw,sh)),_signed_distance(cv2,target_mask,(sw,sh))
            if da is None or db is None:
                raise ValueError("Region occlusion needs nonempty masks with actual boundaries")
            self.region_distances=(da,db)
        self.cv2=cv2
        self.local_confidence=conf_a,conf_b
        self.last_blended_fraction=None
        factor_xy=np.array([(w-1)/(sw-1),(h-1)/(sh-1)])
        self.vertices_a,self.vertices_b=p*factor_xy,q*factor_xy
        self.fit={"regularization_scale":factor,"coarse_mass_scale":global_factor,
                  "source_edge_distance_before":_edge_distance(cv2,ea[3],base[interior]),
                  "source_edge_distance_after":_edge_distance(cv2,ea[3],p[interior]),
                  "target_edge_distance_before":_edge_distance(cv2,eb[3],base[interior]),
                  "target_edge_distance_after":_edge_distance(cv2,eb[3],q[interior])}

    def report(self):
        return {"method":"edge-fitted-shared-triangular-mesh","grid_cells":list(self.grid),
                "analysis_size":list(self.analysis_size),"handle_count":len(self.base),
                "triangle_count":len(self.triangles),"continuous_minimum_area_ratio":self.minimum_area_ratio,
                "max_handle_motion_analysis_px":float(np.linalg.norm(self.analysis_b-self.analysis_a,axis=1).max()),
                "fit":self.fit,"landmarks":self.landmark_fit,"prior":self.prior_report,"match_mode":self.match_mode,"edge_network":self.network_report,
                "intermediate_generation":False,"center_reveal":False,
                "expanded_search_handles":self.expanded_search,
                "matched_contours":self.matched_contour_count,"curve_guided_handles":self.curve_guided_handles,
                "max_handles_assigned_same_contour":self.shared_contour_max,
                "visibility":"signed-distance-region-occlusion" if self.region_distances is not None else "warped-material-blend",
                "positive_intermediate_topology":self.nonfolding,
                "region_masks_supplied":self.region_distances is not None,"mask_boundary_landmarks":self.mask_landmark_count,
                "last_blended_fraction":self.last_blended_fraction}

    def vertices(self,progress):
        if not 0<=progress<=1:
            raise ValueError("Mesh progress must be in [0,1]")
        return self.vertices_a*(1-progress)+self.vertices_b*progress

    def render(self,progress):
        if not 0<=progress<=1:
            raise ValueError("Mesh progress must be in [0,1]")
        if progress==0:
            return self.a.copy()
        if progress==1:
            return self.b.copy()
        p=float(progress)
        w,h=self.size
        intermediate=self.vertices(p)[self.triangles]
        first=self.vertices_a[self.triangles]
        last=self.vertices_b[self.triangles]
        xmin=np.maximum(0,np.floor(intermediate[:,:,0].min(axis=1)).astype(int))
        xmax=np.minimum(w-1,np.ceil(intermediate[:,:,0].max(axis=1)).astype(int))
        ymin=np.maximum(0,np.floor(intermediate[:,:,1].min(axis=1)).astype(int))
        ymax=np.minimum(h-1,np.ceil(intermediate[:,:,1].max(axis=1)).astype(int))
        out=Image.new("RGBA",self.size)
        blended_pixels=0
        for y in range(0,h,TILE_ROWS):
            end=min(h,y+TILE_ROWS)
            shape=(end-y,w)
            map_a=np.zeros((*shape,2),np.float32)
            map_b=np.zeros_like(map_a)
            assigned=np.zeros(shape,bool)
            weight=np.full(shape,p,dtype=np.float32)
            for k in np.flatnonzero((ymax>=y)&(ymin<end)):
                x0,x1=xmin[k],xmax[k]+1
                y0,y1=max(y,ymin[k]),min(end,ymax[k]+1)
                xx,yy=np.meshgrid(np.arange(x0,x1,dtype=np.float64),np.arange(y0,y1,dtype=np.float64))
                point=intermediate[k,0]
                e=intermediate[k,1]-point
                f=intermediate[k,2]-point
                dx,dy=xx-point[0],yy-point[1]
                det=_cross(e,f)
                if det<=1e-12:
                    continue
                u=(dx*f[1]-dy*f[0])/det
                v=(e[0]*dy-e[1]*dx)/det
                region=np.s_[y0-y:y1-y,x0:x1]
                mask=(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8)&(~assigned[region])
                if not mask.any():
                    continue
                for target,source in ((map_a,first),(map_b,last)):
                    vertices=source[k]
                    coords=vertices[0]+u[...,None]*(vertices[1]-vertices[0])+v[...,None]*(vertices[2]-vertices[0])
                    target[region][mask]=coords[mask]
                assigned[region][mask]=True
            if not assigned.all():
                out.close()
                raise ValueError("Edge mesh triangle coverage is incomplete")
            np.clip(map_a,(0,0),(w-1,h-1),out=map_a)
            np.clip(map_b,(0,0),(w-1,h-1),out=map_b)
            if self.region_distances is not None:
                weight=_region_visibility(self.cv2,*self.region_distances,map_a,map_b,p,self.size,self.analysis_size,*self.local_confidence)
            ca,aa=_sample(self.alpha_a,map_a[...,0],map_a[...,1])
            cb,ab=_sample(self.alpha_b,map_b[...,0],map_b[...,1])
            blended_pixels+=int(((weight>.05)&(weight<.95)).sum())
            alpha=(1-weight)*aa+weight*ab
            premult=(1-weight[...,None])*ca+weight[...,None]*cb
            rgb=np.divide(premult,alpha[...,None],out=np.zeros_like(premult),where=alpha[...,None]>1e-7)
            rgba=np.concatenate((rgb,alpha[...,None]),axis=2)
            with Image.fromarray(np.uint8(np.rint(np.clip(rgba,0,1)*255)),"RGBA") as tile:
                out.paste(tile,(0,y))
        self.last_blended_fraction=blended_pixels/(w*h)
        return out


def edge_mesh_morph(a,b,progress,*,cells=None,landmarks=None,occlusion=False,source_mask=None,target_mask=None,match_mode=None):
    if progress==0:
        return a.copy()
    if progress==1:
        return b.copy()
    return EdgeMeshMorph(a,b,cells=cells,landmarks=landmarks,occlusion=occlusion,source_mask=source_mask,target_mask=target_mask,match_mode=match_mode).render(progress)
