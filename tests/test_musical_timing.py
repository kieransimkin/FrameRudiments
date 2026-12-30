"""Exact authored clocks, project admission, encoder and native CLI."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import wave

from framerudiments.encoding import audio_filters
from framerudiments.musical_timing import MusicalTiming, compile_project_timing, resolve_event_frames
from framerudiments.project import Project
from framerudiments.timeline import BeatClock


def reference(path):
    return {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def project_document(folder, variable=True):
    folder = Path(folder)
    audio = folder / "tone.wav"
    with wave.open(str(audio), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(bytes(32000))
    clock = {"bpm": 120, "authority": "synthetic fixture", "status": "synthetic"}
    if variable:
        beat_file = folder / "beat.json"
        beat_file.write_text(json.dumps({"beats": [0, .5, 1.5, 2],
                                         "source_sha256": reference(audio)["sha256"]}))
        clock = {"beat_grid": reference(beat_file), "authority": "synthetic fixture", "status": "synthetic"}
    return {
        "schema": "framerudiments.project.v1", "width": 32, "height": 32,
        "fps": 60, "purpose": "visualiser", "clock": clock,
        "audio": {"source": reference(audio), "sample_rate": 8000, "start_sample": 0, "end_sample": 16000},
        "background": {"colour": "#101010"}, "layers": [],
    }


class MusicalTimingTests(unittest.TestCase):
    def test_exact_units_and_variable_span(self):
        t = MusicalTiming(BeatClock(beats=[0, .5, 1.5, 2]), 60, 0, 2)
        for value in ({"beats": "3/2"}, {"ticks": 24}, {"pips": 96}):
            self.assertEqual(t.duration(value, start=Fraction(1, 2)), Fraction(5, 4))
            self.assertEqual(t.frames(value, start=Fraction(1, 2)), 75)
        self.assertEqual(t.duration({"frames": 75}), Fraction(5, 4))
        self.assertEqual(t.duration({"seconds": "5/4"}), Fraction(5, 4))
        self.assertEqual(t.position({"pips": 96}), 1)
        self.assertEqual(t.frames({"ticks": 16}, start=Fraction(3, 2), backwards=True), 60)
        self.assertEqual(t.duration({"beats": 1}, start=Fraction(7, 4)), Fraction(1, 2))
        self.assertEqual(t.duration({"pips": 64, "at": {"ticks": 16}}), 1)
        for bad in ({"beats": 1, "ticks": 16}, {"ticks": 1.5}, {"pips": "1/2"},
                    {"beats": True}, {"beats": "1e1000000"}, {"beats": 1}):
            with self.assertRaises(ValueError):
                t.duration(bad)
        with self.assertRaisesRegex(ValueError, "justified BPM"):
            MusicalTiming(None, 60).duration({"beats": 1}, start=0)

    def test_actual_stemlab_sample_anchored_map(self):
        from framerudiments.beat_timeline import BeatTimelineClock
        identity = "a" * 64
        source_rate = 48000
        doc = {
            "schema": "stemlab.beat-timeline.v1", "pips_per_beat": 64,
            "source_audio": {"sha256": identity, "sample_rate": source_rate,
                             "num_frames": 96000, "num_channels": 1},
            "consensus_sha256": "b" * 64, "review_status": "artist_confirmed",
            "origin_beat": 1,
            "beats": [{"beat": i, "frame": at, "source": "manual"}
                      for i, at in enumerate((1000, 25000, 73001, 95000))],
        }
        clock = BeatTimelineClock(doc, source_sha256=identity, sample_rate=source_rate, end_sample=96000)
        timing = MusicalTiming(clock, 60, Fraction(25000, source_rate), Fraction(95000, source_rate))
        self.assertEqual(timing.position({"pips": 0}, domain="source"), Fraction(25, 48))
        self.assertEqual(timing.duration({"ticks": 16}, start=0), Fraction(48001, source_rate))
        self.assertEqual(timing.frames({"pips": 64}, start=0), 60)
        self.assertEqual(clock.beat_at_exact(Fraction(73001, source_rate)), 1)

    def test_source_and_repeated_excerpt_domains(self):
        t = MusicalTiming(BeatClock(beats=[0, .5, 1.5, 2]), 60, .5, 2)
        self.assertEqual(t.position({"beats": 1}, domain="source"), Fraction(1, 2))
        self.assertEqual(t.position({"beats": 1}), 1)
        self.assertEqual(t.position({"beats": 2}), Fraction(3, 2))
        self.assertEqual(t.position({"beats": 3}), Fraction(5, 2))
        self.assertEqual(t.duration({"beats": 1}, start=Fraction(3, 2)), 1)

    def test_project_audio_fades_and_authored_roundtrip(self):
        with TemporaryDirectory() as folder:
            authored = project_document(folder)
            # Modify final beat interval so same one-beat span is different at ends.
            beat = Path(folder) / "beat.json"
            beat.write_text(json.dumps({"beats": [0, .5, 1, 2]}))
            authored["clock"]["beat_grid"] = reference(beat)
            authored["audio"]["fade_seconds"] = {"ticks": 16}
            original = deepcopy(authored)
            p = Project(authored, folder)
            self.assertEqual(p.fade, .5)
            self.assertEqual(p.fade_out, 1)
            self.assertIn("afade=t=out:st=1.000000000000:d=1.000000000000", audio_filters(p))
            self.assertEqual(p.authored_data, original)
            self.assertEqual(authored, original)
            legacy = deepcopy(authored)
            legacy["audio"]["fade_seconds"] = .25
            q = Project(legacy, folder)
            self.assertEqual(q.fade, .25)
            self.assertEqual(q.fade_out, .25)
            self.assertIs(q.data, legacy)

    def test_compiler_transitions_positions_and_explicit_blend(self):
        t = MusicalTiming(BeatClock(beats=[0, .5, 1.5, 2]), 60, 0, 2)
        authored = {"layers": [
            {"start_seconds": {"ticks": 16}, "end_seconds": {"beats": 2},
             "facing_keys": [{"time": {"pips": 64}, "facing": "right", "duration": {"ticks": 16}}]},
            {"transition": {"start_seconds": {"ticks": 16}, "duration_seconds": {"pips": 64}}}],
            "effects": [{"preset_timeline": [{"at_source_seconds": {"beats": 1},
                                             "transition_seconds": {"ticks": 16}}]}],
            "effect_graph": {"nodes": [{"timing": {"start_beat": {"pips": 64},
                                                 "duration_beats": {"ticks": 24}}}]},
            "rastermoves_lod_blend_frames": {"pips": 64, "at": {"seconds": .5}},
            "layer_animations": {"layer:one": {"opacity": {"keys": [{"time": {"ticks": 16}, "value": .5}]}}},
            "word_indicator": {"travel_frames": {"pips": 32}},
        }
        copy = deepcopy(authored)
        out = compile_project_timing(authored, t)
        self.assertEqual(out["layers"][0]["start_seconds"], .5)
        self.assertEqual(out["layers"][0]["end_seconds"], 1.5)
        self.assertEqual(out["layers"][0]["facing_keys"][0]["duration"], 1)
        self.assertEqual(out["layers"][1]["transition"]["duration_seconds"], 1)
        self.assertEqual(out["effects"][0]["preset_timeline"][0]["transition_seconds"], 1)
        self.assertEqual(out["effect_graph"]["nodes"][0]["timing"]["duration_beats"], 1.5)
        self.assertEqual(out["rastermoves_lod_blend_frames"], 60)
        self.assertEqual(out["layer_animations"]["layer:one"]["opacity"]["keys"][0]["time"], .5)
        self.assertEqual(out["word_indicator"]["travel_frames"], {"pips": 32})
        self.assertEqual(authored, copy)

    def test_actual_trigger_changes_with_tempo(self):
        with TemporaryDirectory() as folder:
            p = Project(project_document(folder), folder)
            self.assertEqual(resolve_event_frames(p, {"ticks": 16}, 0, maximum=120), 30)
            self.assertEqual(resolve_event_frames(p, {"pips": 64}, 30, maximum=120), 60)
            self.assertEqual(resolve_event_frames(p, 23, 30, maximum=120), 23)

    def test_native_graph_and_authoring_preserve_unedited_units(self):
        from framerudiments.effect_graph import EffectGraph
        from framerudiments.effect_graph_transition_timing import transition_timing_progress
        from framerudiments.graph_authoring_controls import _apply_parameter, _locations, _parameter_descriptors
        with TemporaryDirectory() as folder:
            authored = project_document(folder)
            authored["effect_graph"] = {"nodes": [
                {"id": "a", "type": "source"}, {"id": "b", "type": "source"},
                {"id": "out", "type": "transition", "inputs": ["a", "b"],
                 "timing": {"start_beat": {"ticks": 16}, "duration_beats": {"pips": 96}}}],
                "output": "out"}
            project = Project(authored, folder)
            graph = EffectGraph(project.effect_graph_spec)
            timing = graph.nodes["out"].config["timing"]
            self.assertEqual(transition_timing_progress(timing,
                                                        continuous_beat=1.75, source_beat=1.75), .5)
            candidate = deepcopy(authored)
            descriptors = _parameter_descriptors(graph, "out")
            _apply_parameter(candidate, graph, _locations(authored, graph), "out",
                             {"kind": "set_parameter", "property": "timing.duration_beats",
                              "value": {"ticks": 32}}, descriptors)
            edited = candidate["effect_graph"]["nodes"][2]["timing"]
            self.assertEqual(edited["duration_beats"], {"ticks": 32})
            self.assertEqual(edited["start_beat"], {"ticks": 16})
            self.assertEqual(Project(candidate, folder).effect_graph_spec["nodes"][2]["timing"]["duration_beats"], 2)
            _apply_parameter(candidate, graph, _locations(authored, graph), "out",
                             {"kind": "set_parameter", "property": "timing.reverse", "value": True}, descriptors)
            self.assertEqual(edited["duration_beats"], {"ticks": 32})
            self.assertEqual(edited["start_beat"], {"ticks": 16})

    def test_native_camera_musical_hold_and_physical_samples(self):
        from framerudiments.raster_overscan_zoom import CameraPose, camera_viewport, plan_overscan_branch
        from framerudiments.raster_overscan_zoom import prepare_camera_exposure
        from framerudiments.raster_pan_atlas import Rect
        plan = plan_overscan_branch(1, Rect(0, 0, 1, 1), (8, 8), 1)
        t = MusicalTiming(BeatClock(beats=[0, .5, 1.5, 2]), 60, 0, 2)
        def pose(_):
            return CameraPose(camera_viewport((.5, .5), 1, aspect=1), 1)
        proof = prepare_camera_exposure(plan, pose, fps=60, first_frame={"pips": 0},
                                        apex_frame={"ticks": 16}, last_frame={"beats": 3},
                                        timing=t, hold_duration={"pips": 32})
        self.assertEqual(len(proof.frames), 121)
        self.assertTrue(all(len(f.samples) == 1 for f in proof.frames[30:61]))
        self.assertGreater(len(proof.frames[11].samples), 1)

    def test_public_cli_timing_and_plan(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = project_document(root)
            data["audio"]["fade_seconds"] = {"pips": 32}
            path = root / "project.json"
            path.write_text(json.dumps(data))
            command = [sys.executable, "-B", "-c", "from framerudiments.cli import main; main()"]
            out = json.loads(subprocess.check_output(command + ["timing", str(path), "--position",
                             '{"ticks":16}', "--duration", '{"pips":64}']))
            self.assertEqual(out["exact_duration_seconds"], "1")
            self.assertEqual(out["duration_frames"], 60)
            plan = root / "plan.json"
            subprocess.check_output(command + ["plan", str(path), "--output", str(plan)])
            report = json.loads(plan.read_text())
            self.assertEqual(report["endpoint_fade_seconds"], .25)
            self.assertEqual(json.loads(path.read_text()), data)


if __name__ == "__main__":
    unittest.main()
