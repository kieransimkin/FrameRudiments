import importlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, viewport
from framerudiments.raster_swept_detail import partition_swept_plan, plan_swept_depths, upscale_swept_2x

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/christmas-tat-continuous-pan"


@pytest.fixture
def example(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    return importlib.import_module("swept_extension")


def test_4x_widening_keeps_deeper_atlas_at_every_shutter_pose(example):
    config = json.loads((EXAMPLE / "zoom-out-4x.json").read_text())
    flight = example.ZoomOutFlight(config)
    project = flight.project(config)
    poses = example.shutter_poses(project, flight)
    anchors = example.planned_anchors(flight.depths())
    plan = plan_swept_depths(poses, anchors)
    assert project["frame_count"] == 1366
    assert flight.at(flight.start)[1] == 4 * flight.at(flight.end)[1]
    assert plan.anchor_zoom == 2048
    assert plan.stages == (4096,8192,16384,32768)
    assert plan.output_depths == (8192,16384,32768)
    assert all(plan.bounds.contains(viewport(*pose)) for pose in poses)
    assert plan.bounds.height > 3.9 / flight.peak
    assert plan.bounds.height < 4.1 / flight.peak
    # The deepest texture still contributes at the endpoint and is not
    # dropped merely because camera zoom is below half its nominal zoom.
    assert 0 < (flight.at(flight.end)[1]/plan.output_depths[-1])**2 < .1


def test_moving_center_and_zoom_can_be_overridden(example):
    config = json.loads((EXAMPLE / "zoom-out-4x.json").read_text())
    config["zoom_out"] = 2
    flight = example.ZoomOutFlight(config)
    poses = example.shutter_poses(flight.project(config), flight)
    plan = plan_swept_depths(poses,example.planned_anchors(flight.depths()))
    assert plan.output_depths == (16384,32768)
    assert all(plan.bounds.contains(viewport(*q)) for q in poses)


def test_chunked_upscale_matches_single_registered_nearest_pass():
    pixels = np.random.default_rng(11).integers(0,256,(51,87,3),dtype=np.uint8)
    source = Image.fromarray(pixels)
    sizes=[]
    def upscale(im):
        sizes.append(im.size)
        return im.resize((im.width*2,im.height*2),Image.Resampling.NEAREST)
    result=upscale_swept_2x(source,upscale,chunk_native_pixels=16*32*32,overlap=8)
    expected=np.repeat(np.repeat(pixels,2,axis=0),2,axis=1)
    assert len(sizes)>2 and all(w*h<=32*32 for w,h in sizes)
    assert np.array_equal(result,expected)
    with pytest.raises(ValueError,match="exact 2x"):
        upscale_swept_2x(source,lambda im: im,chunk_native_pixels=16*32*32,overlap=8)


def test_anchor_overlay_does_not_change_opening():
    core=RegisteredTile(Rect(.25,.25,.75,.75),2,Image.new("RGB",(32,32),(255,45,45)),core=True)
    under=RegisteredTile(Rect(0,0,1,1),1,Image.new("RGB",(32,32),(0,0,0)),core=True)
    wide=RegisteredTile(Rect(0,0,1,1),2,Image.new("RGB",(64,64),(10,111,0)))
    v=viewport((.5,.5),2.25)
    intro=AtlasCompositor([under,core]).draw(v,(14,14),2.25,lambda: None)
    pan=AtlasCompositor([wide,under,core]).draw(v,(14,14),2.25,lambda: None)
    assert np.array_equal(intro,pan)


def test_panorama_shards_cover_the_whole_integer_footprint():
    anchors=[(1,Rect(0,0,1,1)),(2,Rect(0,0,.5,.5)),(4,Rect(0,0,.25,.25)),(8,Rect(0,0,.125,.125))]
    plan=plan_swept_depths([((.2,.5),8),((.8,.5),8)],anchors,side=32)
    parts=partition_swept_plan(plan,side=32,atlas_pixels=5000,overlap_pixels=12)
    assert len(parts)>1
    left,t,r,b=plan.parent_box
    coverage=np.zeros((b-t,r-left),dtype=int)
    for part in parts:
        x,y,u,v=part.parent_box
        coverage[y-t:v-t,x-left:u-left]+=1
        assert (u-x)*(v-y)*64 <= 5000
        assert plan.bounds.contains(part.bounds)
    assert (coverage>=1).all() and (coverage>1).any()


def test_fixed_pan_keeps_fixed_zoom_and_only_its_nominal_depth(example):
    config=json.loads((EXAMPLE/"zoom-out-4x.json").read_text())
    config["zoom_out"]=1
    flight=example.ZoomOutFlight(config)
    poses=example.shutter_poses(flight.project(config),flight)
    plan=plan_swept_depths(poses,example.planned_anchors(flight.depths()))
    assert all(z==flight.peak for _,z in poses)
    assert plan.output_depths==(32768,)
    assert all(plan.bounds.contains(viewport(*q)) for q in poses)


def test_swept_generation_is_registered_and_resumable(example,tmp_path):
    im=Image.new("RGB",(1536,1536),(50,30,70))
    anchors=[RegisteredTile(Rect(0,0,1,1),1,im,core=True),
             RegisteredTile(Rect(.1,.1,.6,.6),2,im,core=True),
             RegisteredTile(Rect(.17,.17,.42,.42),4,im,core=True)]
    class Model:
        identity={"test":"model"}
        def __init__(self):
            self.up=self
            self.calls=[]
        def edit(self,image,seed,steps,strength,*,prompt):
            self.calls.append((strength,prompt))
            return image
        def upscale_image(self,source,**options):
            return source.resize((source.width*2,source.height*2),Image.Resampling.NEAREST)
    m=Model()
    poses=[((.18,.5),4),((.82,.5),4)]
    example.generate_swept(anchors,poses,tmp_path,None,None,"woven",recipe=m)
    data=json.loads((tmp_path/"atlases.json").read_text())
    assert data["atlas_plan"]["ancestor_zoom"]==1 and data["atlas_plan"]["guide_depths"]==[2,4]
    assert [r["zoom"] for r in data["atlases"]]==[4]
    assert len(m.calls)==2
    example.generate_swept(anchors,poses,tmp_path,None,None,"woven",recipe=m)
    assert len(m.calls)==2
    with pytest.raises(ValueError,match="checkpoint changed"):
        example.generate_swept(anchors,poses,tmp_path,None,None,"different",recipe=m)
