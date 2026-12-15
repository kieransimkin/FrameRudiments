"""Registered full-sweep generation bounds and memory-bounded 2x upscaling."""
from dataclasses import dataclass, replace
from math import ceil, floor, isfinite, isqrt

import numpy as np
from PIL import Image

from .raster_pan_atlas import Rect, viewport


@dataclass(frozen=True)
class SweptDepthPlan:
    bounds: Rect
    anchor_index: int
    anchor_zoom: int
    parent_box: tuple
    stages: tuple
    output_depths: tuple

    def report(self):
        return dict(
            source_xywh=self.bounds.xywh(), ancestor_zoom=self.anchor_zoom,
            ancestor_crop=self.parent_box, guide_depths=self.stages, output_depths=self.output_depths,
        )


def plan_swept_depths(poses, anchors, *, side=1536, padding=2):
    """Plan one continuous pan, including every camera and shutter pose.

    Choose the deepest ancestor that contains the entire padded sweep. The
    result uses one source-registered footprint across the 2x depth chain.
    """
    poses, anchors = tuple(poses), tuple(anchors)
    if not poses or not anchors or side < 1 or padding < 0:
        raise ValueError("Swept generation needs camera poses and source anchors")
    needed = None
    zooms = []
    source = Rect(0, 0, 1, 1)
    for center, z in poses:
        if not isfinite(z) or z < 1 or any(not isfinite(x) for x in center):
            raise ValueError("Invalid swept camera pose")
        q = viewport(center, z)
        if not source.contains(q):
            raise ValueError("Swept viewport extends outside the source cover")
        zooms.append(z)
        needed = q if needed is None else needed.union(q)
    levels = sorted(set(z for z, _ in anchors))
    if levels[0] != 1 or any(type(z) is not int or z < 1 or z & (z-1) for z in levels):
        raise ValueError("Swept generation needs dyadic anchors starting at 1x")
    if levels != [2**i for i in range(levels[-1].bit_length())]:
        raise ValueError("The anchor depth chain has gaps")
    if max(zooms) >= 2*levels[-1]:
        raise ValueError("The camera exceeds the supplied anchor depth chain")
    peak = max(z for z in levels if z <= max(zooms))
    floor_zoom = max(z for z in levels if z <= min(zooms))
    need = needed.expanded(padding / (side * peak))
    for i, (z, rect) in sorted(enumerate(anchors), key=lambda pair: -pair[1][0]):
        if z >= peak or z > floor_zoom or not rect.contains(need):
            continue
        den = side*z
        # Snap relative to this anchor rather than to a global pixel origin.
        left = max(0, floor((need.x0-rect.x0)*den + 1e-9))
        top = max(0, floor((need.y0-rect.y0)*den + 1e-9))
        right = min(side, ceil((need.x1-rect.x0)*den - 1e-9))
        bottom = min(side, ceil((need.y1-rect.y0)*den - 1e-9))
        if right <= left or bottom <= top:
            continue
        bounds = Rect(rect.x0+left/den, rect.y0+top/den, rect.x0+right/den, rect.y0+bottom/den)
        if not bounds.contains(need):
            continue
        stages = tuple(2**power for power in range(z.bit_length(), peak.bit_length()))
        return SweptDepthPlan(bounds,i,z,(left,top,right,bottom),stages,
                              tuple(x for x in stages if x>=floor_zoom))
    if peak == 1:
        return SweptDepthPlan(need, next(i for i,(z,_) in enumerate(anchors) if z==1),
                              1, (0,0,side,side), (), ())
    raise ValueError("No registered ancestor contains the full swept footprint")



def partition_swept_plan(plan, *, side=1536, atlas_pixels=64_000_000, overlap_pixels=256):
    """Split very large shared footprints into overlapping registered atlases.

    The budget is per atlas, not a cap on the total panorama or its depth.
    Partition in ancestor coordinates so every later stage stays on-grid.
    """
    if atlas_pixels < 1 or overlap_pixels < 1:
        raise ValueError("Invalid atlas partition settings")
    if not plan.stages:
        return (plan,)
    factor=plan.stages[-1]//plan.anchor_zoom
    overlap=ceil(overlap_pixels/factor)
    l0,t0,_,_=plan.parent_box
    den=side*plan.anchor_zoom
    pending=[plan.parent_box]
    result=[]
    while pending:
        left,top,right,bottom=pending.pop()
        w,h=right-left,bottom-top
        if w*h*factor*factor <= atlas_pixels:
            bounds=Rect(
                plan.bounds.x0+(left-l0)/den,plan.bounds.y0+(top-t0)/den,
                plan.bounds.x0+(right-l0)/den,plan.bounds.y0+(bottom-t0)/den,
            )
            result.append(replace(plan,bounds=bounds,parent_box=(left,top,right,bottom)))
            continue
        if w>=h and w>2*overlap+2:
            m=(left+right)//2
            pending.extend(((m-overlap,top,right,bottom),(left,top,m+overlap,bottom)))
        elif h>2*overlap+2:
            m=(top+bottom)//2
            pending.extend(((left,m-overlap,right,bottom),(left,top,right,m+overlap)))
        elif w>2*overlap+2:
            m=(left+right)//2
            pending.extend(((m-overlap,top,right,bottom),(left,top,m+overlap,bottom)))
        else:
            raise ValueError("Atlas partition budget cannot preserve the requested overlap")
    return tuple(result)

def _starts(size, length, overlap):
    if length >= size:
        return (0,)
    count = 1 + ceil((size-length)/(length-overlap))
    return tuple(round(i*(size-length)/(count-1)) for i in range(count))


def _seam(length, axis):
    t = (np.arange(length, dtype=np.float32)+.5)/length
    t = t*t*(3-2*t)
    return t[None,:,None] if axis == 1 else t[:,None,None]


def upscale_swept_2x(source, upscale, *, native_scale=4, chunk_native_pixels=48_000_000, overlap=128,
                       on_fragment=None):
    """Bound each inference allocation, not the size or resolution of the atlas."""
    w,h=source.size
    if native_scale < 2 or chunk_native_pixels < 1 or overlap < 0:
        raise ValueError("Invalid native scale or chunk settings")
    edge=isqrt(chunk_native_pixels)//native_scale
    limit=chunk_native_pixels//(native_scale*native_scale)

    def one(im):
        value=upscale(im).convert("RGB")
        if value.size != (2*im.width,2*im.height):
            raise ValueError("Wide upscaler must return an exact 2x tile")
        return value

    if w*h <= limit:
        image = one(source)
        if on_fragment is not None:
            on_fragment(image, (0,0,2*w,2*h), (2*w,2*h))
        return image
    if edge <= overlap:
        raise ValueError("The native chunk budget must fit the overlap")
    ch=min(h,edge)
    cw=min(w,limit//ch)
    xs,ys=_starts(w,cw,overlap),_starts(h,ch,overlap)
    output=np.empty((2*h,2*w,3),np.uint8)
    prev_bottom=0
    for y in ys:
        band=np.empty((2*ch,2*w,3),np.uint8)
        prev_right=0
        for x in xs:
            image=one(source.crop((x,y,x+cw,y+ch)))
            if on_fragment is not None:
                on_fragment(image, (2*x,2*y,2*cw,2*ch), (2*w,2*h))
            img=np.asarray(image)
            left,right=2*x,2*(x+cw)
            n=prev_right-left
            if n>0:
                prev=band[:,left:prev_right].astype(np.float32)
                band[:,left:prev_right]=np.uint8(np.rint(prev+(img[:,:n]-prev)*_seam(n,1)))
            band[:,max(left,prev_right):right]=img[:,max(0,n):]
            prev_right=right
        top,bottom=2*y,2*(y+ch)
        n=prev_bottom-top
        if n>0:
            prev=output[top:prev_bottom].astype(np.float32)
            output[top:prev_bottom]=np.uint8(np.rint(prev+(band[:n]-prev)*_seam(n,0)))
        output[max(top,prev_bottom):bottom]=band[max(0,n):]
        prev_bottom=bottom
    return Image.fromarray(output)
