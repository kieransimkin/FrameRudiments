"""Beat Prism native-pixel proof and authored timing edge cases."""

from contextlib import closing
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import wave

from PIL import Image, ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.compositor_temporal import temporal_read_bounds
from framerudiments.io import sha256, write_json
from framerudiments.preview_seek_support import temporal_reach
from framerudiments.sonic_club_footage import write_footage_manifest
from framerudiments.temporal_fx_m11 import NativeTemporalFX
from framerudiments.timeline import BeatClock


def _pin(path):
    return dict(path=str(path), sha256=sha256(path))


@pytest.fixture
def project_docs(tmp_path):
    audio = tmp_path / "source.wav"
    with wave.open(str(audio), "wb") as handle:
        handle.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        handle.writeframes(bytes(8000 * 2 * 4))
    cues = tmp_path / "cues.lrc"
    cues.write_text("[00:00.70]Snare\n[00:00.85]Drop\n[00:01.22]Snare\n", encoding="utf8")
    plate = tmp_path / "plates"
    plate.mkdir()
    for index in range(20):
        Image.new("RGB", (32, 16), (7 * index + 12, 4 * index + 6, 6 * index + 5)).save(
            plate / f"{index:08}.png"
        )
    manifest = write_footage_manifest(plate, "10")
    mask = Image.new("L", (32, 16))
    ImageDraw.Draw(mask).rectangle((24, 5, 31, 10), fill=255)
    ImageDraw.Draw(mask).point((23, 7), fill=128)
    matte = tmp_path / "matte.png"
    mask.save(matte)
    base = dict(schema="framerudiments.project.v1", title="Native Pixel Proof", artist="Test",
                purpose="visualiser", width=32, height=16, fps=10, fps_reason="Small synthetic fixture",
                audio=dict(source=_pin(audio), sample_rate=8000, end_sample=16000, repeats=2,
                           fade_seconds=0),
                clock=dict(authority="Fixture", status="synthetic", bpm=120, origin=0),
                cues=_pin(cues), background=dict(colour="#121212"),
                render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
                layers=[dict(id="plate", type="sonic-visualiser", mode="club-lens", bounds=[0, 0, 32, 16],
                             club_lens=dict(reactive=False, footage=dict(manifest=manifest)),
                             stage_track=dict(default=dict(grade=0, hue=0, beam=0)))])
    prism = deepcopy(base)
    prism["post_effects"] = dict(temporal_fx=dict(beat_prism=dict(regions=[
        dict(id="delayed", rect=[0, 0, .25, 1], delay_beats=.5),
        dict(id="held", mask=_pin(matte), hold_cue="Snare"),
        dict(id="snap", rect=[.25, 0, .5, 1], snap_beats=1)],
        rejoin_cues=["Drop"], rejoin_grid_beats=2, rejoin_hold_beats=.25)))
    return tmp_path, base, prism


def _spec(document):
    return document["post_effects"]["temporal_fx"]["beat_prism"]


def _project(directory, name, doc):
    path = directory / f"{name}.json"
    write_json(path, doc)
    return Project.load(path)


def test_native_frame_regions_and_exact_rejoin(project_docs):
    directory, base, prism = project_docs
    current = _project(directory, "clean", base)
    effect = _project(directory, "prism", prism)
    with closing(Compositor(current)) as untreated, closing(Compositor(effect)) as owner:
        frames = {i: untreated.frame(i)[0] for i in (5, 6, 7, 9, 10, 11, 12, 30)}
        split, ctx = owner.frame(9)
        report = owner.post_pipeline.last_report["temporal_fx"]
        assert report["stages"][-1]["drawn_regions"] == ["delayed", "held", "snap"]
        assert set(report["sources"]) == {5, 6, 7, 9}
        assert ctx.source_seconds == .9
        # At beat 1.8: delay 0.5 beats = source frame 6.5, snap is
        # beat 1/frame 5, and last Snare is independent of either at frame 7.
        assert frames[6].getpixel((1, 2)) < split.getpixel((1, 2)) < frames[7].getpixel((1, 2))
        assert split.getpixel((10, 4)) == frames[5].getpixel((10, 4))
        assert split.getpixel((28, 8)) == frames[7].getpixel((28, 8))
        assert frames[7].getpixel((23, 7)) < split.getpixel((23, 7)) < frames[9].getpixel((23, 7))
        assert split.getpixel((25, 1)) == frames[9].getpixel((25, 1))
        assert split.getpixel((20, 8)) == frames[9].getpixel((20, 8))
        for i in (10, 11, 30):
            joined, dest = owner.frame(i)
            assert joined.tobytes() == frames[i].tobytes()
            assert dest.frame == i
            report = owner.post_pipeline.last_report["temporal_fx"]
            assert report["sources"] == [i]
            assert report["stages"][-1]["rejoin_cue"] == "Drop"
        assert owner.frame(12)[0].tobytes() != frames[12].tobytes()
        assert owner.frame(9)[0].tobytes() == split.tobytes()
    with closing(Compositor(effect)) as cold:
        assert cold.frame(9)[0].tobytes() == split.tobytes()


def test_reunion_targets_first_encoded_frame_after_fractional_downbeat(project_docs):
    directory, base, prism = project_docs
    for doc in (base, prism):
        doc["clock"]["origin"] = .035
    _spec(prism)["rejoin_hold_beats"] = 0
    with (closing(Compositor(_project(directory, "plain", base))) as plain,
          closing(Compositor(_project(directory, "frac", prism))) as owner):
        # Beat 2 occurs 1.035s after source start. Only encoded frame 11 is
        # on/after that point and has the source-phase crossing immediately prior.
        for i in (10, 11, 12):
            out, ctx = owner.frame(i)
            same = out.tobytes() == plain.frame(i)[0].tobytes()
            assert same == (i == 11)
            state = owner.post_pipeline.last_report["temporal_fx"]["stages"][-1]
            assert state["rejoin_cue"] == ("Drop" if i == 11 else None)
            assert ctx.source_seconds == i / 10


def test_variable_rate_brackets_and_repeat_cut():
    project = SimpleNamespace(frame_count=40, fps=10, width=32, height=16, sample_rate=10,
                              start_sample=0, end_sample=20, cues=[])
    clock = BeatClock(beats=[0, .4, 1.2, 1.6, 2])
    project.clock = clock
    project.source_time = lambda frame: (frame % 20) / 10
    project.continuous_beat = lambda frame: clock.beat_at(project.source_time(frame)) + (frame // 20) * 4
    region = dict(regions=[dict(id="variable", rect=[0, 0, .5, 1], delay_beats=.5)])
    repeat = NativeTemporalFX(project, {"beat_prism": region}, lambda _: None)
    programme = NativeTemporalFX(project, {"boundary": "programme", "beat_prism": region}, lambda _: None)
    # One half-beat is 4 frames in the slow interval and 2 in the fast one.
    for frame, expected in [(11, 7), (15, 13), (31, 27)]:
        assert repeat.plan(frame).by_role()["prism:variable"] == ((expected, Fraction(1)),)
    assert repeat.plan(20).by_role()["prism:variable"] == ()
    assert programme.plan(20).by_role()["prism:variable"] == ((18, Fraction(1)),)


def test_preview_history_bound_is_conservative(project_docs):
    directory, _base, prism = project_docs
    assert temporal_read_bounds(prism) == (19, 0)
    assert temporal_reach(prism).mode == "bounded"
    prism["post_effects"]["temporal_fx"]["boundary"] = "programme"
    assert temporal_read_bounds(prism) == (39, 0)
    with closing(Compositor(_project(directory, "history", prism))) as owner:
        from framerudiments.compositor_temporal_fx import temporal_fx_contract

        contract = temporal_fx_contract(owner)
        assert contract["source_read_bounds"]["past_frames"] == 39


@pytest.mark.parametrize("field,value,match", [
    ("phase_beats", .3, "requires snap"),
    ("delay_beats", -1, "Beat Prism delay"),
    ("hold_cue", "missing", "one shape and one time"),
])
def test_malformed_region_is_rejected(project_docs, field, value, match):
    directory, _base, prism = project_docs
    _spec(prism)["regions"][0][field] = value
    with pytest.raises(ValueError, match=match):
        Compositor(_project(directory, "bad-region", prism))


def test_source_pin_and_unknown_reunion_are_rejected(project_docs):
    directory, _base, prism = project_docs
    doc = deepcopy(prism)
    matte = Path(_spec(doc)["regions"][1]["mask"]["path"])
    old = matte.read_bytes()
    matte.write_bytes(old + b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        Compositor(_project(directory, "altered-mask", doc))
    matte.write_bytes(old)
    _spec(doc)["rejoin_cues"] = ["No such cue"]
    with pytest.raises(ValueError, match="did not find cue names"):
        Compositor(_project(directory, "unknown-cue", doc))


def test_prism_budget_is_reported_by_the_native_compositor_contract(project_docs):
    directory, _base, prism = project_docs
    prism["post_effects"]["temporal_fx"]["retained_rgb_budget_mib"] = 512
    with closing(Compositor(_project(directory, "budget-contract", prism))) as owner:
        contract = owner.temporal_fx_contract()
        assert contract["max_retained_rgb_bytes"] == 512 * 1024**2
        assert contract["hard_max_retained_rgb_bytes"] == 2048 * 1024**2
        plan = owner.temporal_fx_plan(9)
        assert plan["limits"]["limit_rgb_bytes"] == contract["max_retained_rgb_bytes"]
