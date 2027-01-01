"""Exact two-source dissolve windows with explicit inward trim endpoint holds."""
from fractions import Fraction

from PIL import Image

from .effect_graph_transitions import render_transition

SOURCE_TRANSITION_STYLES={"dissolve","rgb_spin","spin_zoom","phantom_in","colour_distance","cross_zoom",
    "soft_dissolve","rise_dissolve","blur_dissolve","dispersion","shockwave",
    "glass_pan","exposure_zoom","petal","star_iris","dip_black","push_pull","fast_blur_zoom","signal_crack"}


class SourceDissolves:
    def __init__(self,rows,children,ticks):
        self.rows=[]
        if not isinstance(rows,list) or not 1<=len(rows)<=63:
            raise ValueError("Bounded source dissolve list required")
        ids={child.id:child for child in children}
        order={child.id:i for i,child in enumerate(children)}
        for row in rows:
            if (not isinstance(row,dict) or not {"from","to","begin_ticks","end_ticks","outside_trim"}<=set(row)
                    or set(row)-{"from","to","begin_ticks","end_ticks","outside_trim","style"}):
                raise ValueError("Invalid source transition declaration")
            style=row.get("style","dissolve")
            if not isinstance(style,str) or style not in SOURCE_TRANSITION_STYLES:
                raise ValueError("Unknown native source transition style")
            if any(v is not None and (not isinstance(v,str) or v not in ids) for v in (row["from"],row["to"])):
                raise ValueError("Unknown source transition child")
            a,b=ids.get(row["from"]),ids.get(row["to"])
            if a is None and b is None:
                raise ValueError("Source transition needs at least one real child")
            children_in_pair=[child for child in (a,b) if child is not None]
            if any(child.blend_mode!="normal" or child.cfg.get("type") not in ("image-clip","video-clip") for child in children_in_pair):
                raise ValueError("Source transition needs normal source-backed clips")
            if style!="dissolve" and any(child.project.width*child.project.height>8_294_400 for child in children_in_pair):
                raise ValueError("Spatial source transition exceeds bounded 4K working canvas")
            if type(row["begin_ticks"]) is not int or type(row["end_ticks"]) is not int:
                raise ValueError("Source transition bounds need exact integer ticks")
            begin,end=Fraction(row["begin_ticks"],ticks),Fraction(row["end_ticks"],ticks)
            if a is not None and b is not None:
                if (row["outside_trim"]!="hold-inward-endpoint" or order[b.id]!=order[a.id]+1 or a.clock.end!=b.clock.begin
                        or not a.clock.begin<=begin<a.clock.end<end<=b.clock.end):
                    raise ValueError("Centered source transition needs adjacent clips and exact cut bounds")
            elif (row["outside_trim"]!="transparent-backdrop" or not
                  (b.clock.begin==begin<end<=b.clock.end if a is None else a.clock.begin<=begin<end==a.clock.end)):
                raise ValueError("Edge transition must be anchored to the actual source and transparent backdrop")
            if self.rows and begin<self.rows[-1][1]:
                raise ValueError("Source dissolve windows must be chronological and non-overlapping")
            self.rows.append((begin,end,a,b,style))

    def active(self,time,side):
        for row in self.rows:
            if (row[0]<=time<row[1] if side=="right" else row[0]<time<=row[1]):
                return row
        return None

    @staticmethod
    def child_time(child,time,side,active):
        if active is not None and child in active[2:4]:
            if time<child.clock.begin or (time==child.clock.begin and side=="left"):
                return child.clock.begin,"right"
            if time>child.clock.end or (time==child.clock.end and side=="right"):
                return child.clock.end,"left"
        return time,side

    @staticmethod
    def blend(a,b,progress,style="dissolve"):
        if style!="dissolve":
            # Spatial transforms need the entire canvas, never independent strips.
            return render_transition(a,b,{"transition_style":style,"progress":float(progress)})
        # Reuse the premultiplied-alpha transition renderer in bounded strips.
        # A dissolve has spatially constant weight, so this is pixel-identical.
        result=Image.new("RGBA",a.size)
        for y in range(0,a.height,128):
            box=(0,y,a.width,min(a.height,y+128))
            with a.crop(box) as aa,b.crop(box) as bb,render_transition(aa,bb,{"transition_style":"dissolve","progress":float(progress)}) as tile:
                result.paste(tile,(0,y))
        return result
