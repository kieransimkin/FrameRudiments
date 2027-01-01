"""Reference graph composition for installed utility descriptors."""
import math
from ..effect_graph import EffectGraph
from ..effect_graph_blend import COMPOSITE_MODES
from ..io import number

IDENTITIES={
    "BackGround Erode":("Data/BackGround Erode.conf","2FB07150-54FD-9DB0-6A1D-D424A90FF154"),
    "BlendBase":("Data/BlendBase.conf","6904F98A-FD9B-5B92-6A2C-6895D82D2437"),
    "BlendBoom":("Data/BlendBoom.conf","59C58FC9-6DEB-4DE3-9020-DEA787548785"),
    "BlendLayer":("Data/BlendLayer.conf","2825B909-5C51-FBFB-6B48-69E03D4D8FE7"),
    "Char Scale":("Data/char_scale.conf","26A97A4E-20A4-45F4-95BC-ECDE3F4A336E"),
    "Logo Ray Scan":("Data/Logo Ray Scan.conf","235F1C86-7614-4B75-A679-BC30475A59A4"),
    "Logo Opening Noise":("Data/Logo Opening Noise.conf","AD776758-B347-4966-BE34-9C59785984FF"),
    "Burning_Paper":("Data/Burning_Paper.conf","F7BFEBED-84C5-4586-87F6-05E57E149FF0"),
}


def utility_graph(name,d,progress,canvas,controls):
    controls={} if controls is None else controls
    allowed={"BlendLayer":{"mode"},"Char Scale":{"unit_plate","scale"},
             "Logo Ray Scan":{"angle_degrees"},"Logo Opening Noise":{"seed"},
             "Burning_Paper":{"seed"}}.get(name,set())
    if not isinstance(controls,dict) or set(controls)-allowed:
        raise ValueError("Unknown native utility control")
    nodes=[{"id":"a","type":"source"}]
    def add(kind,inputs,**config):
        uid=f"utility-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":inputs,**config})
        return uid

    if name=="BackGround Erode":
        kernel=d["kernelSize"]
        if type(kernel) not in (int,float) or not float(kernel).is_integer() or int(kernel)%2!=1 or not 1<=kernel<=33:
            raise ValueError("Native reference needs odd bounded erosion kernel")
        out=add("raster_effect",["a"],raster_type="alpha_erode",erode_radius=(kernel-1)/2)
    elif name in ("BlendBase","BlendLayer"):
        nodes.append({"id":"b","type":"source"})
        top="b"
        mode="over"
        if name=="BlendLayer":
            mode=controls.get("mode")
            if mode not in COMPOSITE_MODES:
                raise ValueError("Explicit native blend mode required; vendor enum unverified")
            opacity=number(d["BlendAlpha"],"blend alpha",minimum=0,maximum=100)/100
            opacity*=number(d["Opacity"],"opacity",minimum=0,maximum=100)/100
            top=add("opacity",["b"],opacity=opacity)
        out=add("composite",["a",top],mode=mode)
    elif name=="BlendBoom":
        out=add("filter",["a"],filter_type="bloom",filter_radius=3,
                filter_strength=number(d["BoomIntensity"],"bloom intensity",minimum=0,maximum=4))
    elif name=="Char Scale":
        if controls.get("unit_plate") is not True:
            raise ValueError("Explicit isolated character plate required; no glyph inference")
        scale=number(controls.get("scale",d["scale"]),"character scale",minimum=.01,maximum=10)
        out=add("optical",["a"],optic="transform",optic_scale_x=scale,optic_scale_y=scale)
    elif name=="Logo Ray Scan":
        if "angle_degrees" not in controls:
            raise ValueError("Explicit scan angle required; vendor direction enum unverified")
        angle=number(controls["angle_degrees"],"scan angle",minimum=-360,maximum=360)
        if d["gray"]!=0:
            raise ValueError("Unverified vendor monochrome selector")
        width=number(d["linewidth"],"scan width",minimum=.001,maximum=1)
        strength=number(d["alpha"],"scan opacity",minimum=0,maximum=100)/100
        color=f'#{int(d["color"]):06x}'
        # The existing field is centered on the source, with a transparent
        # triangular palette. Translate its phase across the projected extent.
        size=max(canvas)
        radians=math.radians(angle)
        extent=(abs(math.cos(radians))*canvas[0]+abs(math.sin(radians))*canvas[1])/size
        travel=extent+width
        phase=(.5-progress)*travel
        stops=[{"id":"left","position":0,"color":color,"opacity":0},
               {"id":"rise","position":.5-width/2,"color":color,"opacity":0},
               {"id":"peak","position":.5,"color":color,"opacity":strength},
               {"id":"fall","position":.5+width/2,"color":color,"opacity":0},
               {"id":"right","position":1,"color":color,"opacity":0}]
        if width==1:
            stops=stops[1:-1]
        sweep=add("procedural_field",["a"],field_type="linear",field_output="color",
                  field_alpha_source="current",field_scale=[size,size],field_angle=angle,
                  field_phase=phase,field_palette=stops)
        out=add("composite",["a",sweep],mode="screen")
    else:
        # Identical deterministic noise mask for arbitrary seeks, and genuine
        # matte threshold progression rather than a uniform opacity dissolve.
        blank=add("opacity",["a"],opacity=0)
        seed=controls.get("seed",0)
        mask=add("procedural_field",["a"],field_type="fbm",field_output="grayscale",
                 field_alpha_source="opaque",field_scale=[max(2,min(canvas)/8)]*2,
                 field_octaves=3,field_seed=seed)
        opening=name=="Logo Opening Noise"
        cut=add("transition",[blank,"a",mask] if opening else ["a",blank,mask],
                transition_style="matte",matte_channel="luminance",progress=progress,feather=.06)
        # Ember is derived from the remaining silhouette, not a generic
        # colour fade. Preserve exact endpoints.
        out=cut if opening else add("optical",[cut],optic="ember_outline",
                    optic_amount=math.sin(math.pi*progress) if 0<progress<1 else 0,optic_size=.04)
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
