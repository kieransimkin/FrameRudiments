"""Reusable bidirectional, consistency-checked local structure interpolation.

Motion is estimated on a bounded analysis raster; full-resolution premultiplied
pixels are inverse-warped in strips. No generated pixels or external models.
"""
from threading import RLock
from PIL import Image
import numpy as np

from .effect_graph_transition_geometry import _sample
from .effect_graph_morph import coverage_morph

ANALYSIS_MAX=512
TILE_ROWS=48
_CV_LOCK=RLock()


def _warp_box(image,source,target):
    a,b,c,d=source
    x,y,u,v=target
    sx=(c-a)/max(1e-6,u-x)
    sy=(d-b)/max(1e-6,v-y)
    with image.convert("RGBa") as premul:
        with premul.transform(image.size,Image.Transform.AFFINE,(sx,0,a-sx*x,0,sy,b-sy*y),
                              Image.Resampling.BILINEAR) as result:
            return result.convert("RGBA")


def _lerp_box(a,b,p):
    return tuple(x+(y-x)*p for x,y in zip(a,b))


def _regularize(cv2,field,valid):
    # Hard-zeroing rejected vectors produces discontinuous maps and detached
    # slivers along moving silhouettes. Propagate only neighbouring *valid*
    # vectors with normalized convolution, then taper to stillness when
    # there is insufficient local support. Keep a separate confidence map
    # for occlusion weights rather than multiplying every displacement by it.
    magnitude=np.linalg.norm(field[valid],axis=1)
    # Grow support in proportion to real displacement. Adjacent frames with
    # subpixel motion keep a narrow kernel; larger registered movements need
    # enough surrounding support to avoid detached contour fragments.
    radius=float(np.clip((np.percentile(magnitude,95)*.22 if magnitude.size else 0),1.5,12))
    confidence=cv2.GaussianBlur(valid.astype(np.float32),(0,0),radius)
    weighted=cv2.GaussianBlur(np.where(valid[...,None],field,0).astype(np.float32),(0,0),radius)
    regular=np.divide(weighted,np.maximum(confidence[...,None],1e-5))
    taper=np.clip((confidence-.001)/.04,0,1)
    taper=taper*taper*(3-2*taper)
    return regular*taper[...,None],confidence


def _analysis(image,size):
    with image.resize(size,Image.Resampling.LANCZOS) as small:
        rgba=np.asarray(small,dtype=np.float32)
        alpha=rgba[...,3]/255
        luminance=.299*rgba[...,0]+.587*rgba[...,1]+.114*rgba[...,2]
        return np.uint8(np.rint((.86*luminance+35.7)*alpha))


class StructureMorph:
    """Prepared two-source interpolation with reusable, bounded flow fields."""

    def __init__(self,a,b,*,align_coverage=True,scene_cut_guard=False,coarse_handoff=True,force_coarse=False):
        if a.mode!="RGBA" or b.mode!="RGBA" or a.size!=b.size or min(a.size)<1:
            raise ValueError("Structure morph needs equal-sized RGBA images")
        if a.width*a.height>8_294_400:
            raise ValueError("Structure morph exceeds bounded 4K working canvas")
        self.a,self.b=a,b
        self.size=a.size
        self.ba,self.bb=a.getchannel("A").getbbox(),b.getchannel("A").getbbox()
        self.aligned_a=self.aligned_b=None
        self.field_a=self.field_b=self.conf_a=self.conf_b=None
        self.anchor=None
        self.scene_cut=False
        self.insufficient_grid=False
        self.structure_match=None
        self.handoff_clock=None
        self.local_flow_fraction=None
        if self.ba is None or self.bb is None:
            # A transparent counterpart has no legitimate visual correspondence.
            # This explicit shape-morph case avoids fabricating motion vectors.
            return
        try:
            import cv2
        except ImportError as exc:
            raise ValueError("Structure morph requires the OpenCV motion_flow runtime") from exc
        self.cv2=cv2
        if align_coverage and self.ba!=self.bb:
            self.anchor=_lerp_box(self.ba,self.bb,.5)
            self.aligned_a=_warp_box(a,self.ba,self.anchor)
            self.aligned_b=_warp_box(b,self.bb,self.anchor)
        aa=self.aligned_a if self.aligned_a is not None else a
        bb=self.aligned_b if self.aligned_b is not None else b
        w,h=self.size
        scale=min(1,ANALYSIS_MAX/max(w,h))
        self.analysis_size=(max(1,round(w*scale)),max(1,round(h*scale)))
        first,second=_analysis(aa,self.analysis_size),_analysis(bb,self.analysis_size)
        if min(self.analysis_size)<16:
            # Insufficient spatial samples for valid dense flow.
            self.insufficient_grid=True
            self.field_a=self.field_b=np.zeros((*first.shape,2),dtype=np.float32)
            self.conf_a=self.conf_b=np.zeros(first.shape,dtype=np.float32)
            return
        from .sonic_motion_flow import flow_consistency
        with _CV_LOCK:
            old=cv2.getNumThreads()
            try:
                cv2.setNumThreads(1)
                # Existing consistency convention, with coarse-to-fine DIS
                # patch matching to handle larger local structure movement.
                solver=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
                solver.setFinestScale(0)
                fa=solver.calc(first,second,None)
                fb=solver.calc(second,first,None)
                va=flow_consistency(cv2,fa,fb)
                vb=flow_consistency(cv2,fb,fa)
                self.field_a,self.conf_a=_regularize(cv2,fa,va)
                self.field_b,self.conf_b=_regularize(cv2,fb,vb)
                self.local_flow_fraction=float(min(va.mean(),vb.mean()))
                # Explicit morphs can use artistic coarse structure correspondence
                # when dense same-surface matching fails. Never apply it to video
                # retiming or transparent silhouettes, where genuine motion matters.
                from .structure_matching import MIN_LOCAL_FLOW_FRACTION,structure_transport,structure_handoff
                if (not scene_cut_guard and (force_coarse or self.local_flow_fraction<MIN_LOCAL_FLOW_FRACTION)
                        and aa.getchannel("A").getextrema()==(255,255)
                        and bb.getchannel("A").getextrema()==(255,255)):
                    coarse=structure_transport(cv2,first,second)
                    if coarse is not None:
                        self.field_a,self.field_b,self.structure_match=coarse
                        if coarse_handoff:
                            self.handoff_clock=structure_handoff(cv2,first,second,self.field_a,self.field_b)
                            from .structure_matching import handoff_weight
                            middle=handoff_weight(self.handoff_clock,.5)
                            self.structure_match["handoff"]="coarse-registered-structure-clock"
                            self.structure_match["midpoint_blended_fraction"]=float(((middle>.05)&(middle<.95)).mean())
                        # Keep the original local confidence diagnostic.
                        # The soft transport itself is not verified pixel flow.
                # Video interpolation (not explicit morph transitions) must
                # not invent motion across uncontrolled shot changes.
                if scene_cut_guard:
                    with aa.resize(self.analysis_size) as left,bb.resize(self.analysis_size) as right:
                        delta=np.abs(np.asarray(left,dtype=np.float32)[...,:3]-np.asarray(right,dtype=np.float32)[...,:3])
                        difference=float(delta.mean())
                    self.scene_cut=difference>65 or (difference>45 and float(min(va.mean(),vb.mean()))<.6)
            finally:
                cv2.setNumThreads(old)

    def report(self):
        if self.field_a is None:
            return {"method":"coverage-morph-no-corresponding-surface","analysis_size":None}
        method=("scene-cut-nearest-source-frame" if self.scene_cut else
                "insufficient-grid-linear-comparison" if self.insufficient_grid else
                "coarse-structure-transport" if self.structure_match is not None else "bidirectional-dis-checked-flow")
        return {"method":method,"analysis_size":list(self.analysis_size),"opencv_version":self.cv2.__version__,
                "a_confident_fraction":float(self.conf_a.mean()),"b_confident_fraction":float(self.conf_b.mean()),
                "max_a_displacement_analysis_px":float(np.linalg.norm(self.field_a,axis=2).max()),
                "max_b_displacement_analysis_px":float(np.linalg.norm(self.field_b,axis=2).max()),
                "coverage_aligned":self.anchor is not None,
                "local_flow_valid_fraction":self.local_flow_fraction,
                "structure_matching":self.structure_match}

    def _inverse(self,x,y,field,confidence,fraction):
        cv2=self.cv2
        w,h=self.size
        sw,sh=self.analysis_size
        xx=np.broadcast_to(x,(len(y),w)).copy()
        yy=np.broadcast_to(y,(len(y),w)).copy()
        sx,sy=xx,yy
        for _ in range(5):
            mx=(sx+.5)*sw/w-.5
            my=(sy+.5)*sh/h-.5
            vectors=cv2.remap(field,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
            estimate_x=xx-fraction*vectors[...,0]*w/sw
            estimate_y=yy-fraction*vectors[...,1]*h/sh
            # Damped inverse iteration reduces oscillation near a changing
            # displacement field without blurring final source pixels.
            sx=.25*sx+.75*estimate_x
            sy=.25*sy+.75*estimate_y
        reliability=cv2.remap(confidence,(sx+.5)*sw/w-.5,(sy+.5)*sh/h-.5,
                              cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        return sx,sy,np.clip(reliability,0,1)

    def render(self,progress):
        if not 0<=progress<=1:
            raise ValueError("Structure morph progress must be in [0,1]")
        if progress==0:
            return self.a.copy()
        if progress==1:
            return self.b.copy()
        if self.field_a is None:
            return coverage_morph(self.a,self.b,progress)
        if self.scene_cut:
            return (self.a if progress<.5 else self.b).copy()
        p=float(progress)
        aa=np.asarray(self.aligned_a if self.aligned_a is not None else self.a,dtype=np.uint8)
        bb=np.asarray(self.aligned_b if self.aligned_b is not None else self.b,dtype=np.uint8)
        w,h=self.size
        out=Image.new("RGBA",self.size)
        xx=np.arange(w,dtype=np.float32)[None,:]
        for y in range(0,h,TILE_ROWS):
            end=min(h,y+TILE_ROWS)
            yy=np.arange(y,end,dtype=np.float32)[:,None]
            ax,ay,ac=self._inverse(xx,yy,self.field_a,self.conf_a,p)
            bx,by,bc=self._inverse(xx,yy,self.field_b,self.conf_b,1-p)
            rgb_a,alpha_a=_sample(aa,ax,ay)
            rgb_b,alpha_b=_sample(bb,bx,by)
            # Suppress unreliable correspondences but retain a bounded
            # fallback blend if both endpoints are disoccluded/unmatched.
            if self.handoff_clock is not None:
                from .structure_matching import handoff_weight
                sw,sh=self.analysis_size
                mx=np.broadcast_to((xx+.5)*sw/w-.5,(end-y,w)).copy()
                my=np.broadcast_to((yy+.5)*sh/h-.5,(end-y,w)).copy()
                clocks=self.cv2.remap(self.handoff_clock,mx,my,self.cv2.INTER_LINEAR,
                                     borderMode=self.cv2.BORDER_REPLICATE)
                wb=handoff_weight(clocks,p)
                wa=1-wb
            elif self.structure_match is not None:
                wa=np.full_like(ac,1-p)
                wb=np.full_like(bc,p)
            else:
                wa=(1-p)*(.25+.75*ac)
                wb=p*(.25+.75*bc)
            total=wa+wb
            wa,wb=wa/total,wb/total
            alpha=wa*alpha_a+wb*alpha_b
            premul=rgb_a*wa[...,None]+rgb_b*wb[...,None]
            rgb=np.divide(premul,alpha[...,None],out=np.zeros_like(premul),where=alpha[...,None]>1e-7)
            rgba=np.concatenate((rgb,alpha[...,None]),axis=-1)
            with Image.fromarray(np.uint8(np.rint(np.clip(rgba,0,1)*255)),"RGBA") as tile:
                out.paste(tile,(0,y))
        if self.anchor is not None:
            with out:
                return _warp_box(out,self.anchor,_lerp_box(self.ba,self.bb,p))
        return out

    def close(self):
        for image in (self.aligned_a,self.aligned_b):
            if image is not None:
                image.close()
        self.aligned_a=self.aligned_b=None


def structure_morph(a,b,progress,*,align_coverage=True,coarse_handoff=True,force_coarse=False):
    if progress==0:
        return a.copy()
    if progress==1:
        return b.copy()
    plan=StructureMorph(a,b,align_coverage=align_coverage,coarse_handoff=coarse_handoff,force_coarse=force_coarse)
    try:
        return plan.render(progress)
    finally:
        plan.close()
