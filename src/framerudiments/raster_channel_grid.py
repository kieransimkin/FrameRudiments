"""Native channel plates and fixed-canvas nearest sampling grid."""
from PIL import Image


def render_channel_or_grid(image,config,*,original_alpha,rows):
    import numpy as np
    from .effect_graph_raster import _premul,_encode
    source=np.asarray(image,dtype=np.uint8)
    lineage=np.asarray(original_alpha,dtype=np.uint8) if original_alpha is not None else None
    w,h=image.size
    kind=config["raster_type"]
    mix=config.get("raster_mix",1)
    out=Image.new("RGBA",image.size)
    out_alpha=Image.new("L",image.size) if lineage is not None else None
    if kind=="nearest_grid":
        sw,sh=config.get("nearest_grid_size",[8,8])
        # Equivalent to centre-sampled nearest downsample/upsample. No grid
        # intermediate allocation, including a supersized requested grid.
        xi=((2*np.arange(w,dtype=np.int64)+1)*sw)//(2*w)
        xs=((2*xi+1)*w)//(2*sw)
    for top in range(0,h,rows):
        stop=min(top+rows,h)
        bp,ba=_premul(source[top:stop])
        original=lineage[top:stop].astype(np.float64)/255 if lineage is not None else None
        if kind=="nearest_grid":
            yi=((2*np.arange(top,stop,dtype=np.int64)+1)*sh)//(2*h)
            ys=((2*yi+1)*h)//(2*sh)
            premul,alpha=_premul(source[ys[:,None],xs[None,:]])
            la=lineage[ys[:,None],xs[None,:]].astype(np.float64)/255 if lineage is not None else None
        else:
            channel=config.get("channel_select","alpha")
            if channel=="alpha":
                selected=ba
            elif channel=="luminance":
                selected=bp@np.array([.2126,.7152,.0722],dtype=np.float64)
            else:
                selected=bp[...,{"red":0,"green":1,"blue":2}[channel]]
            # RGB/luminance are premultiplied so hidden RGB never emerges.
            # A channel plate establishes its own silhouette for later styles.
            if config.get("channel_output","grayscale")=="matte":
                alpha=selected
                premul=np.repeat(selected[...,None],3,axis=-1)
            else:
                alpha=np.ones_like(selected)
                premul=np.repeat(selected[...,None],3,axis=-1)
            la=alpha
        encoded=_encode(mix*premul+(1-mix)*bp,mix*alpha+(1-mix)*ba)
        out.paste(Image.fromarray(encoded),(0,top))
        if out_alpha is not None:
            out_alpha.paste(Image.fromarray(np.uint8(np.rint(np.clip(mix*la+(1-mix)*original,0,1)*255))),(0,top))
    return out,out_alpha
