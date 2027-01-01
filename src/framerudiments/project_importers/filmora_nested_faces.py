"""Explicit authored deformation, skin-matte and tracked sticker comparisons."""
from ..effect_graph import EffectGraph
from ..io import number

IDENTITIES={
    "ARFaceDeformation":("Data/ARFaceDeformation.conf","13B86CCC-AF64-4B47-BD68-D61D8CA534B7"),
    "ARFaceStretch":("Data/ARSticker.conf","9A17C70E-F5A1-4D56-95EE-323486810462"),
    "Sensetime Beauty Converter":("Data/Sensetime Beauty Converter.conf","286C9435-2266-4F3D-9F53-9CE10DDECB69"),
    "SensetimeBeauty":("Data/SensetimeBeauty.conf","B1D49A3C-A157-498E-A2C7-B7B5CFFC201F"),
    "SenseTimeSticker":("Data/SenseTimeSticker.conf","229F9594-88C7-47A1-A403-2197CEB05CA8"),
}


def face_graph(name,d,controls):
    controls={} if controls is None else controls
    nodes=[{"id":"a","type":"source"}]
    def add(kind,inputs,**config):
        key=f"face-{len(nodes)}"
        nodes.append({"id":key,"type":kind,"inputs":inputs,**config})
        return key
    if name=="SenseTimeSticker":
        if controls!={"tracked_plate":True} or d["Profile"] not in (None,""):
            raise ValueError("Explicit caller-tracked sticker plate required; vendor profile unverified")
        nodes.append({"id":"sticker","type":"source"})
        out=add("composite",["a","sticker"],mode="over")
    else:
        beauty=not name.startswith("ARFace")
        required={"face_map","amplitude_px"}|({"skin_matte","smooth_radius_px"} if beauty else set())
        if (not isinstance(controls,dict) or set(controls)!=required or controls.get("face_map") is not True
                or beauty and controls.get("skin_matte") is not True):
            raise ValueError("Explicit face_map, amplitude_px and beauty skin_matte/smooth_radius_px required")
        amp=controls["amplitude_px"]
        if not isinstance(amp,list) or len(amp)!=2:
            raise ValueError("Face amplitude requires explicit native X/Y pixel pair")
        for v in amp:
            number(v,"face displacement amplitude",minimum=0,maximum=256)
        if not beauty and (d["modelType"]!=0 or d["Scale"]!=1 or any(d[f"{k}_{a}"]!=0 for k in ("Rotate","Position") for a in "XYZ")):
            raise ValueError("Nondefault vendor face model/pose controls require explicit mapping")
        nodes.append({"id":"face-map","type":"source"})
        warped=add("spatial_warp",["a","face-map"],warp_type="displacement",warp_amplitude=amp,
                   warp_map_x="r",warp_map_y="g",warp_neutral=128/255,warp_border="transparent")
        out=warped
        if beauty:
            # All geometry controls (eye/jaw/nose/etc.) are embodied only in
            # the caller's authored displacement map. Do not infer landmarks
            # or substitute global skin processing for face-local effects.
            nodes.append({"id":"skin-matte","type":"source"})
            filtered=add("filter",[warped],filter_type="bilateral",filter_radius=controls["smooth_radius_px"],
                         filter_range_sigma=.12,filter_mix=d["smooth_strength"]/100)
            graded=add("optical",[filtered],optic="color_correction",optic_amount=1,
                optic_brightness=d["whiten_strength"]/100,optic_warmth=d["redden_strength"]/100,
                optic_contrast=d["contrast_strength"]/100,optic_saturation=d["saturation_strength"]/100)
            if d["sharpen_strength"]!=0:
                graded=add("optical",[graded],optic="sharpen",optic_amount=1,optic_sharpness=d["sharpen_strength"]/100)
            out=add("optical",[warped,graded,"skin-matte"],optic="masked_mix")
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph
