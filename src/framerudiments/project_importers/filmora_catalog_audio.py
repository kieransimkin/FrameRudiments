"""Independent installed audio-preset comparisons using the native audio DAG."""
from fractions import Fraction

from ..audio_effect_graph import AudioEffectGraph,SCHEMA
from ..keyframes import exact_rational

# Physical delays and reverberation describe space, so milliseconds remain
# useful even when musical tempo is known. These are independent native
# approximations, not vendor-authored plugin controls or impulse responses.
ROOMS={
    "audio_cave":((47,113,227),"2/3",2400),
    "audio_church":((61,137,263),"3/4",4500),
    "audio_concert_reverb":((29,79,173),"3/5",6800),
    "audio_corridor":((19,47,113),"3/5",3500),
    "audio_desert":((43,97,181),"1/6",4200),
    "audio_forest":((23,67,131),"1/4",5800),
    "audio_music_hall_reverb":((37,91,197),"7/10",7500),
    "audio_reverb_classroom":((13,31,71),"1/3",4600),
    "audio_roadside":((31,73,137),"1/5",5000),
    "reverb_big_room":((31,83,163),"3/5",6300),
    "reverb_lobby":((23,59,127),"1/2",5500),
    "reverb_small_room":((7,19,43),"1/4",6000),
    "under_glacier":((59,151,277),"3/5",950),
    "variation_bathroom":((11,29,61),"2/5",3600),
    "variation_meditation":((53,127,251),"7/10",5000),
    "surround_echo":((101,173,293),"2/5",5600),
}
# Local tonal comparisons for named voice/environment filters. They do not
# claim to perform source separation, learned speech enhancement or denoising.
TONAL={
    "audio_enhancer":(("highpass",90,0),("peaking_eq",2300,3),("high_shelf",4300,2)),
    "audio_phonograph":(("highpass",300,0),("lowpass",3400,0),("peaking_eq",1400,4)),
    "audio_vinyl":(("highpass",65,0),("lowpass",7800,0),("peaking_eq",1200,2)),
    "dewind":(("highpass",160,0),),
    "hiss_denoise":(("lowpass",5200,0),),
    "variation_clear_voice":(("highpass",110,0),("peaking_eq",2100,4),("high_shelf",4800,2)),
    "variation_high_resolution_voice":(("highpass",65,0),("high_shelf",5500,4)),
    "variation_voice_enhance":(("highpass",100,0),("peaking_eq",1850,3)),
    "variation_voice_enhance3":(("highpass",130,0),("peaking_eq",2850,4),("low_shelf",250,-2)),
}
# Explicit creative pitch choices. The local generic pitchshifter descriptor
# exposes -12..12 semitones with zero neutral; its independent demo is +4.
# Fixed voice type IDs do not provide a semitone, so these are native choices.
PITCH={
    "audio_deep":(-5,220,-3),"audio_evil":(-7,180,-4),"audio_helium":(8,320,4),
    "voice_change_child":(5,300,2),"voice_change_chipmunk":(10,420,4),
    "voice_change_husky":(-3,170,-2),"voice_change_man":(-4,200,-2),"voice_change_woman":(4,250,3),
    "pitchshifter":(4,0,0),
}
SPECIAL={
    "audio_circular","audio_rotating","audio_surround360","audio_electrical","audio_trembling",
    "chorus","stereo_haas","variation_wide_voice","variation_magnetic","voice_change_robot",
    "voice_change_robot2","voice_change_transformers","voice_change_water","expander","limiter",
    "change_channel","fade","click_removal","speech_enhance","speech_enhance_v2",
    "reverb_denoise","audio_rain","audio_wind","audio_ducking",
}
AUDIO_COMPARISONS=set(ROOMS)|set(TONAL)|set(PITCH)|SPECIAL
STEREO_ONLY={"audio_circular","audio_rotating","audio_surround360","stereo_haas","variation_wide_voice","change_channel"}


def audio_comparison_graph(name,rate,channels=2,*,bpm=None,start_beat=0,duration_beats=None,duration_seconds=None):
    if name not in AUDIO_COMPARISONS:
        raise ValueError("Unknown installed audio comparison")
    if type(rate) is not int or not 8000<=rate<=192000 or channels not in (1,2):
        raise ValueError("Native audio comparisons require a valid sample rate and mono/stereo channels")
    if name in STEREO_ONLY and channels!=2:
        raise ValueError("This native comparison requires stereo input")
    if duration_beats is not None and (bpm is None or duration_seconds is not None):
        raise ValueError("Audio beat duration requires explicit BPM and no seconds override")
    nodes=[]
    spec={"schema":SCHEMA,"nodes":nodes}
    if bpm is not None:
        tempo=exact_rational(bpm,"audio comparison BPM")
        if not 1<=tempo<=1000:
            raise ValueError("Invalid comparison BPM")
        spec["beat_clock"]={"bpm":str(tempo),"zero_sample":0}
    def add(kind,*inputs,**controls):
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":list(inputs),**controls})
        return uid

    def sec(value):
        return {"seconds":str(Fraction(value))}
    def period(beats,seconds):
        return {"beats":str(Fraction(beats))} if bpm is not None else sec(seconds)
    def eq(source,kind,freq,db=0):
        # Keep tonal recipes within Nyquist at alternate valid sample rates.
        freq=min(freq,rate*2//5)
        return add(kind,source,frequency_hz=freq,**({"gain_db":db} if kind in ("peaking_eq","high_shelf","low_shelf") else {}))
    def blend(a,b,mix):
        return add("crossfade",a,b,mix=mix)
    def mod(source,mode,cyc,depth):
        return add("modulation",source,mode=mode,period=cyc,depth=depth)
    def md(source,ms,depth,cyc,feedback="0"):
        return add("modulated_delay",source,duration=sec(Fraction(ms,1000)),depth=sec(Fraction(depth,1000)),
                   period=cyc,feedback=feedback,stereo_phase=channels==2)

    x="input"
    if name in ROOMS:
        times,feedback,frequency=ROOMS[name]
        wet=eq(x,"lowpass",frequency)
        parts=[add("gain",x,gain="7/10")]
        for t in times:
            tap=add("delay",wet,duration=sec(Fraction(t,1000)),feedback=feedback)
            parts.append(add("gain",tap,gain="1/10"))
        x=parts[0]
        for branch in parts[1:]:
            x=add("sum",x,branch)
    elif name in TONAL:
        for kind,freq,db in TONAL[name]:
            x=eq(x,kind,freq,db)
    elif name in ("audio_circular","audio_rotating","audio_surround360"):
        setting={"audio_circular":("2","1"),"audio_rotating":("1","1/2"),"audio_surround360":("4","2")}[name]
        x=mod(x,"pan",period(*setting),"9/10")
    elif name in PITCH:
        semitone,frequency,db=PITCH[name]
        x=add("pitch_shift",x,semitones=semitone,window=sec("1/20"))
        if frequency:
            x=eq(x,"low_shelf",frequency,db)
        if name=="audio_evil":
            x=blend(x,add("delay",x,duration=sec("1/35"),feedback="1/3"),"1/4")
        elif name=="voice_change_husky":
            x=eq(x,"lowpass",4500)
    elif name=="click_removal":
        x=add("declick",x,detection_multiplier=8,window_samples=10)
    elif name in ("speech_enhance","speech_enhance_v2"):
        x=eq(x,"highpass",90 if name=="speech_enhance" else 125)
        x=eq(x,"peaking_eq",2200 if name=="speech_enhance" else 3000,3)
        x=add("expander",x,threshold_db=-42,ratio=2)
        x=add("compressor",x,threshold_db=-20,ratio=3)
        x=add("limiter",x,threshold_db=-1)
    elif name=="reverb_denoise":
        # Independent late low-level tail attenuation, not blind neural
        # dereverberation. Keep the processor and evidence labelled.
        x=add("expander",x,threshold_db=-35,ratio=3,release=sec("1/10"))
    elif name in ("audio_rain","audio_wind"):
        x=eq(x,"highpass",100 if name=="audio_rain" else 220)
        x=eq(x,"lowpass",4800 if name=="audio_rain" else 6800)
        x=add("expander",x,threshold_db=-38,ratio=2)
    elif name=="audio_ducking":
        # Two explicit master graph ports. The detector can alternatively be
        # any other upstream graph node; neither signal is mixed implicitly.
        spec["inputs"]=["clip:programme","clip:detector"]
        x=add("sidechain_duck","clip:programme","clip:detector",threshold_db=-30,depth="1/2",
              attack=period("1/16","1/50"),release=period("1/2","1/4"))
        x=add("sum",x,"clip:detector")
    elif name=="audio_electrical":
        x=mod(x,"ring",sec("1/50"),"1/2")
        x=eq(x,"bandpass",2200)
    elif name=="audio_trembling":
        x=mod(x,"tremolo",period("1/2","1/4"),"4/5")
    elif name=="chorus":
        wet=md(x,18,5,period("2","1"))
        x=blend(x,wet,"2/5")
    elif name in ("stereo_haas","variation_wide_voice"):
        x=add("delay",x,duration=sec("1/100" if name=="variation_wide_voice" else "1/50"),feedback=0,channel="right")
    elif name=="variation_magnetic":
        wet=md(x,12,3,period("1","1/2"),"1/5")
        x=eq(blend(x,wet,"1/3"),"lowpass",5200)
    elif name in ("voice_change_robot","voice_change_robot2","voice_change_transformers"):
        setting={"voice_change_robot":("1/35","4/5"),"voice_change_robot2":("1/70","1"),
                 "voice_change_transformers":("1/25","3/5")}[name]
        x=mod(x,"ring",sec(setting[0]),setting[1])
        if name=="voice_change_transformers":
            x=eq(x,"low_shelf",240,5)
            x=blend(x,md(x,14,3,period("1/2","1/4"),"2/5"),"2/5")
        else:
            x=eq(x,"bandpass",1400 if name=="voice_change_robot" else 2200)
    elif name=="voice_change_water":
        x=eq(x,"lowpass",1700)
        x=blend(x,md(x,22,13,period("1","1/2"),"1/4"),"3/5")
    elif name=="expander":
        x=add("expander",x,threshold_db=-32,ratio=3)
    elif name=="limiter":
        x=add("limiter",x,threshold_db=-1,ratio=20)
    elif name=="change_channel":
        x=add("channel_map",x,mode="swap")
    elif name=="fade":
        if bpm is not None and duration_seconds is None:
            start=exact_rational(start_beat,"audio animation start beat")
            length=exact_rational(duration_beats if duration_beats is not None else 2,"audio fade duration")
            clock="beats"
        else:
            start=Fraction(0)
            length=exact_rational(duration_seconds if duration_seconds is not None else 1,"audio fade duration")
            clock="clip"
        if not 0<=start or not 0<length<=3600:
            raise ValueError("Invalid audio fade time")
        x=add("gain",x,gain=1,animation={"clock":clock,"keys":[
            {"time":str(start),"value":"0","ease":"smoothstep"},{"time":str(start+length),"value":"1"}]})
    spec["output"]=x
    AudioEffectGraph(spec,channels,rate=rate,master=bool(spec.get("inputs")))
    return spec
