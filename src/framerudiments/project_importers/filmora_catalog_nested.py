"""Native comparisons for identified nested utility effect descriptors."""
from pathlib import Path
from hashlib import sha256
from ..io import parse_json
from .filmora_catalog_assets import _within,_relative_file,_descriptor,inspect_asset_recipe,MAX_DESCRIPTOR
from ..cube_lut import MAX_LUT_BYTES,EXTENDED_DISPLAY_CUBE,validate_lut_node
import xml.etree.ElementTree as ET
from .filmora_nested_beams import IDENTITIES as BEAM_IDENTITIES
from .filmora_nested_compositing import IDENTITIES as COMPOSITE_IDENTITIES
from .filmora_nested_particles import IDENTITIES as PARTICLE_IDENTITIES
from .filmora_nested_paths import IDENTITIES as PATH_EFFECT_IDENTITIES
from .filmora_nested_3d import IDENTITIES as THREE_D_IDENTITIES
from .filmora_nested_history import IDENTITIES as HISTORY_IDENTITIES
from .filmora_nested_colour import IDENTITIES as COLOUR_EFFECT_IDENTITIES
from .filmora_nested_text_volume import IDENTITIES as TEXT_VOLUME_IDENTITIES,descriptor_route
from .filmora_nested_faces import IDENTITIES as FACE_IDENTITIES
from .filmora_nested_animation import IDENTITIES as ANIMATION_IDENTITIES
from .filmora_lottie_transform import IDENTITIES as LOTTIE_IDENTITIES, animation_data

IDENTITIES = {
    "Astral": ("Astral.conf", "2BD0B96E-DCC2-7BFF-1263-0B14A9CFC1F6"),
    "Bad_TVSignal": ("Data/BadTV.conf", "9B5EFE7A-C286-406e-A286-681142AC8B66"),
    "Basic 3D": ("Data/basic_3d.conf", "7DD3CCB1-96BB-4705-B273-F65F046838CC"),
    "Bloom": ("Data/bloom.conf", "D8450CCC-B075-43D2-BD5A-72E4A69C255C"),
    "ChromaKey_Mobile": ("ChromaKey_Mobile.conf", "FB0A88DE-7FA8-4915-9CCB-CE4BE49F2A0F"),
    "Copy": ("Data/Copy.conf", "8B7D80EA-09CE-4B5B-A510-F1B83B4752B1"),
    "Direction_blur": ("Data/Direction_blur.conf", "3EA656B6-26DD-458D-86FC-411A58336FD4"),
    "DualKawaseBlur": ("Data/DualKawaseBlur.conf", "5FCCB3C4-83CA-446A-ACCA-08BAE84893D4"),
    "FDOG": ("Data/FDOG.conf", "73E9A631-CC5F-4F01-ADA6-8BD8CA708DEE"),
    "Gaussian Blur": ("Data/Gaussian Blur.conf", "BCBE3824-BB66-4C29-A5DB-DFE4381FAA9F"),
    "Heart Mask": ("Data/Heart Mask.conf", "138113E7-6F74-4C2E-884C-F19F5B251817"),
    "Hexagona Blur": ("Data/Hexagona Blur.conf", "7BBDE578-0484-465D-A55F-A6C9A80F24FA"),
    "Radial Blur": ("Data/Radial Blur.conf", "A75765C5-7A80-4044-A532-51EB2E15024E"),
    "RotateBlur": ("Data/RotateBlur.conf", "ADEF3D57-594C-4267-92FB-BF144827233F"),
    "Sobel Filter": ("Data/Sobel Filter.conf", "8167B53F-E2F8-4667-96EC-F4B1E7F168B6"),
    "SquareBlur": ("Data/SquareBlur.conf", "3DC7BBD0-E1EA-4c23-8947-51BF32442581"),
    "Star5 Mask": ("Data/Star5 Mask.conf", "ECAF3E42-5E76-4688-9323-8EB431646D26"),
    "Text Edge Light": ("Data/Text Edge Light.conf", "FD6450FC-0D8A-4347-9D1A-AF3215EC5FCE"),
    "Text Ray Light": ("Data/TextRayLight.conf", "BC601DF1-0A9B-4BBA-8EDD-F6125912E813"),
    "Turbulence": ("Data/Turbulence.conf", "F22B22B7-3214-4DA5-9B4A-B68A36F3B6EB"),
}


# Installed beam descriptors whose colour, radius and falloff can be compared
# against native alpha-derived outline/glow. No vendor shader parity claimed.
CONTOUR_IDENTITIES = {
    'Beam Saber FireRandom': ('Data/Beam Saber FireRandom.conf', '14ECBC85-F9E7-DB9A-3733-17EE8240A8D6'),
    'Beam Edge Flow1': ('Data/Beam Edge Flow.conf', 'A0C9415F-3BD6-8E5C-E553-BE076A275459'),
    'Beam Saber Arc': ('Data/Beam Saber Arc.conf', 'D0AF64B4-D133-4B73-B64D-AF3470F10E06'),
    'Beam Saber Burning': ('Data/Beam Saber Burning.conf', '51F31FE6-4B01-6EE3-1FEA-F3819CFA27E6'),
    'Beam Saber Cellular': ('Data/Beam Saber Cellular.conf', 'DC701355-0655-CD4A-7065-D8AA346394E7'),
    'Beam Saber Default': ('Data/Beam Saber Default.conf', '8BA75A82-9A5A-3D05-B156-2155BC1E123E'),
    'Beam Saber Energize': ('Data/Beam Saber Energize.conf', 'A653EECF-24EF-988F-7029-345FD0E4A774'),
    'Beam Saber Fire': ('Data/Beam Saber Fire.conf', '66DD6E22-4209-F8FF-A312-B09CBAA94D4C'),
    'Beam Saber Fog': ('Data/Beam Saber Fog.conf', '2964EE3E-BF3F-1AF9-6B56-147206F18197'),
    'Beam Text Saber Default': ('Data/Beam Text Saber Default.conf', 'B1343948-FFC7-F439-79C5-E6EEDE141138'),
    'Beam Text Saber Line Arc': ('Data/Beam Text Saber Line Arc.conf', 'B15EA5FA-CDA9-4AE5-AB71-136298D4AEF7'),
    'Beam Text Saber Line Default': ('Data/Beam Text Saber Line Default.conf', '9144F888-15A5-42BC-9509-081D19C92D7C'),
    'Beam Text Saber Line Fire': ('Data/Beam Text Saber Line Fire.conf', '6488D488-A959-4DA2-A082-7A0D061A06A4'),
}


FIELD_IDENTITIES = {'Beam Shape Noise': ('Data/Beam Shape Noise.conf', '2626CC6E-9F50-78E9-FD00-0BF7E02E6C40'), 'BGColor': ('Data/BGColor.conf', '22CB3F28-3DE4-411E-A555-6A19D91C0B36'), 'FractalNoise': ('Data/FractalNoise.conf', 'D6545134-70B8-4E1A-8669-A11268EA325B'), 'FXAA': ('Data/FXAA.conf', '508D116E-422F-4360-843A-034765A6B39B'), 'progressBar': ('Data/progressBar.conf', 'f229f247-55ae-4082-9654-10d65f7f72c3'), 'UFT_FractalNoise': ('Data/UFT_FractalNoise.conf', '47F0E9B6-2087-4F2F-92E5-820C8211AAEE'), 'UFT_NoiseSimplex': ('Data/UFT_NoiseSimplex.conf', '01F1E4E8-284D-4763-9382-5D5A98C6C606')}

DEPTH_FILTER_IDENTITIES = {'Bilateral Filter': ('Data/Bilateral Filter.conf', '79202789-16FF-4579-8CE1-7FAA22FF32E8'), 'CinematicFocus': ('Data/CinematicFocus.conf', '93D927AC-4787-47EF-A23E-830E0348EFE4'), 'Compare Depth': ('Data/Compare Depth.conf', '602B6F19-AE6B-481D-936A-38308F0A1940'), 'Human Segmentation GL Effect': ('Data/Human Segmentation GL Effect.conf', '39B3A7F0-55E2-464B-9895-D322AA5522FC'), 'HumanSegmentationHairEffect': ('Data/HumanSegmentationHairEffect.conf', 'B4CF1D0F-D10A-1613-6EF4-A4F0D0364978'), 'Orientation Aligned Bilateral': ('Data/Orientation Aligned Bilateral.conf', 'F5FAD96D-470F-4720-8099-82900399047F'), 'SegmentPostProcess': ('Data/SegmentPostProcess.conf', '7F80903A-9A2C-1481-96E0-07EBF554A6A9')}

# The six installed HDR tables share two GUIDs, so folder and exact
# descriptor-selected filename are also part of the identity.
HDR_CUBES = {
    folder: (label, guid)
    for prefix, guid in (("HLG", "C287E4B6-B604-41FD-8913-5DE549FCA87B"),
                         ("PQ", "CBDB8EA2-8726-4077-8594-7F76369364A8"))
    for suffix in ("", "D65", "DCI")
    for folder, label in [(prefix+suffix+"Cube", "HDR_"+prefix+suffix)]
}


def inspect_hdr_cube(folder,name):
    try:
        label,guid=HDR_CUBES[name]
        directory=_within(folder,"Data")
        recipe=inspect_asset_recipe(directory)
        if (not recipe or recipe["kind"]!="cube-lut"
                or recipe["guid"].casefold()!=guid.casefold()
                or recipe["cube"]!=label+".cube"):
            return None
        descriptor,digest=_descriptor(_relative_file(directory,"filter.xml",{".xml"}))
        if descriptor.findtext("Name")!=label or digest!=recipe["filter_sha256"]:
            return None
        path=_relative_file(directory,recipe["cube"],{".cube"})
        if not 0<path.stat().st_size<=MAX_LUT_BYTES:
            return None
        raw=path.read_bytes()
        # Pin the actual asset, without storing or transferring its samples.
        # Full unit-domain and row-count validation is done by the
        # existing native LUT node when a comparison is selected.
        return {**recipe,"kind":"nested-hdr-cube","observed_defaults":{},
                "cube_sha256":sha256(raw).hexdigest(),"encoding":EXTENDED_DISPLAY_CUBE,
                "comparison_scope":"descriptor-selected-hdr-table-signal-preview",
                "unverified_components":["vendor colour-space pipeline","HDR mastering metadata","vendor interpolation"]}
    except (KeyError,OSError,ValueError,TypeError,AttributeError,ET.ParseError):
        return None


def inspect_nested(folder,name):
    if name in HDR_CUBES:
        return inspect_hdr_cube(folder,name)
    try:
        rel,guid=(IDENTITIES | CONTOUR_IDENTITIES | FIELD_IDENTITIES | DEPTH_FILTER_IDENTITIES | BEAM_IDENTITIES | COMPOSITE_IDENTITIES | PARTICLE_IDENTITIES | PATH_EFFECT_IDENTITIES | THREE_D_IDENTITIES | HISTORY_IDENTITIES | COLOUR_EFFECT_IDENTITIES | TEXT_VOLUME_IDENTITIES | FACE_IDENTITIES | ANIMATION_IDENTITIES | LOTTIE_IDENTITIES)[name]
        rel=Path(rel)
        path=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc.get("GUID","").casefold()!=guid.casefold():
            return None
        if name in (FACE_IDENTITIES | ANIMATION_IDENTITIES | LOTTIE_IDENTITIES) and doc.get("NAME")!=name:
            return None
        if name in TEXT_VOLUME_IDENTITIES and not descriptor_route(name,doc):
            return None
        defaults={p["NAME"]:p.get("DEFAULT") for p in doc.get("PARAMS",[]) if isinstance(p,dict)}
        if name in LOTTIE_IDENTITIES:
            if doc.get("OPENGL_TYPE")!="OpenGLCode":
                return None
            animation,_=animation_data(folder,name,defaults)
        else:
            animation={}
        return {"kind":"nested-utility-graph","guid":guid,"descriptor_sha256":sha256(raw).hexdigest(),
                "observed_defaults":defaults,**animation,
                **({"comparison_scope":"alpha-contour-core-and-glow-only",
                    "source_requirement":"transparent or explicitly keyed input; no automatic segmentation",
                    "unverified_components":["vendor distortion","temporal path animation","vector path reconstruction"]}
                   if name in CONTOUR_IDENTITIES else {}),
                **({"comparison_scope":"native-field-and-quality-reference",
                    "unverified_components":["vendor noise algorithm","vendor shader units","vendor antialias kernel","rounded UI endpoints"]}
                    if name in FIELD_IDENTITIES else {}),
                **({"comparison_scope":"native-bilateral-or-explicit-matte-depth-reference"}
                   if name in DEPTH_FILTER_IDENTITIES else {}),
                **({"comparison_scope":"native-local-flow-dog-reference",
                    "unverified_components":["vendor streamline integration","vendor iteration and radio units"]}
                   if name=="FDOG" else {}),
                **({"comparison_scope":"native-explicit-beam-path-or-alpha-glow-reference",
                    "unverified_components":["vendor geometry and shader units","vendor extrusion and temporal behaviour"]}
                   if name in BEAM_IDENTITIES else {}),
                **({"comparison_scope":"native-matte-composite-or-reveal-reference",
                    "unverified_components":["vendor blend enums, motion timing and shader kernel"]}
                   if name in COMPOSITE_IDENTITIES else {}),
                **({"comparison_scope":"native-bounded-source-fragment-reference",
                    "unverified_components":["vendor particle simulation, lifetime, size and count units","vendor 3D/temporal shader behaviour"]}
                   if name in PARTICLE_IDENTITIES else {}),
                **({"comparison_scope":"native-explicit-pose-or-textured-path-reference",
                    "unverified_components":["vendor path inference, texture UV placement, 3D and temporal units"]}
                   if name in PATH_EFFECT_IDENTITIES else {}),
                **({"comparison_scope":"native-perspective-plane-or-world-path-reference",
                    "unverified_components":["vendor world coordinate convention, AR detection, extrusion/depth occlusion"]}
                   if name in THREE_D_IDENTITIES else {}),
                **({"comparison_scope":"native-explicit-perspective-point-lattice",
                    "unverified_components":["vendor simulation, size/world units, texture mapping and lighting"]}
                   if name=="FormParticleUnity" else {}),
                **({"comparison_scope":"native-explicit-observed-history-reference",
                    "unverified_components":["vendor history interval, recurrence and random-colour semantics"]}
                   if name in HISTORY_IDENTITIES else {}),
                **({"comparison_scope":"native-sparkle-density-size-opacity-reference",
                    "unverified_components":["vendor particle motion, count and size units"]} if name=="Astral" else {}),
                **({"comparison_scope":"native-seeded-colour-field-on-alpha-contour",
                    "unverified_components":["vendor random colour distribution, temporal segment duration and distortion"]}
                   if name=="Beam Saber FireRandom" else {}),
                **({"comparison_scope":"native-explicit-beat-sprite-or-moving-mask-reference",
                    "unverified_components":["vendor texture selector, bubble path geometry and clock"]}
                   if name in ANIMATION_IDENTITIES else {}),
                **({"comparison_scope":"native-explicit-face-map-or-skin-matte-component",
                    "unverified_components":["vendor detection, landmarks, learned beauty model, profile tracking and parameter transfer functions"]}
                   if name in FACE_IDENTITIES else {}),
                **({"comparison_scope":"native-explicit-raster-text-relief-component",
                    "source_requirement":"explicit pre-rendered text/vector alpha plate and native geometry",
                    "unverified_components":["vendor mesh topology, materials, lighting and animation"]}
                   if name in TEXT_VOLUME_IDENTITIES else {}),
                **({"comparison_scope":"native-explicit-colour-signal-tensor-or-lut-reference",
                    "unverified_components":["vendor colour enums and tone mapping, EFG orientation encoding, LUT interpolation"]}
                   if name in COLOUR_EFFECT_IDENTITIES else {})}
    except (KeyError,OSError,ValueError,TypeError,AttributeError,IndexError):
        return None


def nested_graph(row,progress,*,install_root,canvas,source_matte=False,visual_controls=None):
    name=row["name"]
    recipe=row["nested_recipe"]
    if inspect_nested(_within(install_root,row["location"]),name)!=recipe:
        raise ValueError("Installed nested descriptor changed since catalogue audit")
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Nested comparison needs bounded canvas")
    nodes=[{"id":"a","type":"source"}]
    def add(kind,**controls):
        nodes.append({"id":"result","type":kind,"inputs":["a"],**controls})
    def optic(style,**controls):
        add("optical",optic=style,**{"optic_"+k:v for k,v in controls.items()})
    if name in HDR_CUBES:
        if visual_controls:
            raise ValueError("HDR table comparison uses the exact installed table")
        path=_relative_file(_within(_within(install_root,row["location"]),"Data"),recipe["cube"],{".cube"})
        add("pinned_lut",lut_asset={"path":str(path),"sha256":recipe["cube_sha256"]},
            lut_encoding=recipe["encoding"])
        nodes[-1]=validate_lut_node(nodes[-1])
        return {"nodes":nodes,"output":"result"}
    d=recipe["observed_defaults"]
    if name in LOTTIE_IDENTITIES:
        from .filmora_lottie_transform import animation_graph
        return animation_graph(_within(install_root,row["location"]),name,recipe,progress,canvas,visual_controls)
    if name in ANIMATION_IDENTITIES:
        from .filmora_nested_animation import texture_plan,bubble_graph
        return texture_plan(visual_controls,canvas) if name=="TextureAnimation" else bubble_graph(progress,canvas,visual_controls)
    if name in FACE_IDENTITIES:
        from .filmora_nested_faces import face_graph
        return face_graph(name,d,visual_controls)
    if name in TEXT_VOLUME_IDENTITIES:
        from .filmora_nested_text_volume import relief_graph
        return relief_graph(name,d,visual_controls)
    if name in COLOUR_EFFECT_IDENTITIES:
        from .filmora_nested_colour import colour_graph
        return colour_graph(name,d,visual_controls)
    if name in HISTORY_IDENTITIES:
        from .filmora_nested_history import history_graph
        return history_graph(name,d,canvas,visual_controls)
    if name in THREE_D_IDENTITIES:
        from .filmora_nested_3d import native_3d_graph
        return native_3d_graph(name,d,progress,canvas,visual_controls)
    if name in PATH_EFFECT_IDENTITIES:
        from .filmora_nested_paths import path_effect_graph
        return path_effect_graph(name,d,progress,canvas,visual_controls)
    if name in PARTICLE_IDENTITIES:
        from .filmora_nested_particles import particle_graph
        return particle_graph(name,d,progress,canvas,visual_controls)
    if name in COMPOSITE_IDENTITIES:
        from .filmora_nested_compositing import utility_graph
        return utility_graph(name,d,progress,canvas,visual_controls)
    if name in BEAM_IDENTITIES:
        from .filmora_nested_beams import beam_graph
        return beam_graph(name,d,progress,canvas,visual_controls)
    if name in DEPTH_FILTER_IDENTITIES:
        from .filmora_nested_depth_filters import depth_filter_graph
        return depth_filter_graph(name,d,source_matte,visual_controls)
    if name in FIELD_IDENTITIES:
        from .filmora_nested_fields import field_graph
        return field_graph(name,d,progress,canvas)
    if name=="Beam Saber FireRandom":
        from .filmora_nested_beams import random_contour_graph
        return random_contour_graph(d,progress,visual_controls)
    if name in CONTOUR_IDENTITIES:
        from ..clip_contour import append_contour, validate_contour
        # Use the same reusable alpha contour DAG as ordinary keyed clips.
        # A caller supplies the subject/text alpha; never infer a segmentation
        # result from an opaque source. Descriptor units are comparison units.
        radius=float(d["uRadius"])
        extent=float(d["uEclosion"])
        color=f'#{int(d["color"]):06x}'
        secondary=f'#{int(d.get("color1",d["color"])):06x}'
        if not 0<=radius<=64 or not 0<=extent<=100:
            raise ValueError("Installed contour controls outside native comparison bounds")
        stage={"optic":"alpha_contour","width":radius if d.get("uShowCoreLine",1) else 0,
               "spread":min(64,radius),"blur":extent/5,
               "strength":min(1,max(0,float(d.get("uAlphaEndNode",1)))),
               "palette":[color,secondary],"core_color":secondary}
        validate_contour(stage)
        nodes.append({"id":"source","type":"copy","inputs":["a"]})
        result=append_contour(nodes,stage,"beam","a")
        return {"nodes":nodes,"output":result}
    elif name=="Copy":
        add("copy")
    elif name=="Astral":
        if visual_controls:
            raise ValueError("Astral uses observed density, size and alpha defaults")
        from ..effect_graph import EffectGraph
        optic("sparkles",amount=d["alpha"]/100,size=d["size"]/100,sparkle_density=d["density"]/100,phase=progress)
        EffectGraph({"nodes":nodes,"output":"result"})
    elif name=="Bad_TVSignal":
        optic("vcr",amount=d["Amplitude"]/100,phase=progress,spread=.5)
    elif name=="Basic 3D":
        optic("plane",yaw=d["Swivel"],pitch=d["Tilt"])
    elif name=="Bloom":
        add("filter",filter_type="bloom",filter_strength=min(4,d["intensity"]),filter_radius=3)
    elif name=="ChromaKey_Mobile":
        add("chroma_key",key_color="#{:02x}{:02x}{:02x}".format(d["red"],d["green"],d["blue"]),
            tolerance=d["strength"]/100,softness=d["shadow"]/100)
    elif name=="Direction_blur":
        optic("directional",angle=d["direction"],amount=min(1,d["blur_length"]/40))
    elif name=="FDOG":
        if d["fdog_n"] != 1 or not 0 < d["fdog_sigma_e"] <= 4:
            raise ValueError("Unverified vendor FDOG iteration selector or sigma")
        add("filter",filter_type="flow_dog",filter_radius=d["fdog_sigma_e"],
            filter_dog_ratio=d["fdog_sigma_r"]/d["fdog_sigma_e"],
            filter_dog_tau=d["fdog_tau"], filter_dog_tangent_sigma=d["fdog_sigma_m"],
            filter_dog_phi=d["fdog_phi"],filter_mix=d["radio"]/100)
    elif name in ("DualKawaseBlur","Gaussian Blur"):
        radius=d["uSigma"] if name=="Gaussian Blur" else d["uOffset"]*d["uIterations"]
        add("filter",filter_type="blur",filter_radius=min(4,radius))
    elif name in ("Heart Mask","Star5 Mask"):
        optic("mask_heart" if name=="Heart Mask" else "mask_star",amount=1,softness=0,
              x=d["PositionX"]-.5,y=d["PositionY"]-.5,size=.5,scale_x=d["Width"]/100,
              scale_y=d["Height"]/100,angle=d["Rotate"])
    elif name=="Hexagona Blur":
        optic("bokeh",size=min(1,d["uRadius"]/16),amount=min(1,d["uStrength"]),phase=progress)
    elif name=="Radial Blur":
        optic("zoom_blur",amount=d["BlurWidth"])
    elif name=="RotateBlur":
        optic("radial_spin_blur",amount=min(1,d["BlurIntension"]/10),size=min(1,d["BlurRadius"]))
    elif name=="Sobel Filter":
        optic("outline",amount=1)
    elif name=="SquareBlur":
        optic("box_blur",size=min(1,d["Size"]/20),amount=d["alpha"]/100)
    elif name in ("Text Edge Light","Text Ray Light"):
        add("layer_style",style_type="outer_glow",style_color=f'#{d["Color"]:06x}',
            style_strength=d["Intensity"]/100,style_blur=d["Range"]/5,style_width=2)
    elif name=="Turbulence":
        add("spatial_warp",warp_type="turbulence",warp_amplitude=[canvas[0]*.02,canvas[1]*.02],
            warp_scale=[canvas[0]/4,canvas[1]/4],warp_phase=progress*6.283185307179586,
            warp_octaves=max(1,min(8,int(d["uComplexity"]))),warp_border="mirror")
    else:
        raise ValueError("Unknown nested utility")
    return {"nodes":nodes,"output":"result"}
