"""Identity-pinned comparisons assembled from native optical and graph nodes."""
import math
from pathlib import Path
from hashlib import sha256
from ..io import parse_json
from .filmora_catalog_assets import _within,_relative_file,MAX_DESCRIPTOR

# Actual local descriptor filename and GUID pairs, not vendor shader source.
IDENTITIES={
    "AI_Caption_FlowInOut": ("AI_Caption_FlowInOut.conf", "411A7836-111C-44B2-9C72-85ED8931675C"),
    "AI_Caption_Glow": ("AI_Caption_Glow.conf", "EEADE0F1-B6AA-498B-9F64-9571ABBDCF4A"),
    "AI_Caption_Glow_02": ("AI_Caption_Glow_02.conf", "9D31E0B5-BCE3-4DE7-A32F-841D70616AF3"),
    "AI_Caption_Horizontal_Bounce_01": ("AI_Caption_Horizontal_Bounce_01.conf", "89A6A1B1-38FD-4FC7-9174-6068CA308D6C"),
    "AI_Caption_Horizontal_Bounce_02": ("AI_Caption_Horizontal_Bounce_02.conf", "B1033BEA-FC3B-4B4D-AECE-8B86E4C61E22"),
    "AI_Caption_Pop": ("AI_Caption_Pop.conf", "C764FB00-26CC-4779-99CA-200177E742D1"),
    "AI_Caption_Tilt": ("AI_Caption_Tilt.conf", "67B81567-9C4A-49EE-A644-0410112EEF01"),
    "Allpurpose Edge": ("Allpurpose Edge.conf", "46737C07-D034-42A4-875A-FA7ABDACBC16"),
    "Basic3DEffect": ("Basic3DEffect.conf", "CBA9E9E4-988B-41BA-82DB-45574DC8B410"),
    "BeautifyImg": ("BeautifyImg.conf", "D3FFB279-0581-4c3c-8CAC-CB2E1D148614"),
    "BlueExplosion": ("BlueExplosion.conf", "4E3B761D-7A15-411a-A2E7-B0832D755F6D"),
    "Blur Bars": ("Blur Bars.conf", "9D4FE39F-2DDD-4F97-9675-65F80A51A6EC"),
    "Canvas": ("Canvas.conf", "B23034C1-24C4-4504-9776-6805CFBD7F03"),
    "Chaos 1": ("cameraShake3.conf", "B84A6B57-861A-4931-835D-4B52E255CB34"),
    "Chaos 2": ("cameraQuake3.conf", "B84A6B57-861A-4931-815D-4B52E1C5DC47"),
    "Classic": ("Classic.conf", "49D37319-8F37-4593-BBAF-9FF0A6307C01"),
    "Custom Light": ("Custom Light.conf", "AI-Light-274CA138-765B-499C-B587-95531F789514"),
    "Distort": ("Distort.conf", "8E3062B2-FA4C-44be-8DF1-2187B4FBEB4A"),
    "Domain_Warping": ("Domain_Warping.conf", "8B9F31FB-B828-4919-A6A5-DFB193524019"),
    "Face Cluster Mosaic": ("Face Cluster Mosaic.conf", "55DE3F95-AC83-4310-ADDF-F832997AA4E6"),
    "GetColor": ("GetColor.conf", "309BBE5F-12C8-4ded-9689-A69896691A87"),
    "Gitch1": ("Gitch1.conf", "CDE0BEA4-5EEB-4A40-9A88-81B142F3D6D5"),
    "Gitch2": ("Gitch2.conf", "252930DB-8102-478B-B01F-09591DA02B5F"),
    "Human_Glitch": ("Human_Glitch.conf", "BAFB0B38-BD3E-45EE-B369-8939FE33087A"),
    "Human_Pixelate": ("Human_Pixelate.conf", "E080807D-C5B9-472B-93B3-A0E79D4C4458"),
    "Interwoven": ("Interwoven.conf", "BF5E66ED-3D2D-4BC8-AB1C-C0A03999D3E4"),
    "LookYounger": ("LookYounger.conf", "24950053-F61A-4CC7-99B9-D36879ABA99F"),
    "Mild": ("cameraWiggle1.conf", "B84A6B57-861A-4931-815D-4B52E1C5CA23"),
    "MirrorFlip": ("MirrorFlip.conf", "BE80CF63-1E35-4b1f-92A3-B1FACD636AEA"),
    "Money": ("Money.conf", "9C488EA5-79EB-46A6-A4EE-4F16DE09F5F4"),
    "Narrow": ("Narrow.conf", "07992914-52E9-4e8f-A022-01BE34F9C4F0"),
    "Radio Explike FX": ("RadioExplikeFX.conf", "2FFCED76-6277-41a5-B1AD-4BB27C8D44D3"),
    "Rise": ("Rise.conf", "BECC0DB2-67E8-4a9c-BFFB-B1AFD8351811"),
    "Rotate": ("Rotate.conf", "9B6A315E-2CEA-42b0-ABB2-A20FB790A433"),
    "Screen": ("Screen.conf", "20D18E32-E3C0-4063-8F0F-8E7C2DF00F7F"),
    "Shadow": ("Shadow.conf", "D4A1FDF7-FD14-490e-8D29-177AEC4DED39"),
    "ShineB": ("ShineB.conf", "35B558CD-37D6-43aa-8AA2-1E3090524931"),
    "Sideways 1": ("cameraShake1.conf", "B84A6B57-861A-4931-815D-4B52E1C56B34"),
    "Sideways 2": ("cameraQuake1.conf", "B84A6B57-861A-4931-815D-4B52E1C5DC45"),
    "SimpleElegent": ("SimpleElegent.conf", "94C674C7-B853-4b72-A035-46412DA6B447"),
    "Split Style": ("Split Style.conf", "569E97C5-13FB-441a-B3C1-EA0CEC829623"),
    "SunKissed": ("SunKissed.conf", "9B478F78-6FE4-46b1-AF38-7C83100B7E5D"),
    "SunShine": ("SunShine.conf", "E05DAB18-F084-445b-BEA6-9EE4D7E5249B"),
    "Up-Down 1": ("cameraShake2.conf", "B84A6B57-861A-4931-825D-4B42E1C3CB34"),
    "Up-Down 2": ("cameraQuake2.conf", "B84A6B57-861A-4931-815D-4B52E1C5DC46"),
    "Video Light": ("Video Light.conf", "1C91B5FC-C059-4968-B2D6-B92AF3B56B0D"),
    "Wash": ("Wash.conf", "647304F8-B2DC-4200-B8B2-E8FF95020A44"),
    "Water": ("Water.conf", "56D37319-8F37-4593-BBAF-9FF0A6307C01"),
    "WaterSuffer": ("WaterSuffer.conf", "AF1C5813-A7C2-4d6a-8AD7-95C3D70A8F78"),
    "Willow": ("Willow.conf", "DEE5DFA9-F7FE-4cd1-9871-37A3C7673A1A"),
}
MATTE_REQUIRED={"Face Cluster Mosaic","Human_Glitch","Human_Pixelate"}
CAPTION_ONLY={name for name in IDENTITIES if name.startswith("AI_Caption_")}


def inspect_visual_recipe(folder,name):
    identity=IDENTITIES.get(name)
    if identity is None:
        return None
    try:
        data=_within(Path(folder),"Data")
        path=_relative_file(data,identity[0],{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc.get("GUID","").casefold()!=identity[1].casefold():
            return None
        parameters=doc.get("PARAMS",[])
        if not isinstance(parameters,list) or len(parameters)>128:
            return None
        observed={p["NAME"]:p.get("DEFAULT") for p in parameters if isinstance(p,dict) and isinstance(p.get("NAME"),str)}
        return {"kind":"builtin-visual-graph","guid":identity[1],"config_file":path.name,
                "config_sha256":sha256(raw).hexdigest(),"observed_defaults":observed,
                "input_scope":"caption-alpha" if name in CAPTION_ONLY else "source-matte" if name in MATTE_REQUIRED else "visual-source",
                "comparison_scope":"native-optical-graph-comparison"}
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None


def visual_graph(row,progress,*,install_root,source_matte=False,canvas=(1920,1080)):
    name=row["name"]
    recipe=row["visual_recipe"]
    folder=_within(install_root,row["location"])
    if inspect_visual_recipe(folder,name)!=recipe:
        raise ValueError("Installed visual descriptor changed since catalogue audit")
    if name in MATTE_REQUIRED and not source_matte:
        raise ValueError("Explicit source matte required for subject/face-selective effect")
    if not isinstance(canvas,(tuple,list)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Visual comparison needs a bounded target canvas")
    if not 0<=progress<=1:
        raise ValueError("Visual comparison progress outside [0,1]")
    nodes=[{"id":"a","type":"source"}]
    def add(kind,*inputs,**controls):
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":list(inputs),**controls})
        return uid
    def optic(source,mode,**controls):
        return add("optical",source,optic=mode,**{"optic_"+k:v for k,v in controls.items()})
    def chain(*modes):
        out="a"
        for mode in modes:
            out=optic(out,mode)
        return out
    def layer(source,kind,**controls):
        return add("layer_style",source,style_type=kind,**controls)
    def composite(a,b):
        return add("composite",a,b,mode="over")
    def matte_effect(effect,feather=0):
        nodes.append({"id":"source-matte","type":"source"})
        return add("transition","a",effect,"source-matte",transition_style="matte",matte_channel="luminance",
                   progress=.5,threshold=.5,feather=feather)
    p=progress
    pulse=math.sin(math.pi*p)
    defaults=recipe["observed_defaults"]
    out="a"
    if name in ("AI_Caption_Glow","AI_Caption_Glow_02"):
        strength=.65 if name=="AI_Caption_Glow" else .15+.8*pulse
        out=layer(out,"outer_glow",style_color="#fff2b5",style_blur=12,style_width=2,style_strength=strength)
    elif name=="AI_Caption_FlowInOut":
        out=optic(out,"transform",scale_x=.72+.28*pulse,scale_y=.86+.14*pulse,x=.20*(2*p-1))
        out=optic(out,"directional",amount=.18*(1-pulse),angle=0)
        out=add("opacity",out,opacity=min(1.,4*p,4*(1-p)))
    elif name in ("AI_Caption_Horizontal_Bounce_01","AI_Caption_Horizontal_Bounce_02","AI_Caption_Pop"):
        bounce=1+.22*math.sin(3*math.pi*p)*(1-p)
        out=optic(out,"transform",scale_x=(.6+.4*p)*bounce if name!="AI_Caption_Pop" else (.4+.6*p)*bounce,
                  scale_y=1 if name!="AI_Caption_Pop" else (.4+.6*p)*bounce,
                  x=(.05 if name=="AI_Caption_Horizontal_Bounce_01" else -.05 if name=="AI_Caption_Horizontal_Bounce_02" else 0)*pulse)
        if name!="AI_Caption_Pop":
            out=optic(out,"directional",amount=.12*pulse,angle=0)
    elif name=="AI_Caption_Tilt":
        out=optic(out,"transform",angle=15*pulse)
    elif name=="Allpurpose Edge":
        out=layer(out,"outline",style_color=f'#{defaults["color"]:06x}',style_width=min(64,defaults["thickness"]*.2),
                  style_strength=defaults["opacity"]/100,outline_position="outer")
    elif name=="Basic3DEffect":
        out=optic(out,"plane",pitch=30*pulse,yaw=-20*pulse,angle=5*pulse)
    elif name in ("BeautifyImg","LookYounger"):
        out=optic(out,"smooth_skin",amount=.6 if name=="BeautifyImg" else .8,softness=.35)
    elif name=="BlueExplosion":
        out=optic(out,"cobalt_plasma",amount=.7,phase=p)
        out=optic(out,"explosion",amount=.3,phase=p)
    elif name in ("Blur Bars","Interwoven"):
        background=optic(out,"box_blur",amount=.85,size=.6)
        if name=="Interwoven":
            background=optic(background,"woven",amount=.65)
        foreground=optic(out,"transform",scale_x=defaults["Source_Width"],scale_y=1)
        out=composite(background,foreground)
    elif name=="Canvas":
        out=optic(out,"woven",amount=.65,size=.25)
    elif name=="Classic":
        out=chain("sepia","engraving")
    elif name in ("Chaos 1","Chaos 2","Mild","Sideways 1","Sideways 2","Up-Down 1","Up-Down 2"):
        # Raw vendor frequency units differ across families; use declared
        # directional balance and independent bounded physical phase rate.
        frequency=1 if name=="Mild" else 8 if name.startswith("Chaos") else 12
        out=optic(out,"phase_shake",x=defaults["Pos_X"]*.25,y=defaults["Pos_Y"]*.25,
                  angle=defaults["Rot_Z"]*.25,frequency=frequency,phase=p)
        if defaults.get("RGB_Separate"):
            out=optic(out,"rgb_split",spread=.05 if name=="Mild" else .12)
        if defaults.get("Motion_Blur"):
            out=optic(out,"directional",amount=.16,angle=90 if name.startswith("Up-Down") else 0)
    elif name in ("Custom Light","Video Light"):
        amount=defaults.get("LightIntensity1",defaults.get("LightIntensity",35))/100
        out=optic(out,"point_light",amount=amount,size=.5,x=(defaults["PositionXX1"]-50)/100,
                  y=(defaults["PositionYY1"]-50)/100,warmth=.4 if name=="Custom Light" else 0)
    elif name=="Distort":
        out=add("spatial_warp",out,warp_type="wave",warp_amplitude=[canvas[0]*.02,canvas[1]*.018],
                warp_scale=[max(1,canvas[0]/5),max(1,canvas[1]/5)],warp_phase=p*math.tau,warp_border="mirror")
    elif name=="Domain_Warping":
        out=add("spatial_warp",out,warp_type="turbulence",warp_amplitude=[canvas[0]*.012,canvas[1]*.012],
                warp_scale=[max(1,canvas[0]/4),max(1,canvas[1]/4)],warp_phase=p*math.tau,warp_octaves=3,
                warp_border="mirror")
    elif name in ("Face Cluster Mosaic","Human_Pixelate"):
        effect=optic(out,"mosaic",size=.25 if name=="Face Cluster Mosaic" else .5)
        out=matte_effect(effect,.3 if name=="Face Cluster Mosaic" else .0)
    elif name=="Human_Glitch":
        effect=optic(optic(out,"signal",phase=p),"rgb_split",spread=.12)
        out=matte_effect(effect)
    elif name=="GetColor":
        out=optic(out,"selective_colour",size=.3,x=(defaults["DecolorPosX"]-50)/100,
                  y=(defaults["DecolorPosY"]-50)/100)
    elif name=="Gitch1":
        out=optic(optic(out,"signal",phase=p),"rgb_split",spread=.12)
    elif name=="Gitch2":
        out=optic(optic(out,"vcr",phase=p,spread=.6),"rolling_shutter",phase=p,frequency=10)
    elif name=="MirrorFlip":
        out=chain("mirror_x","mirror_y")
    elif name=="Money":
        out=optic(out,"waves",amount=defaults["amplitud"]/100,phase=p)
    elif name=="Narrow":
        out=optic(out,"transform",scale_x=defaults["percent"]/100,scale_y=1)
    elif name=="Radio Explike FX":
        out=optic(optic(out,"radial_spin_blur",amount=.6,size=.5),"rgb_split",spread=.08)
    elif name=="Rise":
        out=optic(out,"grade",exposure=.3,warmth=.13,contrast=-.15)
    elif name=="Rotate":
        out=optic(out,"transform",angle=360*p)
    elif name=="Screen":
        out=optic(out,"scanlines",amount=.65,phase=p,frequency=80)
    elif name=="Shadow":
        out=layer(out,"drop_shadow",style_color="#17172a",style_offset=[6,8],style_blur=8)
    elif name=="ShineB":
        out=optic(out,"shine_flare",amount=.45,angle=35,size=.5,rays=8)
    elif name=="SimpleElegent":
        out=optic(out,"grade",contrast=.12,saturation=-.15,warmth=.06)
    elif name=="Split Style":
        out=optic(out,"split_light",amount=.7,angle=90)
    elif name=="SunKissed":
        out=optic(out,"grade",warmth=.38,exposure=.2,saturation=.15)
    elif name=="SunShine":
        out=optic(out,"sun_rays",amount=.55,x=(defaults["centerX"]-50)/100,
                  y=(defaults["centerY"]-50)/100,phase=p,spread=.35)
    elif name=="Wash":
        out=optic(out,"grade",contrast=-.35,saturation=-.3,exposure=.2)
    elif name=="Water":
        out=optic(optic(out,"waves",amount=.4,phase=p),"emboss",amount=.35)
    elif name=="WaterSuffer":
        out=optic(optic(out,"waves",amount=.7,phase=p),"box_blur",amount=.2,size=.2)
    elif name=="Willow":
        out=optic(optic(out,"mono"),"grade",contrast=-.15,warmth=.05)
    else:
        raise ValueError("Unknown native comparison recipe")
    return {"nodes":nodes,"output":out}
