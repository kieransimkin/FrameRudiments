"""Exact-clock effects over the already-composited lower layer stack."""
from copy import deepcopy

from PIL import Image

from .io import fields, number
from .video_clip import ClipClock, clip_source_time
from .clip_optics import ClipOpticalStack, apply_clip_optics

CLOCK_FIELDS=("ticks_per_second","timeline_start","timeline_end","source_in","source_out")


class AdjustmentClipLayer:
    """Reuse native optical operators on the backdrop at this paint position."""
    motion=None
    blend_mode="normal"
    reads_backdrop=True

    def __init__(self,project,cfg):
        fields(cfg,{"id","type",*CLOCK_FIELDS,"clip_optics","opacity"},"adjustment clip")
        self.project,self.cfg,self.id=project,deepcopy(cfg),cfg["id"]
        self.clock=ClipClock(*(cfg[k] for k in CLOCK_FIELDS))
        first,stop=self.clock.frame_interval(project.fps,
            output_limit=project.frame_count if getattr(project,"explicit_output_grid",False) else None,
            output_limit_slack=getattr(project,"_time_sampling_factor",1))
        if (first>=stop and not getattr(project,"fractional_timeline_sampling",False)) or stop>project.frame_count:
            raise ValueError("Adjustment clip must cover output frames within its parent")
        self.stack=ClipOpticalStack(cfg["clip_optics"],(project.width,project.height),project)
        self.opacity=number(cfg.get("opacity",1),"adjustment opacity",minimum=0,maximum=1)
        self.frame_report=None
        self.bounds=None
        self.evidence={"clock":{k:cfg[k] for k in CLOCK_FIELDS},"output_frame_interval":[first,stop],
                       "selection":"exact-backdrop-at-paint-position","clip_optics":self.stack.config,
                       "opacity":self.opacity}

    def before_draw(self,frame):
        self.before_draw_time(self.clock.source_time(frame,self.project.fps))

    def before_draw_time(self,time):
        if time is None:
            self.frame_report=None
            self.bounds=None

    def draw(self,image,ctx):
        time=clip_source_time(self.clock,ctx,self.project.fps)
        self.before_draw_time(time)
        if time is None:
            return None
        stages,times=self.stack.sample(self.clock,time,ctx)
        self.bounds=None
        if stages and self.opacity:
            # The existing optical stack owns its input. Do not consume or
            # alpha-over the actual backdrop: replace the adjusted plate.
            adjusted,_=apply_clip_optics((image.copy(),(0,0)),image.size,stages)
            with adjusted:
                if self.opacity==1:
                    image.paste(adjusted)
                else:
                    with image.convert("RGBa") as a, adjusted.convert("RGBa") as b:
                        with Image.blend(a,b,self.opacity) as mixed, mixed.convert("RGBA") as result:
                            image.paste(result)
            self.bounds=(0,0,*image.size)
        self.frame_report={"source_time":str(time),"sampled_clip_optics":stages,"clip_optics_times":times,
                           "opacity":self.opacity,"visible_bounds":self.bounds}
        return self.bounds

    def close(self):
        pass
