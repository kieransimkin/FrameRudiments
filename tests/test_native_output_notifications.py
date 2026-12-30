"""Committed output notifications and measured sequence progress, no real tray."""
from contextlib import ExitStack
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import sys
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from framerudiments import asset_ipc as ipc
from framerudiments.progress import ProgressReporter
from framerudiments.raster_overscan_zoom import CameraPose, camera_viewport, plan_overscan_branch
from framerudiments.raster_pan_atlas import AtlasCompositor, Rect


def branch():
    plan = plan_overscan_branch(1, Rect(0, 0, 1, 1), (8, 8), 2)
    images = [Image.new("RGB", d.output_size, (50 + 50 * d.ordinal,) * 3) for d in plan.depths]
    return plan, AtlasCompositor.fast_zoom(plan, images)


class FakeReceiver:
    def __init__(self, live=True):
        self.rows = []
        self.live = live
        self.moves = ModuleType("danceflow_vibeflow.moves")
        self.moves.ensure_service = lambda **kw: self.rows.append(("start", kw))
        self.moves.has_subscribers = lambda **kw: self.live
        self.moves.bitmap_job = lambda *_, **__: lambda fn: fn
        self.moves.publish_file = lambda path, **kw: self.rows.append(
            ("file", Path(path).name, Path(path).read_bytes(), kw)) or True
        self.moves.publish_bitmap = lambda image, stage, **kw: self.rows.append(
            ("bitmap", image.size, stage, kw))
        self.cues = ModuleType("danceflow_vibeflow.cues")
        self.cues.publish_cue = lambda **kw: self.rows.append(("cue", kw))
        self.package = ModuleType("danceflow_vibeflow")
        self.package.moves = self.moves
        self.package.cues = self.cues

    def installed(self):
        return patch.dict(sys.modules, {"danceflow_vibeflow": self.package,
                                         "danceflow_vibeflow.moves": self.moves,
                                         "danceflow_vibeflow.cues": self.cues})

    @property
    def progress(self):
        return [x[1]["progress"] for x in self.rows if x[0] == "cue"]


class NativeNotifications(unittest.TestCase):
    def test_native_frames_only_after_actual_success_and_no_double_count(self):
        receiver = FakeReceiver()
        with receiver.installed():
            _, comp = branch()
            def pose(t):
                z = 1 + (2 - abs(t - 2))
                return CameraPose(camera_viewport((.5, .5), z, aspect=1), z)
            proof = comp.prepare_camera(pose, fps=60, first_frame=0, last_frame=4, apex_frame=2)
            self.assertEqual(receiver.rows, [])
            start = comp.render_prepared(proof, 0, (8, 8))
            comp.render_prepared(proof, 0, (8, 8))
            for index in (2, 1, 3, 4):
                comp.render_prepared(proof, index, (8, 8))
            self.assertEqual(start.shape, (8, 8, 3))
            values = receiver.progress
            self.assertEqual(values[0]["value"], 0)
            self.assertEqual(values[-1]["state"], "completed")
            self.assertEqual(values[-1]["value"], 5)
            self.assertEqual(len({p["update_id"] for p in values}), 1)
            self.assertEqual([p["revision"] for p in values], list(range(len(values))))
            previews = [x for x in receiver.rows if x[0] == "bitmap"]
            self.assertGreaterEqual(len(previews), 2)
            self.assertEqual(previews[-1][3]["frame_index"], 4)
            self.assertTrue(all(x[3]["producer"] == "FrameRudiments" for x in previews))
            self.assertLessEqual(len(previews), 5)

    def test_headless_starts_producer_and_failed_frame_never_completed(self):
        receiver = FakeReceiver(live=False)
        with receiver.installed(), patch.dict("os.environ", {"VIBEFLOW_AUTOSTART": "0"}):
            _, comp = branch()
            def pose(t):
                return CameraPose(camera_viewport((.5, .5), 1, aspect=1), 1)
            proof = comp.prepare_camera(pose, fps=60, first_frame=0, last_frame=2, apex_frame=1)
            comp.render_prepared(proof, 0, (8, 8))
            with patch.object(comp, "_render_frame", side_effect=ValueError("bad geometry")):
                with self.assertRaises(ValueError):
                    comp.render_prepared(proof, 1, (8, 8))
            self.assertTrue(any(x[0] == "start" for x in receiver.rows))
            self.assertFalse(any(x[0] == "bitmap" for x in receiver.rows))
            self.assertEqual(receiver.progress[-1]["state"], "failed")
            self.assertEqual(receiver.progress[-1]["value"], 1)

    def test_core_progress_uses_observed_counts_and_does_not_leak_error(self):
        receiver = FakeReceiver()
        with receiver.installed(), TemporaryDirectory() as folder:
            p = ProgressReporter(folder, 10, mode="render", interval_seconds=10)
            try:
                p.start("render")
                p.advance(3)
                p.phase("render")
                p.fail(RuntimeError("private path must not appear"))
            finally:
                p.close()
            self.assertEqual([x["value"] for x in receiver.progress], [0, 3, 3])
            self.assertEqual(receiver.progress[-1]["state"], "failed")
            self.assertNotIn("private path", repr(receiver.rows))

    def test_hidden_staging_and_transport_failure_do_not_publish_or_lose_output(self):
        receiver = FakeReceiver()
        with receiver.installed(), TemporaryDirectory() as folder:
            root = Path(folder)
            for prefix in (".wg-internal", ".vk-internal", ".stage-export-test"):
                staging = root / prefix
                staging.mkdir()
                (staging / "receipt.json").write_text("{}")
                self.assertFalse(ipc.asset_file(staging / "receipt.json"))
            file = root / "final.png"
            Image.new("RGB", (2, 2)).save(file)
            self.assertTrue(ipc.asset_file(file))
            with patch.object(receiver.moves, "publish_file", side_effect=OSError("receiver offline")):
                self.assertFalse(ipc.asset_file(file))
            self.assertTrue(file.exists())
            self.assertEqual([x[1] for x in receiver.rows if x[0] == "file"], ["final.png"])

    def test_openfx_public_output_commit_and_rollback(self):
        from framerudiments import openfx_m15 as fx
        receiver = FakeReceiver()
        with receiver.installed(), TemporaryDirectory() as folder:
            root = Path(folder)
            pins = [root / name for name in ("manifest.json", "source.png", "plugin.bin")]
            for path in pins:
                path.write_bytes(b"fixture")
            request = SimpleNamespace(manifest=pins[0], source=pins[1], plugin=pins[2],
                                      digest=fx._hash(pins[0]), source_sha=fx._hash(pins[1]),
                                      plugin_sha=fx._hash(pins[2]), width=2, height=2,
                                      mode="RGB8", frame=0, fps=24, seconds=0)
            def worker(_, path):
                Image.new("RGB", (2, 2)).save(path)
                return {"sha256": fx._hash(path), "evidence": {"synthetic": True}}
            with patch.object(fx, "inspect", return_value=request), patch.object(fx, "_execute_worker", worker):
                fx.render(pins[0], root / "result.png")
                self.assertEqual([x[1] for x in receiver.rows if x[0] == "file"],
                                 ["result.png", "result.png.receipt.json"])
                import os
                link = os.link
                def reject_receipt(source, destination):
                    if str(destination).endswith(".receipt.json"):
                        raise OSError("simulated atomic commit failure")
                    link(source, destination)
                with patch.object(fx.os, "link", reject_receipt), self.assertRaises(OSError):
                    fx.render(pins[0], root / "failed.png")
            self.assertFalse((root / "failed.png").exists())
            self.assertEqual(len([x for x in receiver.rows if x[0] == "file"]), 2)

    def test_gstreamer_public_encode_commit_and_rollback(self):
        from framerudiments import gstreamer_m15 as gst
        receiver = FakeReceiver()
        with receiver.installed(), TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = root / "input.json"
            manifest.write_text("{}")
            def raw(rows, width, height, stride, destination):
                destination.write_bytes(b"abc")
                return "source", 3
            def command(args, *, timeout, cwd):
                (cwd / "video.mp4").write_bytes(b"synthetic encoded bytes")
                return SimpleNamespace(returncode=0)
            with ExitStack() as stack:
                for name, options in [
                    ("_strict_local_frames", {"return_value": (manifest, 16, 16, Fraction(24), [], 1, 3)}),
                    ("pipeline", {"return_value": []}),
                    ("capabilities", {"return_value": {"available": True, "version": "fixture", "elements": []}}),
                    ("_executable", {"return_value": "fixture"}),
                    ("binaries", {"return_value": ("ffmpeg", "ffprobe")}),
                    ("_write_raw", {"side_effect": raw}),
                    ("_bounded_command", {"side_effect": command}),
                    ("_verify_export", {"return_value": {"synthetic": True}}),
                ]:
                    stack.enter_context(patch.object(gst, name, **options))
                gst.encode_video(manifest, root / "completed.mp4")
                self.assertEqual([x[1] for x in receiver.rows if x[0] == "file"],
                                 ["completed.mp4", "completed.mp4.receipt.json"])
                import os
                link = os.link
                def reject(source, destination):
                    if str(destination).endswith(".receipt.json"):
                        raise OSError("simulated atomic commit failure")
                    link(source, destination)
                with patch.object(gst.os, "link", reject), self.assertRaises(OSError):
                    gst.encode_video(manifest, root / "failed.mp4")
            self.assertFalse((root / "failed.mp4").exists())
            self.assertEqual(len([x for x in receiver.rows if x[0] == "file"]), 2)

    def test_single_vision_committed_directory_only(self):
        from framerudiments import vision_m14 as vision
        receiver = FakeReceiver()
        with receiver.installed(), TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = root / "input.json"
            manifest.write_text("{}")
            spec = SimpleNamespace(manifest=manifest, manifest_sha256=vision._hash(manifest),
                                   timeout_seconds=1, task="relative_depth", input_names=("image",),
                                   input_hashes={}, height=2, width=2, channels=1)
            def worker(command, *, timeout, cancelled):
                stage = Path(command[-1])
                np.save(stage / "estimate.npy", np.ones((2, 2, 1), dtype=np.float32))
                Image.new("RGB", (2, 2)).save(stage / "preview.png")
                note = {"schema": vision.RESULT_SCHEMA, "task": spec.task,
                        "manifest_sha256": spec.manifest_sha256, "input_names": list(spec.input_names),
                        "inputs_sha256": {}, "estimate_sha256": vision._hash(stage / "estimate.npy"),
                        "preview_sha256": vision._hash(stage / "preview.png")}
                (stage / "receipt.json").write_text(json.dumps(note))
                return SimpleNamespace(returncode=0)
            with patch.object(vision, "inspect_request", return_value=spec), patch.object(vision, "_run_worker", worker):
                vision.infer(manifest, root / "accepted")
                self.assertEqual([x[1] for x in receiver.rows if x[0] == "file"],
                                 ["estimate.npy", "preview.png", "receipt.json"])
                def bad_worker(*args, **kwargs):
                    result = worker(*args, **kwargs)
                    Path(args[0][-1], "preview.png").unlink()
                    return result
                with patch.object(vision, "_run_worker", bad_worker), self.assertRaises(ValueError):
                    vision.infer(manifest, root / "failed")
            self.assertFalse((root / "failed").exists())
            self.assertEqual(len([x for x in receiver.rows if x[0] == "file"]), 3)

    def test_old_cue_signature_is_nonfatal(self):
        receiver = FakeReceiver()
        receiver.cues.publish_cue = lambda *, producer, kind, subject, summary, evidence: True
        with receiver.installed(), patch.object(ipc, "_progress_unavailable", False):
            cue = ipc.ProgressCue("test")
            with self.assertLogs(ipc.log, level="WARNING") as logged:
                cue.report("running", 0, 1)
                cue.report("completed", 1, 1)
            self.assertEqual(len(logged.output), 1)


if __name__ == "__main__":
    unittest.main()
