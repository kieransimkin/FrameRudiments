"""Whole-edge-network correspondence, bounded by representative coverage.

Every detected edge pixel belongs to a spatially sampled edge representative;
equal-size representative sets are globally matched using shape context,
orientation and spatial cost. The paired original edge coordinates constrain
one shared mesh. No image generation or per-region reveal is used.
"""
import numpy as np

MAX_REPRESENTATIVES=384


def _representatives(edge, count):
    mask,strength,orientation,_=edge
    y,x=np.where(mask)
    all_points=np.stack((x,y),axis=1).astype(np.float64)
    strength=strength[y,x]
    # Deterministic farthest-point sampling assures spatial coverage of small
    # isolated contours as well as long contours. No edge pixels are discarded:
    # every one is assigned to its nearest representative.
    chosen=[int(np.argmax(strength))]
    distance=np.sum((all_points-all_points[chosen[0]])**2,axis=1)
    nearest=np.zeros(len(all_points),np.int32)
    for i in range(1,count):
        j=int(np.argmax(distance*(.8+.2*strength)))
        chosen.append(j)
        d=np.sum((all_points-all_points[j])**2,axis=1)
        update=d<distance
        nearest[update]=i
        distance=np.minimum(distance,d)
    mass=np.bincount(nearest,minlength=count).astype(np.float64)
    points=all_points[chosen]
    return points,orientation[y[chosen],x[chosen]],mass,all_points,nearest,orientation[y,x],{
        "edge_pixels":len(all_points),"assigned_edge_pixels":int(mass.sum()),
        "mean_sampling_distance_px":float(np.sqrt(distance).mean()),
        "max_sampling_distance_px":float(np.sqrt(distance).max())}


def _shape_context(points,mass,scale):
    diff=points[None,:,:]-points[:,None,:]
    radius=np.linalg.norm(diff,axis=2)/max(scale,1e-6)
    angle=(np.arctan2(diff[...,1],diff[...,0])+2*np.pi)%(2*np.pi)
    radial=np.searchsorted([.08,.17,.34,.68],radius,side="right")
    angular=np.minimum(7,(angle*8/(2*np.pi)).astype(int))
    bins=radial*8+angular
    result=np.zeros((len(points),40),dtype=np.float64)
    # Shape context describes the entire edge network around each representative.
    # Occupancy mass connects sampled points to every original detected edge.
    for i in range(len(points)):
        weights=mass.copy()
        weights[i]=0
        hist=np.bincount(bins[i],weights=weights,minlength=40)
        result[i]=hist/max(hist.sum(),1e-9)
    return result


def _hungarian(cost):
    """Deterministic square minimum-cost assignment without optional SciPy."""
    n=len(cost)
    u=np.zeros(n+1)
    v=np.zeros(n+1)
    p=np.zeros(n+1,dtype=int)
    way=np.zeros(n+1,dtype=int)
    for i in range(1,n+1):
        p[0]=i
        j0=0
        minv=np.full(n+1,np.inf)
        used=np.zeros(n+1,dtype=bool)
        while True:
            used[j0]=True
            i0=p[j0]
            current=cost[i0-1]-u[i0]-v[1:]
            unused=~used[1:]
            better=unused&(current<minv[1:])
            minv[1:][better]=current[better]
            way[1:][better]=j0
            available=np.where(~used,minv,np.inf)
            j1=int(np.argmin(available))
            delta=available[j1]
            u[p[used]]+=delta
            v[used]-=delta
            minv[~used]-=delta
            j0=j1
            if p[j0]==0:
                break
        while True:
            j1=way[j0]
            p[j0]=p[j1]
            j0=j1
            if j0==0:
                break
    assignment=np.empty(n,dtype=int)
    assignment[p[1:]-1]=np.arange(n)
    return assignment


def match_edge_network(ea,eb,canonical_a=None,canonical_b=None):
    """Match an entire pair of detected edge networks with actual edge points."""
    count=min(MAX_REPRESENTATIVES,int(ea[0].sum()),int(eb[0].sum()))
    if count<8:
        return None
    a,oa,ma,all_a,owner_a,ori_a,report_a=_representatives(ea,count)
    b,ob,mb,all_b,owner_b,ori_b,report_b=_representatives(eb,count)
    h,w=ea[0].shape
    scale=max(w,h)
    sa=_shape_context(a,ma,scale)
    sb=_shape_context(b,mb,scale)
    # Chunk the descriptors: bounded N×N costs, not an unbounded edge-pixel
    # matrix. The entire pixel mass still takes part in shape descriptors.
    shape=np.empty((count,count))
    for start in range(0,count,32):
        x=sa[start:start+32,None,:]
        y=sb[None,:,:]
        shape[start:start+32]=.5*np.sum((x-y)**2/np.maximum(x+y,1e-8),axis=2)
    spatial=np.sum(((a[:,None]-b[None,:])/scale)**2,axis=2)
    orientation=1-np.clip(oa@ob.T,-1,1)
    if canonical_a is None:
        cost=1.8*shape+.20*orientation+.025*spatial
    else:
        ca=canonical_a[a[:,1].astype(int),a[:,0].astype(int)]
        cb=canonical_b[b[:,1].astype(int),b[:,0].astype(int)]
        common_space=np.sum(((ca[:,None]-cb[None,:])/scale)**2,axis=2)
        cost=.85*shape+.12*orientation+5.0*common_space
    assignment=_hungarian(cost)
    target=b[assignment]
    target_mass=mb[assignment]
    chosen_cost=cost[np.arange(count),assignment]
    # Every source and target representative participates, with structure and
    # covered edge mass affecting influence rather than dropping "bad" pairs.
    mass=np.sqrt(ma*target_mass)
    confidence=.30+.70*np.exp(-2.5*chosen_cost)
    weights=np.sqrt(mass/max(float(mass.mean()),1))*confidence
    distance=np.linalg.norm(target-a,axis=1)
    report={"method":"full-edge-bidirectional-pixel-assignment","representatives":count,
            "matched_pairs":len(assignment),"source":report_a,"target":report_b,
            "mean_pair_distance_analysis_px":float(distance.mean()),
            "max_pair_distance_analysis_px":float(distance.max()),
            "mean_match_cost":float(chosen_cost.mean()),
            "all_detected_edges_assigned":True}
    # Expand the representative pairs to actual bidirectional pixel-level
    # correspondences within the matched patches. Many-to-one is intentional:
    # sparse destination edges can acquire multiple source edge points. Both
    # directions ensure that no detected source or target edge is unrepresented.
    dense_a,dense_b,dense_weights=[],[],[]
    def directed(left,right,lo,ro,lc,rc):
        offsets_l=left-lc
        offsets_r=right-rc
        result=[]
        scale=max(1.,float(np.linalg.norm(offsets_l,axis=1).max()),
                  float(np.linalg.norm(offsets_r,axis=1).max()))
        for start in range(0,len(left),256):
            delta=offsets_l[start:start+256,None,:]-offsets_r[None,:,:]
            local=np.sum(delta*delta,axis=2)/(scale*scale)
            tangent=1-np.clip(lo[start:start+256]@ro.T,-1,1)
            result.extend(np.argmin(local+.16*tangent,axis=1))
        return np.asarray(result,dtype=int)
    for i,j in enumerate(assignment):
        ia=np.flatnonzero(owner_a==i)
        ib=np.flatnonzero(owner_b==j)
        la,lb=all_a[ia],all_b[ib]
        forward=directed(la,lb,ori_a[ia],ori_b[ib],a[i],b[j])
        backward=directed(lb,la,ori_b[ib],ori_a[ia],b[j],a[i])
        dense_a.extend((la,la[backward]))
        dense_b.extend((lb[forward],lb))
        dense_weights.extend((np.full(len(la),weights[i]/np.sqrt(2*len(la))),
                              np.full(len(lb),weights[i]/np.sqrt(2*len(lb)))))
    dense_a=np.concatenate(dense_a)
    dense_b=np.concatenate(dense_b)
    dense_weights=np.concatenate(dense_weights)
    report["pixel_pair_constraints"]=len(dense_a)
    report["source_points_matched"]=len(all_a)
    report["target_points_matched"]=len(all_b)
    return dense_a,dense_b,dense_weights,report
