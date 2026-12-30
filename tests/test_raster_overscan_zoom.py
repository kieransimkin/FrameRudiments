"""Model-free native fast zoom test; no downloads or render assets."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, viewport
from framerudiments.raster_overscan_zoom import (
    CameraPose, ExposureFrame, ExposureSample, accepted_nominal_crop,
    plan_overscan_branch, prove_coverage, sample_exposure, camera_viewport,
)


def branch():
    plan = plan_overscan_branch(1, Rect(0, 0, 1, 1), (8, 8), 2)
    images = [Image.new("RGB", depth.output_size, (50+50*depth.ordinal,)*3)
              for depth in plan.depths]
    return plan, AtlasCompositor.fast_zoom(plan, images)


class NativeOverscanTests(unittest.TestCase):
    def test_actual_reference_geometry_and_central_crop(self):
        plan = plan_overscan_branch(64, Rect(.4921875, .4921875, .5078125, .5078125), (1536, 1536), 2)
        d = plan.depths[1]
        self.assertEqual((d.zoom, d.output_size, d.nominal_crop),
                         (128, (3072,3072), (768,768,2304,2304)))
        self.assertEqual(d.full_bounds.xywh(), (.4921875,.4921875,.015625,.015625))
        self.assertEqual(plan.depths[2].full_bounds, d.nominal_bounds)
        small = plan_overscan_branch(1, Rect(0,0,1,1), (4,4), 1).depths[1]
        raw = np.arange(8*8*3, dtype=np.uint8).reshape(8,8,3)
        np.testing.assert_array_equal(np.asarray(accepted_nominal_crop(Image.fromarray(raw), small)),
                                      raw[2:6,2:6])
        with self.assertRaises(ValueError):
            accepted_nominal_crop(Image.new("RGB",(4,4)), small)

    def test_whole_view_blend_and_no_early_fade(self):
        p, c = branch()
        self.assertEqual(p.weights(viewport((.5,.5),1),1), ((0,1.),))
        middle = math.sqrt(2)
        a = p.weights(viewport((.5,.5),middle),middle)
        self.assertAlmostEqual(a[1][1],.5)
        pixels = c.draw(camera_viewport((.5,.5),middle,aspect=16/9),(16,9),middle)
        np.testing.assert_allclose(pixels, 75., atol=1e-5)
        self.assertEqual(p.weights(viewport((.5,.5),2),2), ((1,1.),))
        np.testing.assert_array_equal(c.draw(camera_viewport((.5,.5),2,aspect=16/9),(16,9),2), np.full((9,16,3),100.))
        forward = [p.weights(viewport((.5,.5),z),z) for z in (1,1.2,1.7,2,2.5,4)]
        backwards = [p.weights(viewport((.5,.5),z),z) for z in (4,2.5,2,1.7,1.2,1)]
        self.assertEqual(forward, backwards[::-1])

    def test_offcentre_positive_alpha_fails_before_any_sampling(self):
        p,c = branch()
        # Finest overscan field is exactly the 2x nominal rectangle.
        bad = CameraPose(camera_viewport((.65,.5),2.4,aspect=16/9),2.4)
        good = CameraPose(camera_viewport((.5,.5),2.4,aspect=16/9),2.4)
        frames = (ExposureFrame(0,(ExposureSample(0.,1.,good,None),)),
                  ExposureFrame(1,(ExposureSample(1.,1.,bad,None),)))
        with patch.object(RegisteredTile, "sample_continuous", side_effect=AssertionError("never sampled")):
            with self.assertRaisesRegex(ValueError,"Full viewport"):
                c.prepare(frames)
            with self.assertRaisesRegex(ValueError,"Full viewport"):
                c.draw(bad.view,(16,9),bad.zoom)
        with self.assertRaises(ValueError):
            prove_coverage(p,[frames[0],ExposureFrame(2,frames[0].samples)])

    def test_real_registered_input_and_native_view_aspect(self):
        plan, c = branch()
        with self.assertRaisesRegex(ValueError, "aspect"):
            c.draw(viewport((.5,.5),1),(16,9),1)
        actual=[RegisteredTile(d.full_bounds,d.zoom,Image.new("RGB",d.output_size))
                for d in plan.depths]
        AtlasCompositor.fast_zoom(plan,actual)
        actual[1].bounds=Rect(.1,.1,.9,.9)
        with self.assertRaisesRegex(ValueError, "Actual registered tile"):
            AtlasCompositor.fast_zoom(plan,actual)
        c.tiles[1].bounds=Rect(.1,.1,.9,.9)
        with patch.object(RegisteredTile,"sample_continuous",side_effect=AssertionError("never sampled")):
            with self.assertRaisesRegex(ValueError,"Actual registered image"):
                c.draw(camera_viewport((.5,.5),1.2,aspect=16/9),(16,9),1.2)

    def test_fractional_physical_shutter_and_quintic_focus(self):
        _, c=branch()
        seen=[]
        def pose(t):
            seen.append(t)
            z = 1+3*(1-abs(t-20)/20)
            return CameraPose(camera_viewport((.5,.5),z,aspect=16/9),z)
        middle=sample_exposure(8,pose,fps=60,first_frame=0,last_frame=40,apex_frame=20)
        self.assertEqual(len(middle.samples),9)
        self.assertGreater(len(set(seen)),1)
        self.assertTrue(any(not t.is_integer() for t in seen))
        for i,w in enumerate((.26,.48,.26)):
            self.assertAlmostEqual(sum(s.weight for s in middle.samples if s.interval==i),w)
        for i in (12,16,19):
            f=sample_exposure(i,pose,fps=60,first_frame=0,last_frame=40,apex_frame=20)
            self.assertTrue(any(s.interval is None for s in f.samples))
        apex = sample_exposure(20,pose,fps=60,first_frame=0,last_frame=40,apex_frame=20)
        self.assertEqual(len(apex.samples),1)
        self.assertEqual(apex.samples[0].weight,1.)
        wide = sample_exposure(0,pose,fps=60,first_frame=0,last_frame=40,apex_frame=20)
        self.assertAlmostEqual(wide.samples[-1].weight,.16)
        self.assertTrue(all(s.time_frames>=0 for s in wide.samples))
        proof=c.prepare_camera(pose,fps=60,first_frame=0,last_frame=40,apex_frame=20)
        self.assertEqual(len(proof.frames),41)
        expected = np.sqrt(sum(c.draw(s.pose.view,(16,9),s.pose.zoom)**2*s.weight
                               for s in proof.frames[8].samples))
        np.testing.assert_allclose(c.render_prepared(proof,8,(16,9)),expected)
        np.testing.assert_array_equal(c.render_prepared(proof,20,(16,9)),
                                      c.draw(apex.samples[0].pose.view,(16,9),4))
        self.assertTrue(proof.manifest()["full_viewport_coverage"])

    def test_hold_sharp_and_explicit_exposure_not_neighbour_frame_dissolve(self):
        _, c=branch()
        def pose(t):
            z = 1+3*min(1,max(0,t/10),max(0,(23-t)/10))
            return CameraPose(camera_viewport((.5,.5),z,aspect=16/9),z)
        result=c.prepare_camera(pose,fps=60,first_frame=0,last_frame=23,apex_frame=10,hold_end_frame=13)
        for frame in result.frames[10:14]:
            self.assertEqual(len(frame.samples),1)
            self.assertEqual(frame.samples[0].time_frames,frame.frame)
        self.assertEqual(result.frames[14].samples[-1].interval,None)
        with self.assertRaises(ValueError):
            c.render_prepared(result,24,(16,9))
        with self.assertRaises(ValueError):
            AtlasCompositor.fast_zoom(c.plan,[Image.new("RGB",(1,1))]*3)

    def test_native_cli_plan_and_complete_fractional_coverage(self):
        tool=[sys.executable,"-m","framerudiments.raster_overscan_zoom"]
        output=json.loads(subprocess.check_output(tool+["plan","--parent-zoom","64","--parent-bounds",
                         ".4921875",".4921875",".015625",".015625","--nominal-size","1536","1536",
                         "--doublings","1"]))
        self.assertEqual(output["depths"][1]["nominal_crop"],[768,768,2304,2304])
        _,c=branch()
        clock={"fps":60,"first_frame":0,"last_frame":4,"apex_frame":2}
        def pose(t):
            z=1+1.5*(2-abs(t-2))
            return CameraPose(camera_viewport((.5,.5),z,aspect=16/9),z)
        proof=c.prepare_camera(pose,**clock)
        manifest={"schema":"framerudiments.registered-overscan-camera/1","parent_zoom":1,
                  "parent_bounds":[0,0,1,1],"nominal_size":[8,8],"doublings":2,"clock":clock,
                  "frames":proof.manifest()["frames"]}
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/"camera.json"
            file.write_text(json.dumps(manifest))
            actual=json.loads(subprocess.check_output(tool+["prove",str(file)]))
            self.assertEqual(actual["coverage_sha256"],proof.manifest()["coverage_sha256"])
            manifest["frames"][0]["samples"].pop()
            file.write_text(json.dumps(manifest))
            failed=subprocess.run(tool+["prove",str(file)],capture_output=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn(b"complete fractional exposure schedule",failed.stderr)


if __name__ == "__main__":
    unittest.main()
