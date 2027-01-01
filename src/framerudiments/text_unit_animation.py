"""Reusable timed title/subtitle unit motion on the existing native text layout."""
from fractions import Fraction
from hashlib import sha256
from math import isfinite,cos,sin,pi,tau
import re

from PIL import Image,ImageDraw,ImageFont,ImageFilter

from .keyframes import exact_rational
from .transforms import place_rgba,MAX_TRANSFORM_PIXELS
from .type_choreography import _unit_outlines

FIELDS={"clock","start","duration","scene","unit","order","stagger","easing",
        "opacity","scale_x","scale_y","offset_x_em","offset_y_em","rotation","blur_em","seed","pattern"}
BOUNDS={"opacity":(0,1,0),"scale_x":(.015625,4,1),"scale_y":(.015625,4,1),
        "offset_x_em":(-8,8,0),"offset_y_em":(-8,8,0),"rotation":(-360,360,0),"blur_em":(0,2,0)}


class TextUnitAnimation:
    """A deterministic, seekable animation of shaped text units.

    Hidden-state controls interpolate toward the unchanged native text. The
    programme beat is preferred; cue-relative clock time is a fallback.
    """
    def __init__(self,spec):
        if not isinstance(spec,dict) or set(spec)-FIELDS or not {"clock","duration","scene"}<=set(spec):
            raise ValueError("Invalid text unit animation fields")
        self.clock=spec["clock"]
        self.scene=spec["scene"]
        self.unit=spec.get("unit","glyph")
        self.order=spec.get("order","forward")
        self.easing=spec.get("easing","smoothstep")
        self.pattern=spec.get("pattern","uniform")
        if (self.clock not in ("beat","output_seconds","cue_seconds") or self.scene not in ("in","out")
                or self.unit not in ("glyph","word") or self.order not in ("forward","reverse","random","centre")
                or self.easing not in ("linear","smoothstep","step","flash","bounce") or self.pattern not in ("uniform","alternate","fan","wave")):
            raise ValueError("Invalid text-unit clock, scene, unit, order or easing")
        self.start=exact_rational(spec.get("start",0),"text animation start")
        self.duration=exact_rational(spec["duration"],"text animation duration")
        if not 0<=self.start<=86400 or not 0<self.duration<=3600:
            raise ValueError("Invalid text-unit animation time")
        self.stagger=self._bounded(spec.get("stagger",.7),0,.99,"stagger")
        self.seed=spec.get("seed",0)
        if type(self.seed) is not int or not 0<=self.seed<2**32:
            raise ValueError("Invalid deterministic text unit seed")
        self.hidden={k:self._bounded(spec.get(k,default),lo,hi,k) for k,(lo,hi,default) in BOUNDS.items()}

    @staticmethod
    def _bounded(value,low,high,label):
        if type(value) not in (int,float) or not isfinite(value) or not low<=value<=high:
            raise ValueError("Invalid text animation "+label)
        return float(value)

    def progress(self,context,*,cue_time=None,cue_duration=None):
        if self.clock=="beat":
            time=getattr(context,"beat",None)
        elif self.clock=="output_seconds":
            time=getattr(context,"timeline_time",None)
            if time is None:
                time=getattr(context,"output_seconds",None)
        else:
            time=cue_time
            # Out animations finish at the cue end, not at its entrance.
            if self.scene=="out" and cue_time is not None and cue_duration is not None:
                time=cue_time-cue_duration+self.duration
        if time is None:
            raise ValueError("Text animation needs its declared native clock")
        t=Fraction(str(time))
        return min(1.,max(0.,float((t-self.start)/self.duration)))

    def states(self,count,progress):
        if not 1<=count<=256:
            raise ValueError("Text animation permits at most 256 shaped units")
        order=list(range(count))
        if self.order=="reverse":
            order.reverse()
        elif self.order=="centre":
            order.sort(key=lambda i:(abs(2*i-count+1),i))
        elif self.order=="random":
            order.sort(key=lambda i:sha256(f"{self.seed}:{i}".encode()).digest())
        ranks={i:r for r,i in enumerate(order)}
        for i in range(count):
            delay=self.stagger*ranks[i]/max(1,count-1) if count>1 else 0
            span=1-self.stagger if count>1 else 1
            p=min(1.,max(0.,(progress-delay)/span))
            if self.easing=="smoothstep":
                p=p*p*(3-2*p)
            elif self.easing=="step":
                p=float(p>0)
            elif self.easing=="flash":
                p=p*(.4+.6*cos(4*pi*p)**2)
            elif self.easing=="bounce":
                p=min(1.,max(0.,p+.22*sin(3*pi*p)*(1-p)))
            visible=p if self.scene=="in" else 1-p
            state={k:hidden+(normal-hidden)*visible for k,hidden,normal in
                   ((k,self.hidden[k],0 if k in ("offset_x_em","offset_y_em","rotation","blur_em") else 1)
                    for k in self.hidden)}
            modulation=(-1 if i%2 else 1) if self.pattern=="alternate" else (2*i/max(1,count-1)-1) if self.pattern=="fan" else sin(tau*(2*progress+i/4)) if self.pattern=="wave" else 1
            for k in ("offset_x_em","offset_y_em","rotation"):
                state[k]*=modulation
            yield state

    def draw(self,block,image,text,progress):
        if not text:
            return [],"empty"
        if block.rich is not None or block.config.get("panel") or block.word_mode!="off":
            raise ValueError("Text unit animation requires a plain pinned-font text style")
        fully_visible=progress==1 if self.scene=="in" else progress==0
        fully_hidden=progress==0 if self.scene=="in" else progress==1
        if fully_visible:
            return block.draw(image,text),"native-static-endpoint"
        if fully_hidden and self.hidden["opacity"]==0:
            return [],"invisible-endpoint"
        base_font,rows,_,_=block.layout(text)
        factor=getattr(getattr(block.project,"output_quality",None),"vector_scale",1)
        font=ImageFont.truetype(block.font_ref["path"],base_font.size*factor)
        stroke=block.stroke*factor
        boxes=[font.getbbox(row,stroke_width=stroke) for row in rows]
        left,top,right,bottom=(v*factor for v in block.box)
        height=sum(b-t for _,t,_,b in boxes)+block.spacing*factor*(len(rows)-1)
        y=top+(bottom-top-height)/2
        units=[]
        shaping=[]
        for row,(row_l,t,r,b) in zip(rows,boxes):
            x=left+(right-left-(r-row_l))/2-row_l
            glyphs,mode=_unit_outlines(font,row)
            if self.unit=="word" and mode=="glyphs":
                glyphs=tuple((m.group(),font.getlength(row[:m.end()])-font.getlength(m.group()))
                             for m in re.finditer(r"\S+",row))
                mode="words"
            shaping.append(mode)
            for part,offset in glyphs:
                bb=font.getbbox(part,stroke_width=stroke)
                if bb[2]>bb[0] and bb[3]>bb[1]:
                    units.append((part,bb,(x+offset,y-t)))
            y+=b-t+block.spacing*factor
        if not units:
            return [],"empty"
        result=[]
        for (part,bb,origin),state in zip(units,self.states(len(units),progress)):
            if state["opacity"]<=0:
                continue
            # A real padded higher-resolution glyph raster, with the same
            # original layout, pinned font, fill and stroke; no full-frame copy.
            blur=state["blur_em"]*font.size
            pad=max(2,round(blur*3+2))
            size=(bb[2]-bb[0]+2*pad,bb[3]-bb[1]+2*pad)
            if size[0]*size[1]>MAX_TRANSFORM_PIXELS:
                raise ValueError("Text unit raster exceeds allocation bound")
            with Image.new("RGBA",size) as tile:
                ImageDraw.Draw(tile).text((pad-bb[0],pad-bb[1]),part,font=font,fill=block.colour,
                                          stroke_width=stroke,stroke_fill="#12111c")
                painted=tile.filter(ImageFilter.GaussianBlur(blur)) if blur else tile.copy()
                try:
                    painted.putalpha(painted.getchannel("A").point([round(v*state["opacity"]) for v in range(256)]))
                    target=(max(1,round(size[0]/factor)),max(1,round(size[1]/factor)))
                    native=painted.resize(target,Image.Resampling.LANCZOS) if factor>1 else painted
                    try:
                        centre=((origin[0]+bb[0]-pad+size[0]/2)/factor+state["offset_x_em"]*base_font.size,
                                (origin[1]+bb[1]-pad+size[1]/2)/factor+state["offset_y_em"]*base_font.size)
                        bounds=place_rgba(image,native,centre,scale=(state["scale_x"],state["scale_y"]),
                                          rotation=state["rotation"],anchor=(native.width/2,native.height/2))
                        if bounds:
                            result.append(list(bounds))
                    finally:
                        if native is not painted:
                            native.close()
                finally:
                    painted.close()
        return result,"+".join(sorted(set(shaping)))
