"""Bounded source-highlight directional starburst comparison kernel."""
import math

from PIL import Image, ImageChops


def highlight_rays(image, *, angle, stretch, rays):
    """Return a visible-source highlight mask, with continuous fractional ray counts.

    Each ray uses four outward taps. Fractional counts crossfade two adjacent
    ray patterns; angle and stretch remain continuous. No vendor shader is assumed.
    """
    w, h = image.size
    length = min(w,h)*.15*stretch
    with image.convert("L") as luma, image.getchannel("A") as alpha:
        with luma.point([min(255,max(0,(i-160)*2)) for i in range(256)]) as threshold:
            with ImageChops.multiply(threshold,alpha) as visible:
                def pattern(count):
                    result=Image.new("L",image.size)
                    for j in range(count):
                        theta=math.radians(angle)+math.tau*j/count
                        for i in range(1,5):
                            dx=length*i/4*math.cos(theta)
                            dy=length*i/4*math.sin(theta)
                            with visible.transform(image.size,Image.Transform.AFFINE,
                                                   (1,0,-dx,0,1,-dy),Image.Resampling.BILINEAR) as shifted:
                                with shifted.point([round(v*(5-i)/5) for v in range(256)]) as faded:
                                    merged=ImageChops.lighter(result,faded)
                                result.close()
                                result=merged
                    return result
                lo=math.floor(rays)
                with pattern(lo) as first:
                    if rays==lo:
                        return first.copy()
                    with pattern(lo+1) as second:
                        return Image.blend(first,second,rays-lo)
