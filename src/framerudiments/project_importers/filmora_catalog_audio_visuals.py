"""Native graph-fed filter-band visual comparisons for installed presets.

No FFT claims: each band is a causal, explicitly exposed native Biquad
branch measured at the existing programme RMS capture clock.
"""
from pathlib import Path
from hashlib import sha256

from ..audio_effect_graph import AudioEffectGraph,SCHEMA,MAX_NODES,MAX_VISUAL_OUTPUTS
from ..io import parse_json
from .filmora_catalog_assets import _within,_relative_file,MAX_DESCRIPTOR

IDENTITIES={
    "Audio Visual Geometry": ("Data/Audio Visual Geometry.conf", "3879039C-008D-446C-B23C-94543DA84859"),
    "Audio Visual Halo Geometry": ("Data/Audio Visual Halo Geometry.conf", "9D4748EF-0C68-4472-9A6A-C81AABA35000"),
    "Audio Visual Halo Spectrum": ("Data/Audio Visual Halo Spectrum.conf", "41A13063-B92B-4965-8CD6-6FD432512FFD"),
    "Audio Visualization 01": ("Data/Audio Visualization 01.conf", "C89548EA-F0A1-492F-B3EB-D8A616C94F4C"),
    "Audio Visualization 02": ("Data/Audio Visualization 02.conf", "D309986B-C166-4E56-A8DA-D43976E1ED9C"),
    "Audio Visualization 03": ("Data/Audio Visualization 03.conf", "690EEA2F-F4A0-447E-9C16-D28DFE295764"),
    "Audio Visualization 04": ("Data/Audio Visualization 04.conf", "2B8FF2E0-CA93-4760-9207-931205487DDF"),
    "Audio Visualization 05": ("Data/Audio Visualization 05.conf", "4F547895-6ECB-4DD8-B3D5-30E0E7BA42F6"),
    "Audio Visualization 06": ("Data/Audio Visualization 06.conf", "6158DE2A-7715-4127-B731-B7B0AF006F52"),
    "Audio Visualization 07": ("Data/Audio Visualization 07.conf", "13BF6A6C-54B2-4F17-B95B-2382967CC431"),
    "Audio Visualization 08": ("Data/Audio Visualization 08.conf", "630228AF-D900-4D89-AC41-01FF57F0A0ED"),
    "Audio Visualization 09": ("Data/Audio Visualization 09.conf", "ED135916-953D-493B-8759-7930C262AA54"),
    "Audio Visualization 10": ("Data/Audio Visualization 10.conf", "4C54A682-B67A-4469-A282-F23B13B3389A"),
    "Audio Visualization 11": ("Data/Audio Visualization 11.conf", "4014114D-3768-4F9E-BF80-A9055E623230"),
    "Audio Visualization 12": ("Data/Audio Visualization 12.conf", "94CE6649-AE47-4F52-8B83-7C56435D49FA"),
    "Audio Visualization 13": ("Data/Audio Visualization 13.conf", "FA96DA80-2B59-46C1-A64A-B8BF579547F6"),
    "Audio Visualization 14": ("Data/Audio Visualization 14.conf", "80245935-DBAE-4B1C-A09A-33B7AF1ADBD2"),
    "Audio Visualization 15": ("Data/Audio Visualization 15.conf", "8E16FFBC-D0CA-4CC7-80F3-692E4BC3C4AA"),
    "Audio Visualization 16": ("Data/Audio Visualization 16.conf", "EC69E21C-433F-4C8C-8793-A4ED07F77D8E"),
    "Audio Visualization 17": ("Data/Audio Visualization 17.conf", "2B261867-83B9-4559-B62E-BB5FEE211C7B"),
    "Audio Visualization 18": ("Data/Audio Visualization 18.conf", "3987E94C-E377-45FA-A37D-C6A4047CCB57"),
    "Audio Visualization 19": ("Data/Audio Visualization 19.conf", "EE49CC7D-0905-41A7-917B-AC4AE4F931AA"),
    "Audio Visualization 20": ("Data/Audio Visualization 20.conf", "2A5B8AAF-894F-453A-B0DA-BF781560792E"),
    "Audio Visualization 21": ("Data/Audio Visualization 21.conf", "C77E1AF1-B530-44FC-8F67-E573650F07A5"),
    "Audio Visualization 22": ("Data/Audio Visualization 22.conf", "C00B6DF8-2BBA-4BE9-8D5D-2F2D3E0EB3AA"),
    "Audio Visualization 23": ("Data/Audio Visualization 23.conf", "A8F299FF-B9C4-4340-A47C-E17F9C5FC178"),
    "Audio Visualization 24": ("Data/Audio Visualization 24.conf", "29277F28-A45F-44FA-8823-125806F349E4"),
    "Audio Visualization 25": ("Data/Audio Visualization 25.conf", "08F745E2-8C84-425F-A456-500CFF1C2F84"),
    "Audio Visualization 27": ("Data/Audio Visualization 27.conf", "842E6F6C-E7C6-415D-8C8B-8B2606FD77F2"),
    "Audio Visualization 28": ("Data/Audio Visualization 28.conf", "37876500-5B21-461F-9828-D7E770EDC09F"),
    "Audio Visualization 30": ("Data/Audio Visualization 30.conf", "18F6AB41-C336-4843-A89F-313749F1D93E"),
    "Audio Visualizer Color1": ("Data/Audio Visualizer Color1.conf", "C5E862E3-C8A0-4677-A5E7-AF66BDEAED6A"),
    "Audio Visualizer Color10": ("Data/Audio Visualizer Color10.conf", "8FC75F27-39C6-4767-B1E9-E08826A36CEF"),
    "Audio Visualizer Color2": ("Data/Audio Visualizer Color2.conf", "F56989E1-FA99-44D3-9244-9FB2457737C7"),
    "Audio Visualizer Color7": ("Data/Audio Visualizer Color7.conf", "B997F510-B417-4C50-972B-6B628D015CF8"),
}


EXPLICIT_GEOMETRY_IDENTITIES={
    "Audio Visualization 26":("Data/Audio Visualization 26.conf","1F394AF9-7E87-4A84-B200-BFB04EB8FFBE"),
    "Audio Visualization 29":("Data/Audio Visualization 29.conf","388D5958-5F28-40FD-B6F3-2A71F13FA79C"),
    "Audio Visualizer Color3":("Data/Audio Visualizer Color3.conf","E8AF9819-E4EA-4A36-8C44-1D82EF0FD94C"),
}

SUBJECT_IDENTITIES = {'Audio Visualization Human Segment Curve 3d': ('Data/Audio Visualization Human Segment Curve 3d.conf', 'DF473B1F-DF93-4629-85A2-834F968266FE'), 'Audio Visualization Human Segment Halo 2d': ('Data/Audio Visualization Human Segment Halo 2d.conf', '2275DC1A-064F-4243-87A6-104F9334AE7A'), 'Audio Visualization Human Segment Halo 3d': ('Data/Audio Visualization Human Segment Halo 3d.conf', '4A9F80AF-14BA-4361-B435-D801CBA6BA45'), 'Audio Visualization Human Segment Pub Style': ('Data/Audio Visualization Human Segment Pub Style.conf', 'F740C183-1F8E-4EAC-AFFF-D96D284593B8'), 'Audio Visualization Human Segment Spectrum 3d': ('Data/Audio Visualization Human Segment Spectrum 3d.conf', '9B9C573E-3838-4171-8AC4-27CDD5895352'), 'Audio Visualization Mask Spectrum': ('Data/Audio Visualization Mask Spectrum.conf', '423CF875-9C59-4FBD-8BA2-83A305AF0228')}

def inspect_audio_visual(folder,name):
    try:
        rel,guid=(IDENTITIES | SUBJECT_IDENTITIES | EXPLICIT_GEOMETRY_IDENTITIES)[name]
        rel=Path(rel)
        path=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc.get("GUID","").casefold()!=guid.casefold():
            return None
        d={p["NAME"]:p["DEFAULT"] for p in doc["PARAMS"] if isinstance(p,dict) and "DEFAULT" in p}
        # The installed geometry count fields distinguish the native comparison
        # families. Unknown enum meanings are not evidence of exact output.
        if name in EXPLICIT_GEOMETRY_IDENTITIES:
            layout,count="explicit-geometry",None
        elif name in SUBJECT_IDENTITIES:
            layout,count="subject-contour",d.get("step_num",8)
        elif "step_num" in d:
            layout,count="radial",d["step_num"]
        elif "radius" in d:
            choices={0:("radial-dots","point_count"),1:("ring","ECG_count"),2:("ring","pulse_count")}
            layout,key=choices[d["geometry_type"]]
            count=d[key]
        else:
            choices={0:("bars","spectrum_count"),1:("dots","point_count"),2:("line","line_count"),
                     3:("line","pulse_count"),4:("dots","circle_column_count"),5:("bars","rectangle_column_count")}
            layout,key=choices[d["geometry_type"]]
            count=d[key]
        if layout!="explicit-geometry" and (type(count) is not int or not 1<=count<=1024):
            return None
        return {"kind":"audio-visual-band-comparison","guid":guid,"descriptor_sha256":sha256(raw).hexdigest(),
                "layout":layout,"requested_band_count":count,
                **({"comparison_scope":"explicit-native-geometry", "source_requirement":"explicit layout and display count"}
                   if name in EXPLICIT_GEOMETRY_IDENTITIES else {}),
                **({"comparison_scope":"2d-matte-contour-bands",
                    "authored_count": "step_num" in d, "source_requirement":"explicit foreground matte"}
                   if name in SUBJECT_IDENTITIES else {}),"defaults":{k:d[k] for k in (
                    "frequency_min","frequency_max","audio_min","audio_max","audio_frequency_min","audio_frequency_max",
                    "alpha","intensity","single_color","color","use_gradient_color","gradient_color",
                    "position_x","position_y","scale_x","scale_y","rotate_z","stroke_width","width","radius",
                    "direction","audio_mirror","scale","offset_x","offset_y","gap_degree","inclination_degree_x",
                    "inclination_degree_z","compress_ratio","audio_type","dark_enabled","color1","color2") if k in d}}
    except (KeyError,OSError,ValueError,TypeError,AttributeError):
        return None


def visual_plan(row,*,install_root,rate,channels,canvas,source_matte=False,visual_controls=None):
    recipe=row["audio_visual_recipe"]
    if inspect_audio_visual(_within(install_root,row["location"]),row["name"])!=recipe:
        raise ValueError("Installed audio visual descriptor changed since catalogue audit")
    if type(rate) is not int or not 8000<=rate<=192000 or type(channels) is not int or channels not in (1,2):
        raise ValueError("Band comparison requires bounded rate and mono/stereo channels")
    if not isinstance(canvas,(tuple,list)) or len(canvas)!=2 or any(type(x) is not int or not 32<=x<=7680 for x in canvas):
        raise ValueError("Band comparison requires bounded canvas")
    if recipe["layout"]=="explicit-geometry":
        controls={} if visual_controls is None else visual_controls
        if not isinstance(controls,dict) or set(controls)-{"layout","display_count","line_width_px"}:
            raise ValueError("Unknown explicit audio geometry control")
        layout,count=controls.get("layout"),controls.get("display_count")
        if layout not in ("bars","dots","line","radial","ring","radial-dots") or type(count) is not int or not 2<=count<=256:
            raise ValueError("Explicit layout and display_count required for this installed audio descriptor")
        # Geometry/count are supplied by the author; never silently infer them
        # from a missing or undocumented vendor selector.
        recipe={**recipe,"layout":layout,"requested_band_count":count}
        explicit=True
    else:
        if visual_controls is not None:
            raise ValueError("Existing audio reference uses observed descriptor controls")
        explicit=False
    subject=recipe["layout"]=="subject-contour"
    if subject and not source_matte:
        raise ValueError("Explicit source matte required for subject contour audio visual")
    d=recipe["defaults"]
    lo=max(20.,float(d["frequency_min"]))
    hi=min(rate*.45,float(d["frequency_max"]))
    low_fraction=float(d.get("audio_frequency_min",0))
    high_fraction=float(d.get("audio_frequency_max",1))
    if not (0<=low_fraction<high_fraction<=1):
        raise ValueError("Invalid installed normalized frequency range")
    low,high=lo+(hi-lo)*low_fraction,lo+(hi-lo)*high_fraction
    if not 20<=low<high:
        raise ValueError("Band comparison frequency range outside native bounds")
    # Allow one audible passthrough and the current native visual-port budget.
    count=min(recipe["requested_band_count"],MAX_VISUAL_OUTPUTS,MAX_NODES-1,8 if subject else MAX_VISUAL_OUTPUTS)
    if count<1:
        raise ValueError("Invalid graph band count")
    nodes=[{"id":"audible","type":"copy","inputs":["input"]}]
    port_ids=[]
    ports=[]
    bands=[]
    step=(high-low)/count
    for j in range(count):
        f0,f1=low+j*step,low+(j+1)*step
        centre=(f0+f1)/2
        uid=f"filmora-band-{j:02}"
        nodes.append({"id":uid,"type":"bandpass","inputs":["input"],"frequency_hz":round(centre,3),
                      "q":round(min(20.,max(.1,centre/step)),4)})
        port_ids.append(uid)
        ports.append({"name":uid,"motion":{"kind":"audio-graph","scope":"master","node":uid},"axis":"rms"})
        bands.append({"port":uid,"low_hz":f0,"high_hz":f1,"centre_hz":centre})
    audio={"schema":SCHEMA,"nodes":nodes,"output":"audible","visual_outputs":port_ids}
    AudioEffectGraph(audio,channels,rate=rate,master=True)
    base_color=f'#{int(d.get("color",16777215)):06x}'
    colours=[base_color]
    display_count=min(256,recipe["requested_band_count"])
    if d.get("use_gradient_color") and not d.get("single_color"):
        # Palette comparison from actual local stop colours, not a claimed
        # reproduction of the vendor's gradient interpolation.
        try:
            raw=d["gradient_color"].split(",")
            n=int(raw[0])
            pairs=",".join(raw[1:]).split(";")
            if n==len(pairs) and 1<=n<=32:
                stops=[(int(pair.split(",")[1]),int(pair.split(",")[0])) for pair in pairs]
                if any(not 0<=p<=100 or not 0<=v<=0xffffff for p,v in stops):
                    raise ValueError("Installed gradient stop outside bounds")
                if any(b[0]<a[0] for a,b in zip(stops,stops[1:])):
                    raise ValueError("Installed gradient stops must be ordered")
                colours=[]
                for j in range(display_count):
                    position=100*j/max(1,display_count-1)
                    left=next((v for v in reversed(stops) if v[0]<=position),stops[0])
                    right=next((v for v in stops if v[0]>=position),stops[-1])
                    f=0 if left[0]==right[0] else (position-left[0])/(right[0]-left[0])
                    rgb=[round(((left[1]>>shift)&255)*(1-f)+((right[1]>>shift)&255)*f) for shift in (16,8,0)]
                    colours.append("#"+"".join(f"{v:02x}" for v in rgb))
        except (KeyError,ValueError,TypeError):
            raise ValueError("Invalid installed gradient palette") from None
    if subject:
        from .filmora_subject_audio_graph import subject_contour_graph
        return subject_contour_graph(recipe,audio,bands,colours,canvas)
    w,h=canvas
    # Keep the original described positions/scales bounded within the target.
    sx=min(1.,max(.25,float(d.get("scale_x",d.get("scale",1)))))
    sy=min(1.,max(.25,float(d.get("scale_y",d.get("scale",1)))))
    bw,bh=max(32,round(w*sx)),max(32,round(h*sy))
    cx,cy=w*float(d.get("position_x",50))/100,h*float(d.get("position_y",50))/100
    left=max(0,min(w-bw,round(cx-bw/2)))
    top=max(0,min(h-bh,round(cy-bh/2)))
    width=d.get("stroke_width",2)
    if explicit:
        # Width <1 is an explicitly labeled native fraction of minimum
        # canvas dimension; the author can choose exact native pixels.
        width=d.get("width",2)
        width=controls.get("line_width_px",max(1,round(width*min(canvas))) if 0<width<1 else round(width))
        if type(width) is not int or not 1<=width<=24:
            raise ValueError("Explicit native line width must be 1..24 pixels")
    layer={"id":"filmora-audio-visual","type":"rudiment","renderer":"graph-band-display",
           "bounds":[left,top,left+bw,top+bh],"motion":{"kind":"audio-graph-bands","ports":ports},
           "opacity":float(d.get("alpha",100))/100,
           "style":{"layout":recipe["layout"],"colours":colours,"padding":2,
                    "intensity":float(d.get("intensity",1)),"display_count":display_count,"minimum":float(d["audio_min"]),
                    "maximum":float(d["audio_max"]),"line_width":min(24,max(1,round(width)))}}
    return {"kind":"native-audio-graph-band-visual","audio_effect_graph":audio,"rudiment_layer":layer,
            "band_layout":bands,"requested_band_count":recipe["requested_band_count"],
            "rendered_band_count":count,"display_element_count":display_count,"analysis":"causal approximate Biquad filter bands; not FFT",
            "output_parity":"unverified",
            **({"comparison_scope":"explicit native geometry; vendor projection, compression and dark mode unverified"} if explicit else {})}
