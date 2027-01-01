"""Native two-eye presentation using existing alpha-correct transforms."""
from PIL import Image,ImageChops
from .transforms import place_rgba,transform_rgba

STEREO_MODES={"stereo_anaglyph","stereo_side_by_side"}


def stereo_render(left,right,mode,*,shift=0,swap=False,fit=False,mix=1):
    if left.mode!="RGBA" or right.mode!="RGBA" or left.size!=right.size:
        raise ValueError("Stereo needs two equal RGBA eye plates")
    if mode not in STEREO_MODES:
        raise ValueError("Unknown stereo presentation")
    original=left
    if not mix:
        return original.copy()
    if swap:
        left,right=right,left
    w,h=left.size
    if shift:
        # A same-sized cover transform may compensate the separation for
        # anaglyph. Preserve alpha, including transparency at uncovered edges.
        scale=1+abs(shift)/w if fit and mode=="stereo_anaglyph" else 1
        left=transform_rgba(left,offset=(-shift/2,0),scale=scale)
        right=transform_rgba(right,offset=(shift/2,0),scale=scale)
    if mode=="stereo_anaglyph":
        a,b=left.convert("RGBa"),right.convert("RGBa")
        alpha=ImageChops.lighter(a.getchannel(3),b.getchannel(3))
        result=Image.merge("RGBa",(a.getchannel("R"),b.getchannel("G"),b.getchannel("B"),alpha)).convert("RGBA")
    else:
        if w<2:
            raise ValueError("Side-by-side stereo needs canvas width of at least two")
        result=Image.new("RGBA",left.size)
        split=w//2
        for eye,x,end in ((left,0,split),(right,split,w)):
            factor=(end-x)/w
            scale=(factor,factor if fit else 1)
            # Same alpha-safe placement and clipping as authored transforms.
            place_rgba(result,eye,((x+end)/2,h/2),scale=scale,anchor=(w/2,h/2),
                       clip=(x,0,end,h))
    return result if mix==1 else Image.blend(original.convert("RGBa"),result.convert("RGBa"),mix).convert("RGBA")
