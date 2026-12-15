"""The real zoom stitchers feed registered bitmap fragments without changing pixels."""
import time

import numpy as np
from PIL import Image
import pytest

from framerudiments.raster_native_sweep import native_crop_sweep
from framerudiments.raster_swept_detail import upscale_swept_2x, plan_swept_depths, partition_swept_plan
from framerudiments.raster_pan_atlas import Rect, viewport
from framerudiments import raster_moves_monitor as monitor


@pytest.mark.parametrize("native", [True, False])
def test_real_zoom_stitchers_archive_progressively(tmp_path, monkeypatch, native):
    pytest.importorskip("danceflow_vibeflow.moves_composite")
    from danceflow_vibeflow import moves
    from danceflow_vibeflow.moves_receiver import History
    from danceflow_vibeflow.moves_composite import Tree, compose

    monkeypatch.setenv("RASTERMOVES_MOVES", "0")
    monkeypatch.setenv("FRAMERUDIMENTS_ASSETS", "0")
    monkeypatch.setenv("RASTERMOVES_WORKFLOW_ID", "fixture-pan")
    history = History(tmp_path / "archive")
    captured = []
    instance = "a"*32

    # Exercise the real producer scope and archive validation without a live
    # Socket.IO dependency, model weights or a desktop. Exact bitmap encoding.
    def receive(bitmap, stage, **fields):
        payload, w, h, mode = moves._encode(bitmap)
        metadata = dict(schema=1, pid=42, instance_id=instance, sequence=len(captured)+1,
                        timestamp_ns=time.time_ns(), job_id="b"*32, operation="bitmap", stage=stage,
                        encoding="png", width=w, height=h, mode=mode, canvas=[w,h], rect=[0,0,w,h],
                        workflow=moves._workflow.get())
        metadata.update(fields)
        captured.append(history.put(dict(pid=42, instance_id=instance, producer="FrameRudiments"), metadata, payload))

    monkeypatch.setattr(moves, "has_subscribers", lambda **kw: True)
    monkeypatch.setattr(moves, "publish_bitmap", receive)
    # Synthetic nonuniform parent; each model window uses exact 2x nearest.
    # Native window padding is exercised by the short dimension.
    parent = Image.fromarray(np.random.default_rng(44).integers(0,256,(19,73,3),dtype=np.uint8))
    def upscale(im):
        return im.resize((im.width*2, im.height*2), Image.Resampling.NEAREST)
    expected = upscale(parent)
    snapshots = []

    @monitor.monitored_zoom
    def run():
        with monitor.image_node("anchor:root", "Root", "anchor", 1, (0,0,1,1)):
            monitor.emit_output(parent)
        with monitor.image_node("pan:2x", "2× pan expansion", "pan", 2, (.2,.3,.5,.25), ("anchor:root",)):
            canvas = [parent.width*2, parent.height*2]
            if native:
                def fragment(im, box):
                    x,y,r,b = box
                    monitor.emit(im,"tile",role="fragment",canvas=canvas,
                                 rect=[2*x,2*y,im.width,im.height],core=[2*x,2*y,2*(r-x),2*(b-y)])
                    snapshots.append(Tree.read(history,"run/fixture-pan").nodes["pan:2x"].preferred())
                final = native_crop_sweep(parent, lambda im, box: upscale(im), window=32, overlap=8,
                                          band_height=9, on_fragment=fragment)
            else:
                def fragment(im, rect, canvas):
                    monitor.emit(im,"tile",role="fragment",canvas=list(canvas),rect=list(rect))
                    snapshots.append(Tree.read(history,"run/fixture-pan").nodes["pan:2x"].preferred())
                final = upscale_swept_2x(parent,upscale,chunk_native_pixels=16*32*32,overlap=8,on_fragment=fragment)
            assert final.tobytes()==expected.tobytes()
            monitor.emit_output(final)
    run()
    assert len(snapshots)>1
    first = compose(snapshots[0],None)
    assert first.getchannel("A").getextrema()==(0,255)
    assert compose(snapshots[-1],None).getchannel("A").getextrema()==(255,255)
    tree = Tree.read(History(history.root),"run/fixture-pan")
    assert tree.nodes["pan:2x"].parents==("anchor:root",)
    image = compose(tree.nodes["pan:2x"].preferred(),None)
    assert image.convert("RGB").tobytes()==expected.tobytes()
    assert tree.nodes["pan:2x"].preferred().complete is not None


def test_current_zoom_out_plan():
    """Use the committed zoom-out-4x.json trajectory, without allocating its atlases."""
    anchor=np.array((.3763671875,.3078125))
    peak=38967.93874440916
    first=anchor+(.5-anchor)/peak
    # Exact smoothstep trajectory used by ZoomOutFlight.at for the pan.
    poses=[]
    for frame in range(9*60+1):
        for offset in (-.3,0,.3):
            u=float(np.clip((frame+offset)/(9*60),0,1))
            a=u**3*(10+u*(-15+6*u))
            poses.append((first+np.array((6*a/peak,0.0)),peak/4**a))
    anchors=[]
    for i in range(int(peak).bit_length()):
        z=2**i
        w=1/z
        x,y=anchor*(1-w)
        anchors.append((z,Rect(x,y,x+w,y+w)))
    plan=plan_swept_depths(poses, anchors)
    parts=partition_swept_plan(plan)
    assert plan.output_depths==(8192,16384,32768)
    assert all(any(part.bounds.contains(viewport(p,z)) for part in parts) or plan.bounds.contains(viewport(p,z)) for p,z in poses)
    assert all((p.parent_box[2]-p.parent_box[0])*(p.parent_box[3]-p.parent_box[1])*(p.stages[-1]//p.anchor_zoom)**2<=64_000_000 for p in parts)
    print("Zoom-out plan:",len(anchors),"anchor depths;",plan.output_depths,"output depths;",len(parts),"partitions")
