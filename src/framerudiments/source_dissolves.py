"""Exact two-source dissolve windows with explicit inward trim endpoint holds."""
from fractions import Fraction

from PIL import Image

from .effect_graph_transitions import render_transition, blend_transition_weight
from .pinned_overlay import validated_single
from .optics import JOINS
from .effect_graph_transition_geometry import GEOMETRIC_STYLES

SOURCE_TRANSITION_STYLES={"dissolve","rgb_spin","spin_zoom","phantom_in","colour_distance","cross_zoom",
    "soft_dissolve","rise_dissolve","blur_dissolve","dispersion","shockwave",
    "glass_pan","exposure_zoom","petal","star_iris","dip_black","push_pull","fast_blur_zoom","signal_crack","pinned_mask","compound_graph","coverage_morph","structure_morph","structure_handoff","scene_morph_step","edge_mesh_morph","edge_mesh_strong_morph","sfx_rgb_glitch","wipe","radial"} | JOINS | GEOMETRIC_STYLES


class SourceDissolves:
    def __init__(self,rows,children,ticks,project=None):
        self.rows=[]
        if not isinstance(rows,list) or not 1<=len(rows)<=63:
            raise ValueError("Bounded source dissolve list required")
        ids={child.id:child for child in children}
        order={child.id:i for i,child in enumerate(children)}
        for row in rows:
            if (not isinstance(row,dict) or not {"from","to","begin_ticks","end_ticks","outside_trim"}<=set(row)
                    or set(row)-{"from","to","begin_ticks","end_ticks","outside_trim","style","mask_asset","mask_channel","compound_recipe"}):
                raise ValueError("Invalid source transition declaration")
            style=row.get("style","dissolve")
            if not isinstance(style,str) or style not in SOURCE_TRANSITION_STYLES:
                raise ValueError("Unknown native source transition style")
            mask=None
            if style=="pinned_mask":
                if not {"mask_asset","mask_channel"}<=set(row) or row["mask_channel"] not in ("red","green","blue","luminance"):
                    raise ValueError("Pinned mask requires explicit asset and coverage channel")
                ref=({k:v for k,v in project.ref(row["mask_asset"]).items() if k in ("path","sha256")}
                     if project is not None else row["mask_asset"])
                ref,source=validated_single(ref,"rgb")
                mask=(ref,row["mask_channel"],source)
            elif {"mask_asset","mask_channel"}.intersection(row):
                raise ValueError("Mask asset requires pinned_mask style")
            if style!="compound_graph" and "compound_recipe" in row:
                raise ValueError("Compound recipe requires compound_graph style")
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
            if style=="compound_graph":
                from .compound_transition import CompoundTransition
                if "compound_recipe" not in row:
                    raise ValueError("Compound transition requires a native effect recipe")
                canvas=(children_in_pair[0].project.width,children_in_pair[0].project.height)
                mask=CompoundTransition(row["compound_recipe"],canvas,project)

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
            self.rows.append((begin,end,a,b,style,mask))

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
    def blend(a,b,progress,style="dissolve",mask=None):
        if progress<=0:
            return a.copy()
        if progress>=1:
            return b.copy()
        if style=="compound_graph":
            from .compound_transition import CompoundTransition
            if not isinstance(mask,CompoundTransition):
                raise ValueError("Compound transition requires a validated effect recipe")
            return mask.render(a,b,progress)
        if style=="pinned_mask":
            if mask is None:
                raise ValueError("Pinned mask transition has no validated asset")
            import numpy as np
            _,channel,source=mask
            extent=source.timestamps[-1]+1/source.nominal_rate
            with source.read(source.frame_at(progress*extent)) as frame:
                plane=frame.convert("L") if channel=="luminance" else frame.getchannel(channel[0].upper())
                with plane,plane.resize(a.size,Image.Resampling.BILINEAR) as coverage:
                    result=Image.new("RGBA",a.size)
                    for y in range(0,a.height,128):
                        box=(0,y,a.width,min(a.height,y+128))
                        with a.crop(box) as aa,b.crop(box) as bb,coverage.crop(box) as cc:
                            weight=np.asarray(cc,dtype=np.float32)/255
                            with blend_transition_weight(aa,bb,weight) as tile:
                                result.paste(tile,(0,y))
                    return result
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
