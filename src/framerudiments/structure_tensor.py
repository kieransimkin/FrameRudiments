"""Native axial orientation/coherence map from visible luminance."""
import math
import numpy as np
from PIL import Image
from .effect_graph_filter import _gaussian


def tensor_map(image,sigma,mix=1):
    """Encode doubled normal angle in RG and coherence in B; not optical flow."""
    h,w=image.height,image.width
    halo=math.ceil(3*sigma)+1
    rows=max(1,min(32,131072//w))
    raw=np.asarray(image,dtype=np.uint8)
    output=Image.new("RGBA",image.size)
    for top in range(0,h,rows):
        stop=min(h,top+rows)
        lo,hi=max(0,top-halo),min(h,stop+halo)
        block=raw[lo:hi].astype(np.float32)/255
        luma=(block[...,:3]@np.array([.2126,.7152,.0722],np.float32))*block[...,3]
        p=np.pad(luma,1,mode="edge")
        gx=(p[1:-1,2:]-p[1:-1,:-2])*.5
        gy=(p[2:,1:-1]-p[:-2,1:-1])*.5
        tensor=np.stack((gx*gx,gx*gy,gy*gy),axis=-1)
        smoothed=_gaussian(_gaussian(tensor,sigma,1,"clamp",quantize=False),
                           sigma,0,"clamp",quantize=False)[top-lo:stop-lo]
        xx,xy,yy=np.moveaxis(smoothed,-1,0)
        a,b=xx-yy,2*xy
        magnitude=np.hypot(a,b)
        coherence=np.divide(magnitude,xx+yy,out=np.zeros_like(magnitude),where=(xx+yy)>1e-10)
        # Axial vector includes coherence gain and is invariant to edge polarity.
        u=np.divide(a,magnitude,out=np.zeros_like(a),where=magnitude>1e-10)*coherence
        v=np.divide(b,magnitude,out=np.zeros_like(b),where=magnitude>1e-10)*coherence
        rgb=np.stack((128+u*np.where(u>=0,127,128),128+v*np.where(v>=0,127,128),
                      np.clip(coherence,0,1)*255),axis=-1)
        result=raw[top:stop].copy()
        result[...,:3]=np.uint8(np.rint(np.clip(rgb*mix+result[...,:3]*(1-mix),0,255)))
        result[result[...,3]==0,:3]=0
        output.paste(Image.fromarray(result),(0,top))
    return output
