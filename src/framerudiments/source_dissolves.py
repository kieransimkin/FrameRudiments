"""Exact two-source dissolve windows with explicit inward trim endpoint holds."""
from fractions import Fraction

from PIL import Image

from .effect_graph_transitions import render_transition


class SourceDissolves:
    def __init__(self,rows,children,ticks):
        self.rows=[]
        if not isinstance(rows,list) or not 1<=len(rows)<=63:
            raise ValueError("Bounded source dissolve list required")
        ids={child.id:child for child in children}
        order={child.id:i for i,child in enumerate(children)}
        for row in rows:
            if (not isinstance(row,dict) or set(row)!={"from","to","begin_ticks","end_ticks","outside_trim"}
                    or row["outside_trim"]!="hold-inward-endpoint" or row["from"] not in ids or row["to"] not in ids
                    or order[row["to"]]!=order[row["from"]]+1):
                raise ValueError("Source dissolve requires adjacent child IDs and explicit trim policy")
            a,b=ids[row["from"]],ids[row["to"]]
            if (a.blend_mode!="normal" or b.blend_mode!="normal" or a.clock.end!=b.clock.begin
                    or any(child.cfg.get("type") not in ("image-clip","video-clip") for child in (a,b))):
                raise ValueError("Source dissolve needs normal adjacent clips sharing an exact cut")
            if type(row["begin_ticks"]) is not int or type(row["end_ticks"]) is not int:
                raise ValueError("Source dissolve bounds need exact integer ticks")
            begin,end=Fraction(row["begin_ticks"],ticks),Fraction(row["end_ticks"],ticks)
            if not a.clock.begin<=begin<a.clock.end<end<=b.clock.end:
                raise ValueError("Source dissolve window must straddle the cut within both clip extents")
            if self.rows and begin<self.rows[-1][1]:
                raise ValueError("Source dissolve windows must be chronological and non-overlapping")
            self.rows.append((begin,end,a,b))

    def active(self,time,side):
        for row in self.rows:
            if (row[0]<=time<row[1] if side=="right" else row[0]<time<=row[1]):
                return row
        return None

    @staticmethod
    def child_time(child,time,side,active):
        if active is not None and child in active[2:]:
            if time<child.clock.begin or (time==child.clock.begin and side=="left"):
                return child.clock.begin,"right"
            if time>child.clock.end or (time==child.clock.end and side=="right"):
                return child.clock.end,"left"
        return time,side

    @staticmethod
    def blend(a,b,progress):
        # Reuse the premultiplied-alpha transition renderer in bounded strips.
        # A dissolve has spatially constant weight, so this is pixel-identical.
        result=Image.new("RGBA",a.size)
        for y in range(0,a.height,128):
            box=(0,y,a.width,min(a.height,y+128))
            with a.crop(box) as aa,b.crop(box) as bb,render_transition(aa,bb,{"transition_style":"dissolve","progress":float(progress)}) as tile:
                result.paste(tile,(0,y))
        return result
