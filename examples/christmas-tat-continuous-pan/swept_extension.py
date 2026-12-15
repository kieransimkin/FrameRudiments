"""Generate a shared, native-resolution depth chain for a complete camera sweep."""

import json
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from PIL import Image

from framerudiments.raster_pan_atlas import Rect, viewport
from framerudiments.raster_swept_detail import partition_swept_plan, plan_swept_depths, upscale_swept_2x
from generate_depths import Depth, ModelRecipe, SIDE, atomic_write, digest, pixels, save_json, writable_probe
from framerudiments.raster_moves_monitor import (child_node, emit, emit_output, image_node, monitored_zoom,
                                                 region_id, registered_anchor_id)


ALGORITHM = "registered-whole-sweep-chain-v1"


def shutter_poses(project, flight):
    frames, fps = (project[k] for k in ("frame_count", "fps"))
    begin = round(flight.start*fps)
    end = min(frames-1, getattr(flight, "forward_last_frame", frames-1))
    return tuple(
        flight.at(max(flight.start, min((frames-1)/fps, (i+offset)/fps)))[:2]
        for i in range(begin,end+1) for offset in (-.3,0,.3)
    )


def planned_anchors(depths):
    return tuple((x.zoom, Rect(x.world_bounds()[0], x.world_bounds()[1],
                               x.world_bounds()[0]+1/x.zoom, x.world_bounds()[1]+1/x.zoom))
                 for x in depths)


def _keep_cores(guide, bounds, zoom, anchors):
    """Feather the same-depth anchor into the shared guide in world space."""
    density=SIDE*zoom
    w,h=guide.size
    data=np.asarray(guide,np.float32).copy()
    for anchor in anchors:
        if anchor.zoom!=zoom:
            continue
        x,y=(anchor.bounds.x0-bounds.x0)*density,(anchor.bounds.y0-bounds.y0)*density
        l,t,r,b=max(0,int(np.ceil(x))),max(0,int(np.ceil(y))),min(w,int(np.floor(x+SIDE))),min(h,int(np.floor(y+SIDE)))
        if l>=r or t>=b:
            continue
        small=anchor.image.resize((r-l,b-t),Image.Resampling.LANCZOS,box=(l-x,t-y,r-x,b-y))
        sx=np.arange(l,r)+.5-x
        sy=np.arange(t,b)+.5-y
        fx=np.clip(np.minimum(sx,SIDE-sx)/56,0,1)
        fy=np.clip(np.minimum(sy,SIDE-sy)/56,0,1)
        weight=(fy*fy*(3-2*fy))[:,None]*(fx*fx*(3-2*fx))[None,:]
        view=data[t:b,l:r]
        view+=weight[...,None]*(np.asarray(small,np.float32)-view)
    return Image.fromarray(np.uint8(np.clip(np.rint(data),0,255)))


def _wide_guide(model, up, prompt, seed):
    scale=min(768/up.width,384/up.height,1.)
    size=tuple(max(8,round(v*scale/8)*8) for v in up.size)
    ref=up.resize(size,Image.Resampling.LANCZOS)
    arr=np.asarray(ref, np.float32)
    dx,dy=max(0,64-size[0]),max(0,64-size[1])
    if dx or dy:
        padded=Image.fromarray(np.pad(np.asarray(ref),((0,dy),(0,dx),(0,0)),mode="edge"))
    else:
        padded=ref
    edit=model.edit(padded,seed,5,.55,prompt=prompt).crop((0,0,*size))
    shift=np.asarray(edit,np.float32)-arr
    dst=np.asarray(up,np.float32).copy()
    for c in range(3):
        dst[...,c]+=.79*np.asarray(Image.fromarray(shift[...,c]).resize(up.size,Image.Resampling.BICUBIC))
    return Image.fromarray(np.uint8(np.clip(np.rint(dst),0,255)))


def sweep_report(plan):
    return dict(plan.report(), regions=[p.bounds.xywh() for p in partition_swept_plan(plan)])


@monitored_zoom
def generate_swept(anchors, poses, out, span_file, sd_dir, prompt, *, recipe=None):
    """Generate the unblended guide chain before the separate crossing pass."""
    anchors=tuple(anchors)
    if any(tile.image.size!=(SIDE,SIDE) for tile in anchors):
        raise ValueError("Swept generation requires native normal-size anchors")
    plan=plan_swept_depths(poses, [(tile.zoom,tile.bounds) for tile in anchors], side=SIDE)
    writable_probe(out)
    parts=partition_swept_plan(plan)
    rows=[]
    with ExitStack() as stack:
        model=recipe if recipe is not None else ModelRecipe(stack,span_file,sd_dir,6)
        for index,part in enumerate(parts,1):
            guide=anchors[part.anchor_index].image.crop(part.parent_box)
            parent_id = registered_anchor_id(anchors[part.anchor_index], anchors)
            for zoom in part.stages:
                world = part.bounds.xywh()
                node = region_id("swept", zoom, world)
                cached = False
                name=f"{zoom}x-swept-guide" if len(parts)==1 else f"{zoom}x-swept-guide-{index:02d}"
                path=out/(name+".png")
                receipt=path.with_suffix(".json")
                seed=408781+67*(zoom.bit_length()-1)
                settings=dict(algorithm=ALGORITHM, depth=zoom, source_xywh=list(part.bounds.xywh()),
                              parent_sha256=pixels(guide), prompt=prompt, seed=seed, models=model.identity,
                              same_depth_core_sha256=[pixels(t.image) for t in anchors if t.zoom==zoom])
                settings=json.loads(json.dumps(settings))
                if receipt.is_file():
                    saved=json.loads(receipt.read_text(encoding="utf-8"))
                    if saved["settings"]!=settings or not path.is_file() or saved["sha256"]!=digest(path):
                        raise ValueError(f"Swept image checkpoint changed: {path}; start with --fresh-images")
                    with Image.open(path) as im:
                        guide=im.convert("RGB")
                    cached = True
                else:
                    print(f"Generating {zoom:,}x swept guide from {guide.size}",flush=True)
                    def run_chunk(im):
                        return model.up.upscale_image(
                            im,scale=2,tile=192,overlap=20,tile_pad=16,force_tiling=True,record_report=True,
                        )
                    with image_node(node, f"{zoom}× swept pan guide {index}", "pan", zoom, world, (parent_id,)):
                        with child_node("upscale", f"{zoom}× swept upscale chunks", "detail"):
                            up=upscale_swept_2x(guide,run_chunk,on_fragment=lambda im,rect,canvas:
                                emit(im,"tile",role="fragment",rect=list(rect),canvas=list(canvas)))
                            emit_output(up)
                        up=_keep_cores(up,part.bounds,zoom,anchors)
                        guide=_keep_cores(_wide_guide(model,up,prompt,seed),part.bounds,zoom,anchors)
                    atomic_write(path,lambda f:guide.save(f,format="PNG",compress_level=2))
                    saved=dict(settings=settings,sha256=digest(path))
                    save_json(receipt,saved)
                with image_node(node, f"{zoom}× swept pan guide {index}", "pan", zoom, world, (parent_id,)):
                    emit_output(guide, cached=cached)
                parent_id = node
                if zoom in part.output_depths:
                    rows.append(dict(zoom=zoom,file=path.name,world_xywh=list(part.bounds.xywh()),sha256=saved["sha256"]))
    save_json(out/"atlases.json",dict(prompt=prompt,pixels_per_normal_tile=SIDE,atlas_plan=sweep_report(plan),atlases=rows))


class ZoomOutFlight:
    """Deep zoom followed by a rightward pan with independently configurable zoom-out."""

    def __init__(self,config):
        self.anchor=np.array(config["anchor"],dtype=float)
        self.fps=config["fps"]
        self.peak=float(config["peak_zoom"])
        self.factor=float(config["zoom_out"])
        self.widths=float(config["pan_widths"])
        self.start=float(config["intro_seconds"])
        seconds=float(config["pan_seconds"])
        hold=float(config["hold_seconds"])
        if (self.anchor.shape!=(2,) or not np.isfinite(self.anchor).all()
                or np.any((self.anchor<0)|(self.anchor>1))
                or not all(np.isfinite([self.peak,self.factor,self.widths,self.start,seconds,hold]))
                or not 1<=self.factor<=self.peak or self.start<=0 or seconds<=0 or hold<0
                or type(self.fps) is not int or self.fps<1
                or type(config["width"]) is not int or config["width"]<2 or config["width"]%2):
            raise ValueError("Invalid zoom-out flight settings")
        if any(abs(v*self.fps-round(v*self.fps))>1e-7 for v in (self.start,seconds,hold)):
            raise ValueError("Zoom-out phase boundaries must land on output frames")
        self.first=self.anchor+(.5-self.anchor)/self.peak
        self.end=self.start+seconds
        self.forward_last_frame=round(self.end*self.fps)
        self.sharp_frames={0,round(self.start*self.fps),self.forward_last_frame}
        self.last_frame=round((self.end+hold)*self.fps)

    def at(self,t):
        if t<self.start:
            frame=min(752,max(0,t/self.start*795-18))
            if frame<16:
                u=frame/16
                level=16*(u**3-.5*u**4)/48
            elif frame<=728:
                level=(frame-8)/48
            else:
                u=(frame-728)/24
                level=15+24*(u-u**3+.5*u**4)/48
            z=self.peak**(level/15.25)
            return self.anchor+(.5-self.anchor)/z,z,t
        u=float(np.clip((t-self.start)/(self.end-self.start),0,1))
        a=u**3*(10+u*(-15+6*u))
        return self.first+np.array((self.widths*a/self.peak,0.0)),self.peak/self.factor**a,t

    def project(self,config):
        return dict(config,frame_count=self.last_frame+1,left_anchor=self.anchor.tolist(),
                    right_anchor=self.anchor.tolist())

    def depths(self):
        peak=int(self.peak).bit_length()
        ramp=(.05,.175,.30,.425,.55,.60)
        return [Depth("left",i,tuple(self.anchor),ramp[i-1] if i<=len(ramp) else .55,.5,2027+i)
                for i in range(1,peak+1)]
