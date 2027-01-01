"""Bounded, deterministic alpha-weighted bilateral and orientation-aligned filter."""
import math
from PIL import Image


def render_bilateral(image, config):
    import numpy as np
    radius=float(config.get("filter_radius",1.5))
    mix=float(config.get("filter_mix",1))
    if radius==0 or mix==0:
        return image.copy()
    support=math.ceil(radius)
    sigma=max(.25,radius/2)
    range_sigma=config.get("filter_range_sigma",.12)
    orientation=config.get("filter_type")=="oriented_bilateral"
    anisotropy=config.get("filter_anisotropy",.35)
    raw=np.asarray(image,dtype=np.uint8)
    border=config.get("filter_border","clamp")
    padded=np.pad(raw,((support,support),(support,support),(0,0)),
                  mode="edge" if border=="clamp" else "constant")
    w,h=image.size
    result=Image.new("RGBA",image.size)
    rows=min(48,max(1,262144//w))
    for top in range(0,h,rows):
        stop=min(top+rows,h)
        def tile(dx,dy):
            return padded[top+support+dy:stop+support+dy,support+dx:support+dx+w].astype(np.float32)/255
        centre=tile(0,0)
        if orientation:
            def luminance(block):
                return (block[...,:3]@np.array([.2126,.7152,.0722],dtype=np.float32))*block[...,3]
            gx=luminance(tile(1,0))-luminance(tile(-1,0))
            gy=luminance(tile(0,1))-luminance(tile(0,-1))
            norm=np.hypot(gx,gy)
            nx=np.divide(gx,norm,out=np.zeros_like(gx),where=norm>1e-6)
            ny=np.divide(gy,norm,out=np.zeros_like(gy),where=norm>1e-6)
        acc=np.zeros_like(centre[...,:3])
        mass=np.zeros_like(centre[...,3])
        for dy in range(-support,support+1):
            for dx in range(-support,support+1):
                neighbor=tile(dx,dy)
                d2=np.sum((neighbor[...,:3]-centre[...,:3])**2,axis=-1)
                spatial=dx*dx+dy*dy
                if orientation:
                    spatial=spatial+(nx*dx+ny*dy)**2*(1/anisotropy**2-1)
                weights=(np.exp(-spatial/(2*sigma*sigma)-d2/(2*range_sigma*range_sigma))
                         *neighbor[...,3])
                mass+=weights
                acc+=neighbor[...,:3]*weights[...,None]
        rgb=np.divide(acc,mass[...,None],out=centre[...,:3].copy(),where=mass[...,None]>1e-10)
        out=np.empty_like(raw[top:stop])
        out[...,:3]=np.uint8(np.rint(np.clip(rgb*mix+centre[...,:3]*(1-mix),0,1)*255))
        out[...,3]=raw[top:stop,...,3]
        out[out[...,3]==0,:3]=0
        result.paste(Image.fromarray(out),(0,top))
    return result
