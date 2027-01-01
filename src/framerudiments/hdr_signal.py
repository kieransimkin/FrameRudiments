"""Explicit HDR signal reference transforms (not an HDR master/export).

Float computations use calibrated ST 2084 PQ and HLG transfer curves; the
ordinary effect graph remains an 8-bit code-value preview surface.
"""
import numpy as np
from PIL import Image
from .colour_aov import srgb8_to_scene_linear,scene_linear_to_srgb8

M1=2610/16384
M2=2523/32
C1=3424/4096
C2=2413/128
C3=2392/128
HLG_A=.17883277
HLG_B=1-4*HLG_A
HLG_C=.5-HLG_A*np.log(4*HLG_A)
PRIMARIES={"rec709":((.64,.33),(.30,.60),(.15,.06)),
           "rec2020":((.708,.292),(.170,.797),(.131,.046))}
D65=(.3127,.3290)


def _rgb_xyz(primaries):
    xy=np.asarray(PRIMARIES[primaries],dtype=np.float64)
    x,y=xy.T
    basis=np.stack((x/y,np.ones(3),(1-x-y)/y))
    wx,wy=D65
    white=np.array([wx/wy,1,(1-wx-wy)/wy])
    return basis*np.linalg.solve(basis,white)[None,:]


def _convert(rgb,src,dst):
    if src==dst:
        return rgb
    matrix=np.linalg.solve(_rgb_xyz(dst),_rgb_xyz(src))
    return rgb@matrix.T


def pq_decode(code):
    p=np.power(np.clip(code,0,1),1/M2)
    return 10000*np.power(np.maximum(p-C1,0)/(C2-C3*p),1/M1)


def pq_encode(nits):
    p=np.power(np.clip(nits/10000,0,1),M1)
    return np.power((C1+C2*p)/(1+C3*p),M2)


def hlg_decode(code,peak,gamma,primaries):
    code=np.clip(code,0,1)
    scene=np.where(code<=.5,(code*code)/3,(np.exp((code-HLG_C)/HLG_A)+HLG_B)/12)
    lum=scene@_rgb_xyz(primaries)[1]
    return peak*scene*np.power(np.maximum(lum,0),gamma-1)[...,None]


def hlg_encode(nits,peak,gamma,primaries):
    display=np.maximum(nits/peak,0)
    lum=display@_rgb_xyz(primaries)[1]
    scale=np.power(np.maximum(lum,1e-15),1-1/gamma)
    scene=np.clip(display/scale[...,None],0,1)
    return np.where(scene<=1/12,np.sqrt(3*scene),HLG_A*np.log(np.maximum(12*scene-HLG_B,1e-15))+HLG_C)


def render_hdr_signal(image,config):
    transfer=config.get("hdr_transfer","pq")
    primaries=config.get("hdr_primaries","rec2020")
    white=config.get("hdr_white_nits",100)
    peak=config.get("hdr_peak_nits",1000)
    gamma=config.get("hdr_hlg_gamma",1.2)
    tone=config.get("hdr_tone_map","reinhard")
    to_sdr=config["raster_type"]=="hdr_to_sdr_preview"
    out=Image.new("RGBA",image.size)
    for top in range(0,image.height,32):
        stop=min(top+32,image.height)
        with image.crop((0,top,image.width,stop)) as tile:
            raw=np.array(tile,dtype=np.uint8)
        if to_sdr:
            code=raw[...,:3].astype(np.float64)/255
            nits=pq_decode(code) if transfer=="pq" else hlg_decode(code,peak,gamma,primaries)
            display=np.asarray(_convert(nits/white,primaries,"rec709"),dtype=np.float32)
            raw[...,:3]=scene_linear_to_srgb8(display,tone_map=tone)
        else:
            linear=srgb8_to_scene_linear(raw[...,:3])
            nits=np.maximum(_convert(linear,"rec709",primaries)*white,0)
            code=pq_encode(nits) if transfer=="pq" else hlg_encode(nits,peak,gamma,primaries)
            raw[...,:3]=np.uint8(np.rint(np.clip(code,0,1)*255))
        raw[raw[...,3]==0,:3]=0
        out.paste(Image.fromarray(raw),(0,top))
    return out
