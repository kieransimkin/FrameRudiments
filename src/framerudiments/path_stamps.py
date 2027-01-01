"""Deterministic arc-length texture stamps using the native fractional sampler."""
import math
from random import Random

from PIL import Image

from .path_mattes import trimmed_segments
from .transforms import sample_rgba_tile

MAX_STAMPS=4096
MAX_STAMP_PIXELS=256*1024*1024


def render_path_stamps(image,config,value):
    if image.mode!="RGBA":
        raise ValueError("Path stamps require an explicit RGBA texture plate")
    mix=value("mix")
    if not mix:
        return image.copy()
    spec=config["optic_path_spec"]
    segments=trimmed_segments(spec,image.size,0,1,reverse=value("path_reverse")>=.5)
    lengths=[math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in segments]
    total=sum(lengths)
    spacing=value("stamp_spacing_px")
    count=math.ceil(total/spacing) if spec["closed"] else math.floor(total/spacing)+1
    if count>MAX_STAMPS:
        raise ValueError("Path stamp count exceeds 4096; increase explicit spacing")
    max_size=value("stamp_size_px")*(1+value("stamp_size_jitter"))
    if count*math.ceil(max_size)**2>MAX_STAMP_PIXELS:
        raise ValueError("Path stamp raster work exceeds the bounded budget")
    result=Image.new("RGBA",image.size)
    bbox=image.getchannel("A").getbbox()
    if bbox and total>0 and value("path_progress")>0:
        # Crop existing visible artwork once, not per stamp. The fractional
        # sampler allocates only the transformed footprint on the canvas.
        with image.crop(bbox) as crop:
            # Large textures are reduced once to twice the maximum requested
            # stamp diameter, with premultiplied antialiasing. This bounds
            # source work even for 8K input; each stamp uses native sampling.
            limit=max(1,math.ceil(2*max_size))
            if max(crop.size)>limit:
                scale=limit/max(crop.size)
                dims=tuple(max(1,round(n*scale)) for n in crop.size)
                with crop.convert("RGBa") as premult:
                    texture=premult.resize(dims,Image.Resampling.LANCZOS).convert("RGBA")
            else:
                texture=crop.copy()
        with texture:
            rng=Random(config.get("optic_stamp_seed",0))
            seg,cursor=0,0.
            for i in range(count):
                distance=i*spacing
                if distance>total*value("path_progress"):
                    break
                while seg<len(segments)-1 and distance>=cursor+lengths[seg]:
                    cursor+=lengths[seg]
                    seg+=1
                (ax,ay),(bx,by)=segments[seg]
                arc=lengths[seg]
                f=(distance-cursor)/arc
                p=distance/total
                taper=(1-p)*value("path_taper_start")+p*value("path_taper_end")
                alpha=(1-p)*value("path_alpha_start")+p*value("path_alpha_end")
                size=value("stamp_size_px")*taper*(1+rng.uniform(-1,1)*value("stamp_size_jitter"))
                opacity=value("amount")*alpha*(1-rng.random()*value("stamp_opacity_jitter"))
                angle=value("angle")+rng.uniform(-1,1)*value("stamp_angle_jitter")
                spread=rng.uniform(-1,1)*value("stamp_diffusion_px")
                x=ax+(bx-ax)*f-(by-ay)/arc*spread
                y=ay+(by-ay)*f+(bx-ax)/arc*spread
                if size<=0 or opacity<=0:
                    continue
                sampled=sample_rgba_tile(texture,(x,y),scale=size/max(texture.size),
                    rotation=angle,anchor=(texture.width/2,texture.height/2),
                    clip=(0,0,image.width,image.height))
                if sampled is not None:
                    tile,origin=sampled
                    with tile:
                        if opacity!=1:
                            tile.putalpha(tile.getchannel("A").point(lambda a:round(a*opacity)))
                        result.alpha_composite(tile,origin)
    if mix==1:
        return result
    with image.convert("RGBa") as src,result.convert("RGBa") as out:
        blended=Image.blend(src,out,mix).convert("RGBA")
    result.close()
    return blended
