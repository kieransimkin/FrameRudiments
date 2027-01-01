"""Reusable native six-channel cross-property HSL Bezier curves."""
from math import isfinite
from PIL import Image
from .tone_curves import ToneCurve, tone_fraction, LUT_STEPS, ROWS
from .transforms import MAX_TRANSFORM_PIXELS

CHANNELS = ("hue_hue","hue_sat","hue_lum","lum_sat","sat_sat","sat_lum")


def validate_hue_curves(config):
    if not isinstance(config,dict) or set(config)!={"channels"}:
        raise ValueError("Native hue curves need channels")
    channels=config["channels"]
    if not isinstance(channels,dict) or set(channels)-set(CHANNELS):
        raise ValueError("Unknown native hue curve channel")
    out={}
    for name,entry in channels.items():
        if not isinstance(entry,dict) or set(entry)!={"offset","curve"}:
            raise ValueError("Hue curve needs offset and curve")
        offset=tone_fraction(entry["offset"],"hue offset")
        if not name.startswith("hue_") and offset:
            raise ValueError("Only hue-input curves are periodic")
        curve=ToneCurve.from_spec(entry["curve"],allow_monotone_crossed_handles=True)
        if name.startswith("hue_") and (curve.knots[0][0]!=0 or curve.knots[-1][0]!=1
                                       or curve.knots[0][1]!=curve.knots[-1][1]):
            raise ValueError("Periodic hue curve must close exactly")
        out[name]={"offset":str(offset),"curve":curve.document()}
    return {"channels":out}


class HueCurves:
    """Sample all source properties simultaneously, preserve source alpha."""

    def __init__(self,config):
        import numpy as np

        self.config=validate_hue_curves(config)
        self.grid=np.linspace(0,1,LUT_STEPS+1)
        self.tables={}
        for name,entry in self.config["channels"].items():
            curve=ToneCurve.from_spec(entry["curve"],allow_monotone_crossed_handles=True)
            if not all(y==.5 for points in (curve.knots,curve.first,curve.second) for _,y in points):
                self.tables[name]=(float(tone_fraction(entry["offset"],"hue offset")),curve.sample(self.grid))

    def apply(self,image,*,mix=1):
        import numpy as np

        if image.mode!="RGBA" or image.width*image.height>MAX_TRANSFORM_PIXELS:
            raise ValueError("Native hue curves require a bounded RGBA raster")
        if type(mix) not in (int,float) or not isfinite(mix) or not 0<=mix<=1:
            raise ValueError("Invalid hue curve mix")
        if not mix or not self.tables:
            return image.copy()
        result=Image.new("RGBA",image.size)
        try:
            for y in range(0,image.height,ROWS):
                with image.crop((0,y,image.width,min(y+ROWS,image.height))) as block:
                    raw=np.array(block,dtype=np.uint8)
                original=raw[...,:3].astype(np.float32)/255
                high,low=np.max(original,axis=-1),np.min(original,axis=-1)
                delta=high-low
                light=(high+low)*.5
                denom=1-np.abs(2*light-1)
                sat=np.clip(np.divide(delta,denom,out=np.zeros_like(delta),where=denom>1e-7),0,1)
                r,g,b=np.moveaxis(original,-1,0)
                safe=np.where(delta>1e-7,delta,1)
                hue=np.mod(np.where(high==r,(g-b)/safe,np.where(high==g,(b-r)/safe+2,(r-g)/safe+4))/6,1)
                luma=original @ np.array([.2126,.7152,.0722],dtype=np.float32)
                gate=np.clip(sat/.05,0,1)

                def value(name):
                    if name not in self.tables:
                        return .5
                    offset,table=self.tables[name]
                    x=np.mod(hue-offset,1) if name.startswith("hue_") else luma if name.startswith("lum_") else sat
                    val=np.interp(x,self.grid,table)
                    return .5+(val-.5)*gate if name.startswith("hue_") else val

                hue_shift=value("hue_hue")-.5
                sat_gain=8*value("hue_sat")*value("lum_sat")*value("sat_sat")
                light_gain=4*value("hue_lum")*value("sat_lum")
                changed=(hue_shift!=0)|(sat_gain!=1)|(light_gain!=1)
                h=np.mod(hue+hue_shift,1)*6
                sat=np.clip(sat*sat_gain,0,1)
                light=np.clip(light*light_gain,0,1)
                c=(1-np.abs(2*light-1))*sat
                x=c*(1-np.abs(np.mod(h,2)-1))
                m=light-c*.5
                z=np.zeros_like(c)
                sector=np.floor(h).astype(np.int8)
                rgb=np.stack([np.select([sector==k for k in range(6)],choices,default=0)+m
                              for choices in ((c,x,z,z,x,c),(x,c,c,x,z,z),(z,z,x,c,c,x))],axis=-1)
                rgb=np.where(changed[...,None],np.clip(rgb,0,1),original)
                raw[...,:3]=np.rint((original*(1-mix)+rgb*mix)*255).astype(np.uint8)
                with Image.fromarray(raw) as corrected:
                    result.paste(corrected,(0,y))
            return result
        except BaseException:
            result.close()
            raise
