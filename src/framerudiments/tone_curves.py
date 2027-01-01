"""Bounded native SDR RGB/luminance cubic Bezier transfer curves."""
from dataclasses import dataclass
from fractions import Fraction
import re
from math import isfinite

from PIL import Image

from .transforms import MAX_TRANSFORM_PIXELS

CHANNELS = ("luma", "red", "green", "blue")
LUT_STEPS = 4096
ROWS = 128


def tone_fraction(raw, label):
    """Strict finite normalized rational, allowing observed 19-place decimals."""
    if type(raw) not in (int,float,str):
        raise ValueError(f"Invalid {label} tone coordinate")
    token=str(raw)
    if (len(token)>80 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,2})?|[+-]?[0-9]+/[0-9]+",token)):
        raise ValueError(f"Invalid {label} tone coordinate")
    if "e" in token.lower() and abs(int(token.lower().split("e")[1]))>24:
        raise ValueError(f"Tone curve {label} exponent exceeds budget")
    try:
        value=Fraction(token)
    except (ValueError,ZeroDivisionError) as exc:
        raise ValueError(f"Invalid {label} tone coordinate") from exc
    if value.denominator>10**24 or not 0<=value<=1:
        raise ValueError(f"Tone curve {label} coordinate outside normalized precision bounds")
    return value


def _points(raw, name):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 128:
        raise ValueError(f"Invalid {name} tone curve point count")
    result = []
    for point in raw:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError(f"Invalid {name} tone curve point")
        x,y = (tone_fraction(v, name) for v in point)
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError(f"Tone curve {name} point outside normalized bounds")
        result.append((x,y))
    return tuple(result)


@dataclass(frozen=True)
class ToneCurve:
    knots: tuple
    first: tuple
    second: tuple

    @classmethod
    def from_spec(cls, spec, *, allow_monotone_crossed_handles=False):
        if not isinstance(spec, dict) or set(spec) != {"knots","first_controls","second_controls"}:
            raise ValueError("Tone curve needs knots and paired Bezier controls")
        knots = _points(spec["knots"], "knot")
        first = _points(spec["first_controls"], "first control")
        second = _points(spec["second_controls"], "second control")
        if len(knots)<2 or len(first)!=len(knots)-1 or len(second)!=len(first):
            raise ValueError("Tone curve segment/control counts disagree")
        for a,b,c,d in zip(knots[:-1],first,second,knots[1:],strict=True):
            if a[0]>=d[0] or not (a[0]<=b[0]<=d[0] and a[0]<=c[0]<=d[0]):
                raise ValueError("Tone curve input coordinates must be monotone")
            if b[0]>c[0]:
                # Exact nonnegative derivative on [0,1] despite crossed handles.
                if (not allow_monotone_crossed_handles or
                        (b[0]-c[0])**2 > (b[0]-a[0])*(d[0]-c[0])):
                    raise ValueError("Tone curve input coordinates must be monotone")
        return cls(knots,first,second)

    @property
    def identity(self):
        return self.knots[0][0]==0 and self.knots[-1][0]==1 and all(
            x==y for points in (self.knots,self.first,self.second) for x,y in points)

    def document(self):
        return {"knots":[[str(x),str(y)] for x,y in self.knots],
                "first_controls":[[str(x),str(y)] for x,y in self.first],
                "second_controls":[[str(x),str(y)] for x,y in self.second]}

    def sample(self, values):
        """Invert monotone cubic x by deterministic bounded bisection."""
        import numpy as np

        values = np.asarray(values,dtype=np.float64)
        if self.identity:
            return np.clip(values,0,1)
        xs = np.array([float(p[0]) for p in self.knots])
        ys = np.array([float(p[1]) for p in self.knots])
        result = np.asarray(np.interp(values,xs,ys)).copy()
        for i,(a,b,c,d) in enumerate(zip(self.knots[:-1],self.first,self.second,self.knots[1:],strict=True)):
            mask = (values>xs[i]) & (values<xs[i+1])
            if not mask.any():
                continue
            target = values[mask]
            lo,hi = np.zeros_like(target),np.ones_like(target)
            ax,ay,bx,by,cx,cy,dx,dy = (float(v) for pt in (a,b,c,d) for v in pt)
            for _ in range(48):
                t = (lo+hi)*.5
                u = 1-t
                x = u**3*ax+3*u*u*t*bx+3*u*t*t*cx+t**3*dx
                lo,hi = np.where(x<target,t,lo),np.where(x<target,hi,t)
            t = (lo+hi)*.5
            u = 1-t
            result[mask] = u**3*ay+3*u*u*t*by+3*u*t*t*cy+t**3*dy
        return np.clip(result,0,1)


def validate_tone_curves(config):
    if not isinstance(config,dict) or set(config)!={"channels"}:
        raise ValueError("Native tone curves need a channels object")
    channels = config["channels"]
    if not isinstance(channels,dict) or not channels or set(channels)-set(CHANNELS):
        raise ValueError("Unknown native tone curve channel")
    return {"channels":{name:ToneCurve.from_spec(spec).document() for name,spec in channels.items()}}


class ToneCurves:
    """Compile once, apply a bounded LUT in straight SDR RGB, alpha unchanged."""

    def __init__(self, config):
        import numpy as np

        self.config = validate_tone_curves(config)
        grid = np.linspace(0,1,LUT_STEPS+1)
        self.grid = grid
        self.tables = {}
        for name,spec in self.config["channels"].items():
            curve = ToneCurve.from_spec(spec)
            if not curve.identity:
                self.tables[name] = curve.sample(grid)

    def apply(self, image, *, mix=1):
        import numpy as np

        if image.mode!="RGBA" or image.width*image.height>MAX_TRANSFORM_PIXELS:
            raise ValueError("Native tone curves require a bounded RGBA raster")
        if type(mix) not in (int,float) or not isfinite(mix) or not 0<=mix<=1:
            raise ValueError("Invalid tone curve mix")
        if not mix or not self.tables:
            return image.copy()
        result = Image.new("RGBA",image.size)
        try:
            for y in range(0,image.height,ROWS):
                with image.crop((0,y,image.width,min(y+ROWS,image.height))) as block:
                    raw=np.array(block,dtype=np.uint8)
                original=raw[...,:3].astype(np.float32)/255
                rgb=original.copy()
                if "luma" in self.tables:
                    luma=rgb @ np.array([.2126,.7152,.0722],dtype=np.float32)
                    target=np.interp(luma,self.grid,self.tables["luma"])
                    rgb=np.clip(rgb+(target-luma)[...,None],0,1)
                for i,name in enumerate(CHANNELS[1:]):
                    if name in self.tables:
                        rgb[...,i]=np.interp(rgb[...,i],self.grid,self.tables[name])
                raw[...,:3]=np.rint((original*(1-mix)+rgb*mix)*255).astype(np.uint8)
                with Image.fromarray(raw) as corrected:
                    result.paste(corrected,(0,y))
            return result
        except BaseException:
            result.close()
            raise
