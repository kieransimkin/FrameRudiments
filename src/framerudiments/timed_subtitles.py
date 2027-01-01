"""Exact source-clock cue tracks using the established native lyric renderer."""
from copy import deepcopy
from hashlib import sha256 as text_hash
from pathlib import Path

from PIL import Image

from .io import fields, sha256
from .video_clip import ClipClock, clip_source_time
from .transforms import MAX_TRANSFORM_PIXELS

CLOCK_FIELDS=("ticks_per_second","timeline_start","timeline_end","source_in","source_out")


def _identity(path):
    stat=Path(path).stat()
    return stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns


class TimedSubtitleLayer:
    """A seekable clip track, not a second text renderer.

    Styles are explicit native TextBlock styles. Each cue selects its
    own pinned style and integer source interval; no musical event grid
    or millisecond rounding is imposed. Lane/order define compositing.
    """
    motion=None
    blend_mode="normal"

    def __init__(self,project,cfg,text_block):
        fields(cfg,{"id","type",*CLOCK_FIELDS,"styles","cues"},"timed subtitle layer")
        self.project,self.cfg,self.id=project,deepcopy(cfg),cfg["id"]
        self.clock=ClipClock(*(cfg[k] for k in CLOCK_FIELDS))
        first,stop=self.clock.frame_interval(project.fps,
            output_limit=project.frame_count if getattr(project,"explicit_output_grid",False) else None,
            output_limit_slack=getattr(project,"_time_sampling_factor",1))
        if (first>=stop and not getattr(project,"fractional_timeline_sampling",False)) or stop>project.frame_count:
            raise ValueError("Subtitle clip must cover output frames within its parent")
        if project.width*project.height>MAX_TRANSFORM_PIXELS:
            raise ValueError("Subtitle canvas exceeds bounded raster size")
        styles=cfg.get("styles")
        if (not isinstance(styles,dict) or not 1<=len(styles)<=128 or any(not isinstance(k,str)
                or not 1<=len(k)<=128 or not isinstance(v,dict) or "font" not in v for k,v in styles.items())):
            raise ValueError("Subtitle styles need explicit pinned fonts")
        self.styles={}
        self.unit_animations={}
        self.fonts={}
        for key,style in styles.items():
            if style.get("mode","current")!="current" or style.get("word_mode","off")!="off":
                raise ValueError("Timed subtitle style does not infer lyric neighbour or word timing")
            from .text_unit_animation import TextUnitAnimation
            appearance=dict(style)
            animation=appearance.pop("unit_animation",None)
            block=text_block(project,appearance,label="timed subtitle")
            if animation is not None:
                self.unit_animations[key]=TextUnitAnimation(animation)
                if block.rich is not None or block.config.get("panel") or block.word_mode!="off":
                    raise ValueError("Unit animation requires a plain timed subtitle style")
            ref=block.font_ref
            self.fonts[ref["path"]]=(ref["sha256"],_identity(ref["path"]))
            self.styles[key]=block
        cues=cfg.get("cues")
        if not isinstance(cues,list) or len(cues)>4096:
            raise ValueError("Subtitle cue count exceeds bound")
        self.cues=[]
        total=0
        for index,c in enumerate(cues):
            if (not isinstance(c,dict) or set(c)!={"start","end","layer","style","text"}
                    or type(c["start"]) is not int or type(c["end"]) is not int
                    or not 0<=c["start"]<c["end"]<=86400*self.clock.ticks_per_second
                    or type(c["layer"]) is not int or not 0<=c["layer"]<=127
                    or not isinstance(c["style"],str) or c["style"] not in self.styles
                    or not isinstance(c["text"],str) or not 1<=len(c["text"])<=16384 or "\0" in c["text"]):
                raise ValueError("Invalid subtitle cue interval, layer, text or style")
            total+=len(c["text"])
            if total>2*1024*1024:
                raise ValueError("Subtitle aggregate text exceeds bound")
            self.cues.append((index,c.copy(),text_hash(c["text"].encode("utf-8")).hexdigest()))
        self.cues.sort(key=lambda row:(row[1]["layer"],row[0]))
        self.frame_report=None
        self.bounds=None
        self.evidence={"clock":{k:cfg[k] for k in CLOCK_FIELDS},"output_frame_interval":[first,stop],
            "selection":"exact-half-open-source-cues","styles":{k:deepcopy(v) for k,v in styles.items()},
            "cue_count":len(self.cues),"cue_identities":[{"index":i,"source_ticks":[c["start"],c["end"]],
                "layer":c["layer"],"style":c["style"],"text_sha256":digest} for i,c,digest in self.cues]}

    def _check(self):
        for path,(_,identity) in self.fonts.items():
            if _identity(path)!=identity:
                raise ValueError("Pinned subtitle font changed")

    def before_draw(self,frame):
        self.before_draw_time(self.clock.source_time(frame,self.project.fps))

    def before_draw_time(self,time):
        if time is None:
            self.frame_report=None
            self.bounds=None
        else:
            self._check()

    def draw(self,image,ctx):
        time=clip_source_time(self.clock,ctx,self.project.fps)
        self.before_draw_time(time)
        if time is None:
            return None
        ticks=time*self.clock.ticks_per_second
        side=self.clock.source_side(getattr(ctx,"timeline_side","right"))
        active=[]
        self.bounds=None
        for index,c,digest in self.cues:
            visible=c["start"]<=ticks<c["end"] if side=="right" else c["start"]<ticks<=c["end"]
            if not visible:
                continue
            with Image.new("RGBA",image.size) as tile:
                # Reuse established caption layout, rich appearance and
                # supersampling; do not reproduce its glyph rendering here.
                block=self.styles[c["style"]]
                animation=self.unit_animations.get(c["style"])
                animation_report=None
                if animation:
                    from fractions import Fraction
                    progress=animation.progress(ctx,cue_time=(ticks-c["start"])/self.clock.ticks_per_second,
                        cue_duration=Fraction(c["end"]-c["start"],self.clock.ticks_per_second))
                    boxes,shaping=animation.draw(block,tile,c["text"],progress)
                    animation_report={"progress":progress,"shaping":shaping,"clock":animation.clock}
                else:
                    boxes=block.draw(tile,c["text"])
                bounds=tile.getbbox()
                if bounds:
                    image.alpha_composite(tile)
                    if self.bounds:
                        a,b=self.bounds,bounds
                        self.bounds=(min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3]))
                    else:
                        self.bounds=bounds
                active.append({"index":index,"layer":c["layer"],"style":c["style"],
                    "text_sha256":digest,"text_bounds":boxes,**({"unit_animation":animation_report} if animation_report else {})})
        self._check()
        self.frame_report={"source_time":str(time),"source_side":side,"active_cues":active,"visible_bounds":self.bounds}
        return self.bounds

    def close(self):
        self._check()
        for path,(expected,_) in self.fonts.items():
            if sha256(path)!=expected:
                raise ValueError("Pinned subtitle font checksum changed")
        self.styles.clear()
