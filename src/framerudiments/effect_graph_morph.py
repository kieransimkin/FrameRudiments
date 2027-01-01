"""Deterministic coverage morph: align silhouettes before premultiplied blending."""
from PIL import Image


def coverage_morph(a,b,progress):
    """Interpolate coverage boxes, including explicit transparent edge counterparts.

    This native affine silhouette morph is not dense optical flow or a vendor's
    proprietary morph. When both sources cover the entire frame it also aligns
    reliably identifiable foreground contrast against the border colour.
    """
    import numpy as np
    if a.mode!="RGBA" or b.mode!="RGBA" or a.size!=b.size:
        raise ValueError("Coverage morph requires equal-sized RGBA inputs")
    if progress<=0:
        return a.copy()
    if progress>=1:
        return b.copy()
    w,h=a.size
    if w*h>8_294_400:
        raise ValueError("Coverage morph exceeds bounded 4K canvas")
    def box(image):
        alpha=image.getchannel("A")
        bounds=alpha.getbbox()
        if bounds!=(0,0,w,h) or alpha.getextrema()!=(255,255):
            return bounds
        # For opaque sources, find a bounded contrast silhouette only when
        # the background is approximately uniform at the image borders.
        with image.convert("RGB") as rgb,rgb.resize((min(w,128),min(h,128))) as small:
            arr=np.asarray(small,dtype=np.int16)
            border=np.concatenate((arr[0],arr[-1],arr[:,0],arr[:,-1]),axis=0)
            background=np.median(border,axis=0)
            if np.median(np.max(np.abs(border-background),axis=1))>12:
                return bounds
            fg=np.max(np.abs(arr-background),axis=2)>24
            yy,xx=np.where(fg)
            if not len(xx) or len(xx)>fg.size*.8:
                return bounds
            sh,sw=fg.shape
            return (xx.min()*w/sw,yy.min()*h/sh,(xx.max()+1)*w/sw,(yy.max()+1)*h/sh)
    ba,bb=box(a),box(b)
    if ba is None and bb is None:
        return Image.new("RGBA",a.size)
    def collapse(bounds):
        x0,y0,x1,y1=bounds
        x,y=(x0+x1)/2,(y0+y1)/2
        return (x-.5,y-.5,x+.5,y+.5)
    target_a=ba if ba is not None else collapse(bb)
    target_b=bb if bb is not None else collapse(ba)
    p=progress*progress*(3-2*progress)
    common=tuple(x+(y-x)*p for x,y in zip(target_a,target_b))
    def warp(image,bounds):
        if bounds is None:
            return Image.new("RGBa",image.size)
        x0,y0,x1,y1=bounds
        u0,v0,u1,v1=common
        sx=(x1-x0)/max(1e-6,u1-u0)
        sy=(y1-y0)/max(1e-6,v1-v0)
        with image.convert("RGBa") as premul:
            return premul.transform(image.size,Image.Transform.AFFINE,(sx,0,x0-sx*u0,0,sy,y0-sy*v0),
                                    Image.Resampling.BILINEAR)
    with warp(a,ba) as aa,warp(b,bb) as bb_warp:
        with Image.blend(aa,bb_warp,p) as blended:
            return blended.convert("RGBA")
