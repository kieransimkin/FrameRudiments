"""Coarse saliency transport for explicit morphs without reliable local flow.

A bounded, deterministic correspondence between multi-scale image structures.
This is not semantic object recognition: unmatched colours and texture are still
blended. Video frame interpolation does not use this artistic fallback.
"""
import numpy as np

GRID = 12
MIN_LOCAL_FLOW_FRACTION = .20


def _signature(cv2, gray, size):
    """Contrast mass and unsigned contour orientations at two spatial scales."""
    img=gray.astype(np.float32)/255
    features=[]
    masses=[]
    for sigma in (2., 8.):
        blurred=cv2.GaussianBlur(img,(0,0),sigma)
        dx=cv2.Sobel(blurred,cv2.CV_32F,1,0,ksize=3)
        dy=cv2.Sobel(blurred,cv2.CV_32F,0,1,ksize=3)
        mag=np.hypot(dx,dy)
        def reduce(v):
            return cv2.resize(v,size,interpolation=cv2.INTER_AREA).ravel()
        energy=reduce(mag)
        scale=float(np.percentile(energy,90))
        masses.append(np.clip(energy/max(scale,1e-5),0,2))
        # Double-angle unsigned orientation, averaged with contour strength.
        norm=np.maximum(energy,1e-5)
        features.extend((reduce((dx*dx-dy*dy)/np.maximum(mag,1e-5))/norm,
                         reduce(2*dx*dy/np.maximum(mag,1e-5))/norm))
    if float(np.std(img))<.012 or float(np.max(masses[0]))<.05:
        return None
    mass=.12+np.mean(masses,axis=0)**1.5
    descriptor=np.stack([*features,np.mean(masses,axis=0)],axis=1)
    return mass/mass.sum(),descriptor


def _smooth_field(cv2, displacement, size, width, height):
    field=cv2.resize(displacement.reshape(size[1],size[0],2),(width,height),
                     interpolation=cv2.INTER_LINEAR).astype(np.float32)
    field=cv2.GaussianBlur(field,(0,0),max(1.,min(width,height)/GRID*.6))
    # Anchor the outside edge. Users should not see transparent strips in
    # otherwise opaque source images or abrupt changes in camera bounds.
    y,x=np.indices((height,width),dtype=np.float32)
    edge=np.minimum.reduce((x,width-1-x,y,height-1-y))
    taper=np.clip(edge/max(1.,min(width,height)*.13),0,1)
    field*= (taper*taper*(3-2*taper))[...,None]
    # Bound the map's local Lipschitz constant. All interpolated forward maps
    # then retain positive orientation and the inverse solver is stable.
    grad_y,grad_x=np.gradient(field,axis=(0,1))
    max_gradient=float(np.sqrt(np.sum(grad_x**2+grad_y**2,axis=2)).max())
    if max_gradient>.70:
        field*=.70/max_gradient
    return field


def structure_transport(cv2, first, second):
    """Return smooth reciprocal coarse fields or None for structureless images."""
    height,width=first.shape
    size=(max(4,round(GRID*width/max(width,height))),
          max(4,round(GRID*height/max(width,height))))
    a,b=_signature(cv2,first,size),_signature(cv2,second,size)
    if a is None or b is None:
        return None
    ma,da=a
    mb,db=b
    yy,xx=np.mgrid[:size[1],:size[0]]
    pos=np.stack(((xx.ravel()+.5)*width/size[0],
                  (yy.ravel()+.5)*height/size[1]),axis=1)
    spatial=np.sum((pos[:,None]-pos[None,:])**2,axis=2)/max(width,height)**2
    descriptor=np.mean((da[:,None]-db[None,:])**2,axis=2)
    # Spatial regularisation discourages arbitrary long-distance rearrangement
    # while descriptor matching and unequal saliency masses move visible shapes.
    cost=1.3*spatial+.10*descriptor
    kernel=np.exp(-cost/.065).astype(np.float64)
    ma,mb=ma.astype(np.float64),mb.astype(np.float64)
    u=np.ones_like(ma)
    v=np.ones_like(mb)
    for _ in range(120):
        u=ma/np.maximum(kernel@v,1e-30)
        v=mb/np.maximum(kernel.T@u,1e-30)
    transport=(u[:,None]*kernel)*v[None,:]
    error=max(float(np.max(np.abs(transport.sum(axis=1)-ma))),
              float(np.max(np.abs(transport.sum(axis=0)-mb))))
    if not np.isfinite(error) or error>1e-4:
        return None
    # Barycentres of one shared transport, rather than separately guessed flows.
    forward=(transport@pos)/ma[:,None]-pos
    reverse=(transport.T@pos)/mb[:,None]-pos
    fa=_smooth_field(cv2,forward,size,width,height)
    fb=_smooth_field(cv2,reverse,size,width,height)
    return fa,fb,{"grid":list(size),"marginal_error":error,
                  "mean_transport_distance_analysis_px":float(np.sum(transport*np.sqrt(spatial))*max(width,height))}


def structure_handoff(cv2, first, second, forward, reverse):
    """Build one fixed, coarse-registered content-driven transition clock.

    An unmatched contour should not be half-transparent for the entire morph.
    Transform both geometries as before, but time the replacement locally around
    their relative structural prominence in a shared midpoint coordinate system.
    Coarse smoothing and a continuous moving front avoid independent tile fades.
    """
    height,width=first.shape
    yy,xx=np.indices((height,width),dtype=np.float32)

    def prominence(gray,field):
        img=gray.astype(np.float32)/255
        # Register into the shared intermediate geometry; no per-frame noise.
        aligned=cv2.remap(img,xx-field[...,0]*.5,yy-field[...,1]*.5,
                          cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        radius=max(1.,min(width,height)/48)
        local=cv2.GaussianBlur(aligned,(0,0),radius)
        broad=cv2.GaussianBlur(aligned,(0,0),radius*6)
        contrast=np.abs(local-broad)
        gx=cv2.Sobel(local,cv2.CV_32F,1,0)
        gy=cv2.Sobel(local,cv2.CV_32F,0,1)
        salience=cv2.GaussianBlur(contrast+.25*np.hypot(gx,gy),(0,0),radius*3)
        return salience/max(float(np.percentile(salience,90)),1e-5)

    a,b=prominence(first,forward),prominence(second,reverse)
    # Advance the destination's distinctive structures first, delaying the loss
    # of prominent source-only regions. The broad distance component connects
    # the transition rather than revealing many independent small islands.
    total=float(b.sum())
    cx=float((b*xx).sum()/max(total,1e-6))
    cy=float((b*yy).sum()/max(total,1e-6))
    distance=np.hypot((xx-cx)/width,(yy-cy)/height)
    score=distance+.22*(a-b)/(a+b+.15)
    score=cv2.GaussianBlur(score,(0,0),max(1.,min(width,height)/18))
    # A continuous normalization, not a per-pixel ranking, so adjacent clock
    # samples remain smooth even in large near-uniform regions.
    low,high=np.percentile(score,[3,97])
    if high-low<1e-6:
        return np.full_like(score,.5)
    return (.16+.68*np.clip((score-low)/(high-low),0,1)).astype(np.float32)


def handoff_weight(clocks, progress):
    """Monotone C1 temporal weight, exact endpoints, narrow local blend band."""
    p=np.clip((progress-clocks+.115)/.23,0,1)
    return p*p*(3-2*p)
