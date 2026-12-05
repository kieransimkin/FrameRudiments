"""Actual 60fps water/rain gallery through the native compositor and encoder."""
import argparse
import json
from pathlib import Path
import time

from framerudiments import Project,Compositor,render,HydroWeatherRenderer
from framerudiments.demo import create_demo
from framerudiments.io import write_json


def create_hydro_demo(output,font):
    path=create_demo(output,font,width=960,height=540)
    data=json.loads(path.read_text(encoding="utf-8"))
    data.update(fps=60,render_quality={"enabled":False},layers=[],identity=[],
                title="Water and rain methods",background={"colour":"#142332"})
    for key in ("captions","lyrics","canonical_lyrics","cues"):
        data.pop(key,None)
    for aid,method,bounds in (("gerstner","gerstner",[0,0,480,270]),
                              ("fft","fft",[480,0,960,270]),
                              ("storm","fft",[480,270,960,540])):
        data["layers"].append(dict(id=aid,type="material",kind="water",method=method,bounds=bounds,
                                    drive={"keys":[{"time":0,"value":.35},{"time":2,"value":1},
                                                   {"time":4,"value":.45}]},
                                    style=dict(seed=17,amplitude=.8,horizon=.22)))
    data["layers"].append(dict(id="rain",type="material",kind="rain",bounds=[0,270,480,540],
                                style=dict(seed=17,shutter_seconds=1/120,density=.9)))
    data["layers"].append(dict(id="storm-rain",type="material",kind="rain",bounds=[480,270,960,540],
                                opacity=.7,style=dict(seed=17,wind=3,density=.9)))
    data["layers"].append(dict(id="storm-fog",type="material",kind="fog",bounds=[480,270,960,540],
                                opacity=.14,style=dict(seed=17,viewport=[480,270],count=64)))
    for text,box in (("GERSTNER / directed swell",[16,8,465,52]),
                     ("FFT / wind spectrum",[496,8,945,52]),
                     ("RAIN / exposure and depth",[16,278,465,322]),
                     ("WATER + RAIN + FOG",[496,278,945,322])):
        data["identity"].append(dict(text=text,style=dict(box=box,font_size=23,min_font_size=18,
                                                         colour="#f5f1e8",panel="#0a1320cc")))
    data["notes"]="Original synthetic oscillator. Authored drive envelope; no inferred music, song or lyric evidence."
    write_json(path,data)
    return path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--font",type=Path,required=True)
    parser.add_argument("--ffmpeg",required=True)
    args=parser.parse_args()
    path=create_hydro_demo(args.output/"inputs",args.font)
    project=Project.load(path)
    compositor=Compositor(project)
    start=time.monotonic()
    try:
        for frame in range(12):
            compositor.frame(frame)
        estimate=(time.monotonic()-start)/12*project.frame_count
        if estimate>900:
            raise RuntimeError("Estimate exceeds 15 minutes; use the owned scheduler route")
        write_json(args.output/"ownership.json",dict(estimated_seconds=estimate,owner="active caller",
                                                   frames=project.frame_count,fps=60))
        compositor.frame(75)[0].save(args.output/"water-weather.png")
        write_json(args.output/"layer-evidence.json",compositor.evidence())
    finally:
        compositor.close()
    render(project,args.output/"render",ffmpeg=args.ffmpeg,preset="veryfast",crf=18)
    native=HydroWeatherRenderer((3840,2160),"water",method="fft",seed=17,amplitude=.8)
    try:
        native.render(1.25).save(args.output/"water-weather-4k.png")
        write_json(args.output/"native-4k-evidence.json",native.evidence)
    finally:
        native.close()


if __name__=="__main__":
    main()
