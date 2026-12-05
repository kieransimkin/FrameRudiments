"""Required real GPU, exact compositor and encoded 60fps water/rain checks."""
import json
import os
import subprocess

import numpy as np
import pytest

from framerudiments import HydroWeatherRenderer,Project,Compositor,render
from framerudiments.demo import create_demo
from framerudiments.io import sha256
from PIL import Image


@pytest.mark.parametrize("kind,method",[("water","gerstner"),("water","fft"),("rain","streaks")])
def test_native_surface_motion_seek_fractional_clock_and_cleanup(kind,method):
    material = HydroWeatherRenderer((320,180),kind,method=method)
    try:
        first = material.render(1.25)
        assert first.mode == "RGBA" and first.size == (320,180)
        assert first.getchannel("A").getextrema()[1] > 0
        assert material.render(1.25+1/60).tobytes() != first.tobytes()
        material.render(20)
        assert material.render(1.25).tobytes() == first.tobytes()
        assert material.render(1.25,amount=0).getbbox() is None
        assert material.render(1.25,drive=.1).tobytes() != first.tobytes()
        assert material.frame_report["hydro_source_seconds"] == 1.25
        assert material.evidence["renderer"]
    finally:
        material.close()
    material.close()
    assert material.resources == [] and material.evidence["cleanup_verified"]
    with pytest.raises(RuntimeError,match="closed"):
        material.render(1)


@pytest.mark.parametrize("kind",["water","rain"])
def test_native_4k_has_real_motion_and_no_raster_enlargement(kind):
    material = HydroWeatherRenderer((3840,2160),kind)
    try:
        first = material.render(.5)
        assert first.size == material.evidence["native_canvas"] == (3840,2160)
        assert first.tobytes() != material.render(.5+1/60).tobytes()
        assert first.tobytes() == material.render(.5).tobytes()
        assert np.isfinite(np.asarray(first)).all()
    finally:
        material.close()


def test_rain_streaks_follow_downward_velocity_instead_of_horizontal_rows():
    material=HydroWeatherRenderer((480,270),"rain",wind=0,shutter_seconds=1/30,density=1)
    try:
        alpha=np.asarray(material.render(.27).getchannel("A"),dtype="f4")/255
        vertical=(alpha[:-1]*alpha[1:]).sum()
        horizontal=(alpha[:,:-1]*alpha[:,1:]).sum()
        assert vertical>horizontal*1.4
    finally:
        material.close()


def test_blue_backplate_detail_and_transmission_survive_composition(tmp_path):
    plate=tmp_path/"blue.png"
    Image.new("RGB",(320,180),(3,29,73)).save(plate)
    environment=dict(path=str(plate),sha256=sha256(plate))
    material=HydroWeatherRenderer((320,180),"water",environment=environment,
                                  water_colour="#052d57",sky_colour="#061b32",
                                  sun_colour=[0,0,0],transmission=.7,reference_detail=1,fog_density=0)
    try:
        image=material.render(.5)
        values=np.asarray(image)[130:170,60:260]
        assert values[...,3].mean()<240
        rgb=values[...,:3].mean(axis=(0,1))
        assert rgb[2]>rgb[1]*1.5 and rgb[1]>rgb[0]*1.5
        assert environment['sha256'] in [x['sha256'] for x in material.inputs]
    finally:
        material.close()


def hydro_project(tmp_path):
    path = create_demo(tmp_path/"hydro",font=os.environ["FRAMERUDIMENTS_TEST_FONT"])
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(width=320,height=180,render_quality={"enabled":False},identity=[])
    data.pop("captions",None)
    data["background"] = {"colour":"#152b40"}
    data["audio"]["end_sample"] = 24000
    data["audio"]["fade_seconds"] = 0
    data["layers"] = [
        dict(id="ocean",type="material",kind="water",method="fft",bounds=[0,0,320,180],
             drive={"keys":[{"time":0,"value":.25},{"time":.5,"value":1}]}),
        dict(id="rain",type="material",kind="rain",bounds=[0,0,320,180],opacity=.6),
    ]
    path.write_text(json.dumps(data),encoding="utf-8")
    return path


def test_compositor_two_contexts_source_drive_cache_and_reopen(tmp_path):
    path = hydro_project(tmp_path)
    project = Project.load(path)
    cached, reference = Compositor(project),Compositor(project,layer_cache=False)
    try:
        expected,_ = reference.frame(15,apply_quality=False)
        result,context = cached.frame(15,apply_quality=False)
        assert context.source_seconds == .25
        assert result.tobytes() == expected.tobytes()
        reports = cached.frame_reports()
        assert reports["ocean"]["drive"] == .625
        assert reports["rain"]["kind"] == "rain"
        cached.close()
        assert reference.frame(15,apply_quality=False)[0].tobytes() == expected.tobytes()
        inputs = list(project.inputs)
        with_compositor = Compositor(project)
        try:
            assert with_compositor.frame(15,apply_quality=False)[0].tobytes() == expected.tobytes()
        finally:
            with_compositor.close()
        # Source pins remain stable; this also exercises preparation after reopening.
        assert project.inputs == inputs
    finally:
        cached.close()
        reference.close()


def test_encoded_hydro_has_thirty_distinct_sixty_fps_frames(tmp_path):
    path = hydro_project(tmp_path)
    ffmpeg = os.environ["FRAMERUDIMENTS_FFMPEG"]
    output = tmp_path/"encoded"
    render(Project.load(path),output,ffmpeg=ffmpeg,preset="veryfast",crf=16)
    raw = subprocess.run([ffmpeg,"-v","error","-i",str(output/"video.mp4"),
                          "-map","0:v:0","-f","rawvideo","-pix_fmt","rgb24","-"],
                         capture_output=True,check=True).stdout
    frame_size = 320*180*3
    assert len(raw) == 30*frame_size
    frames = [raw[i:i+frame_size] for i in range(0,len(raw),frame_size)]
    assert len(set(frames)) == 30
