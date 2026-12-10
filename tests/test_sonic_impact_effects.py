"""Artwork and source timing regression tests through the normal compositor."""

from contextlib import closing
from hashlib import sha256

from PIL import ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_pack_impact import render_impact
import test_sonic_visualisers as shared

fixture = shared.fixture


def configured(fixture, mode, *, timing=None, repeats=1, **extra):
    original = shared.build(fixture, mode)
    payload, _, _, root = fixture
    config = original.data["layers"][0]
    config["show_effect"] = {"beat_clock": "source", "peak_lanes": ["Snare"], "amount": 1.0}
    if timing is not None:
        config["show_effect"]["impact_timing"] = timing
    return Project(dict(payload, layers=[config], audio=dict(payload["audio"], repeats=repeats),
                        **extra), root)


def drawing(image, _ctx):
    brush = ImageDraw.Draw(image)
    for x in range(14, 226, 8):
        brush.rectangle((x, 15, x+4, 130), fill="#62b6e8" if x % 3 else "#f2a671")
    brush.ellipse((65, 18, 177, 125), outline="#eee2ff", width=6)
    return image


def report(compositor, frame):
    pixels = compositor.frame(frame)[0]
    return pixels, compositor.frame_reports()["sonic"]["show_effect"]["timing"]


def clean(fixture, **extra):
    data, _, _, root = fixture
    return Project(dict(data, **extra), root)


def test_snare_keeps_its_native_time_and_moves_effect_start_not_audio(fixture):
    settings = dict(source="peak", lead_seconds=.2, tail_seconds=.3)
    with (
        closing(Compositor(configured(fixture, "chromatic-shatter", timing=settings, repeats=2),
                            scene=drawing)) as impact,
        closing(Compositor(configured(fixture, "chromatic-shatter",
                                      timing=dict(settings, alignment="trigger"), repeats=2),
                            scene=drawing)) as trigger,
        closing(Compositor(clean(fixture), scene=drawing)) as plain,
    ):
        assert report(impact, 8)[1] is None
        assert report(impact, 12)[1]["phase"] == "lead"
        pixels, row = report(impact, 16)
        assert row["phase"] == "impact"
        assert row["anchor"] == "Snare"
        assert row["source_anchor_seconds"] == row["impact_source_seconds"] == .53125
        assert row["trigger_source_seconds"] == pytest.approx(.33125)
        assert row["impact_frame"] == 16
        assert pixels.tobytes() != plain.frame(16)[0].tobytes()
        assert pixels.getpixel((2, 2)) == plain.frame(16)[0].getpixel((2, 2))
        assert report(trigger, 16)[1]["phase"] == "lead"
        assert report(trigger, 22)[1]["phase"] == "impact"
        assert report(impact, 17)[1]["phase"] == "tail"
        assert report(impact, 30)[0].tobytes() == plain.frame(30)[0].tobytes()
        repeated, repeat_info = report(impact, 136)
        assert repeat_info["impact_frame"] == 136 and repeat_info["phase"] == "impact"
        assert repeated.tobytes() == pixels.tobytes() == report(impact, 16)[0].tobytes()
        assert impact.project.audio_ref == trigger.project.audio_ref
        assert impact.project.duration == trigger.project.duration
        assert impact.project.source_time(16) == trigger.project.source_time(16)


def test_iris_reveals_clean_plate_on_named_cue_and_respects_final_pipeline(fixture):
    path = fixture[3] / "cues.lrc"
    path.write_text("[00:00.30]Build\n[00:01.01]Drop\n", encoding="utf-8")
    cues = dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
    post = {"frame": [{"id": "grade", "visual": {"saturation": .65}}]}
    timing = dict(source="cue", cue_names=["Drop"], lead_seconds=.6, tail_seconds=0)
    with (
        closing(Compositor(configured(fixture, "drop-iris", timing=timing, cues=cues, post_effects=post),
                            scene=drawing)) as treated,
        closing(Compositor(clean(fixture, cues=cues, post_effects=post), scene=drawing)) as plain,
    ):
        before, stage = report(treated, 26)
        assert stage["phase"] == "lead" and before.tobytes() != plain.frame(26)[0].tobytes()
        at, stage = report(treated, 31)
        assert stage["phase"] == "impact" and stage["impact_frame"] == 31
        assert stage["source_anchor_seconds"] == 1.01 and stage["anchor"] == "Drop"
        assert at.tobytes() == plain.frame(31)[0].tobytes()
        assert report(treated, 32)[1] is None


@pytest.mark.parametrize("source", ["peak", "beat"])
def test_saved_variable_grid_with_swing_nudge_and_optional_peak_snap(fixture, source):
    path = fixture[3] / "grid.json"
    path.write_text('{"beats": [0.0, 0.6, 1.0, 1.7, 2.2, 3.0, 3.8]}', encoding="utf-8")
    clock = dict(status="estimated", authority="StemLab",
                 beat_grid=dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest()))
    options = dict(source=source, grid={"subdivision": 2, "swing": .25},
                   nudge_seconds=.01, lead_seconds=.15)
    if source == "peak":
        options["snap_to_grid"] = True
    with closing(Compositor(configured(fixture, "chromatic-shatter", timing=options, clock=clock),
                            scene=drawing)) as c:
        timing = c.layers[0].show_effect.timing
        if source == "peak":
            target = timing.impacts[0]
            assert target.anchor_seconds == .53125
            assert target.target_beat == 1.
            assert target.seconds == pytest.approx(.61)
            assert report(c, 19)[1]["phase"] == "impact"
        else:
            target = timing.impacts[1]
            assert target.target_beat == .625 and target.seconds == pytest.approx(.385)
            assert report(c, 12)[1]["phase"] == "impact"


def test_subframe_repeat_uses_absolute_presentation_frame(fixture):
    data, _, _, root = fixture
    project = configured(fixture, "chromatic-shatter", timing=dict(source="peak"))
    shortened = Project(dict(project.data, audio=dict(data["audio"], end_sample=8100, repeats=2)), root)
    with closing(Compositor(shortened, scene=drawing)) as c:
        assert report(c, 16)[1]["phase"] == "impact"
        assert report(c, 46)[1]["phase"] == "lead"
        assert report(c, 47)[1]["phase"] == "impact"
        assert report(c, 48)[1]["phase"] == "tail"


@pytest.mark.parametrize("size", [(83, 135), (212, 84)])
def test_caustics_band_groups_change_actual_artwork(size):
    from PIL import Image

    plate = drawing(Image.new("RGBA", size, "#263457"), None)
    args = ("spectral-caustics-artwork", size, plate, .6, .9)
    palette = ((77, 239, 240), (213, 191, 245), (180, 197, 255))
    options = (palette, 20, dict(amount=.8, phase=.3, density=.6, speed=.4), None)
    dry = render_impact(*args, (0., 0., 0.), *options)
    low = render_impact(*args, (.9, 0., 0.), *options)
    high = render_impact(*args, (0., 0., .9), *options)
    assert len({dry.tobytes(), low.tobytes(), high.tobytes(), plate.tobytes()}) == 4


@pytest.mark.parametrize(("timing", "error"), [
    ({"source": "wall"}, "peak, beat or cue"),
    ({"nudge_seconds": float("inf")}, "must be finite"),
    ({"source": "beat", "snap_to_grid": False}, "peak or cue"),
    ({"source": "cue", "cue_names": ["Drop", "Drop"]}, "unique exact cue names"),
    ({"source": "peak", "grid": {}}, "requires beat source"),
    ({"lead_seconds": -0.1}, "outside"),
])
def test_timing_validation(fixture, timing, error):
    with pytest.raises(ValueError, match=error):
        Compositor(configured(fixture, "chromatic-shatter", timing=timing))


def test_isolated_provider_configuration_refuses_to_duplicate_backdrop(fixture):
    project = configured(fixture, "chromatic-shatter", timing={"source": "peak"},
                         layer_animations={"layer:sonic": {"x": 4}})
    with pytest.raises(ValueError, match="cannot be isolated"):
        Compositor(project)


def test_shatter_rejoins_cleanly_on_chosen_beat_not_a_fixed_tail(fixture):
    timing = dict(source="peak", lead_seconds=.2, rejoin_grid={"every_beats": 2})
    with (
        closing(Compositor(configured(fixture, "chromatic-shatter", timing=timing),
                            scene=drawing)) as shatter,
        closing(Compositor(clean(fixture), scene=drawing)) as plain,
    ):
        before, hit = report(shatter, 29)
        assert hit["rejoin_source_seconds"] == pytest.approx(1.)
        assert hit["phase"] == "tail" and hit["locked_rejoin"]
        assert before.tobytes() != plain.frame(29)[0].tobytes()
        joined, hit = report(shatter, 30)
        assert hit["phase"] == "rejoin" and hit["rejoin_frame"] == 30
        assert joined.tobytes() == plain.frame(30)[0].tobytes()


def tempo_fixture(fixture, labels="[00:01.400]Drop\n"):
    root = fixture[3]
    grid = root / "variable-impacts.json"
    grid.write_text('{"beats": [0, 0.8, 1.4, 1.7, 2.5, 3.5]}', encoding="utf-8")
    cues = root / "variable-impacts.lrc"
    cues.write_text(labels, encoding="utf-8")

    def ref(path):
        return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())

    return dict(clock=dict(status="estimated", authority="StemLab", beat_grid=ref(grid)), cues=ref(cues))


@pytest.mark.parametrize("mode", ["light-relay", "accordion-fold"])
def test_artwork_beats_follow_both_sides_of_tempo_changes(fixture, mode):
    pins = tempo_fixture(fixture)
    timing = dict(source="cue", cue_names=["Drop"], lead_beats=1.5, tail_beats=1.5)
    with (
        closing(Compositor(configured(fixture, mode, timing=timing, **pins), scene=drawing)) as treatment,
        closing(Compositor(clean(fixture, **pins), scene=drawing)) as baseline,
    ):
        _, lead = report(treatment, 24)
        assert lead["trigger_source_seconds"] == pytest.approx(.4)
        assert lead["phase"] == "lead" and lead["progress"] == pytest.approx(1/3)
        impact, hit = report(treatment, 42)
        assert hit["phase"] == "impact" and hit["impact_frame"] == 42
        assert hit["source_anchor_seconds"] == 1.4 and hit["impact_source_beat"] == pytest.approx(2)
        assert impact.tobytes() != baseline.frame(42)[0].tobytes()
        _, tail = report(treatment, 51)
        assert tail["phase"] == "tail" and tail["progress"] == pytest.approx(2/3)
        assert tail["rejoin_source_seconds"] == pytest.approx(2.1)
        assert report(treatment, 63)[0].tobytes() == baseline.frame(63)[0].tobytes()
        assert report(treatment, 42)[0].tobytes() == impact.tobytes()


def test_beat_lead_trigger_alignment_keeps_nudged_off_grid_anchor(fixture):
    pins = tempo_fixture(fixture, "[00:00.810]Drop\n")
    timing = dict(source="cue", cue_names=["Drop"], alignment="trigger",
                  lead_beats=1.5, tail_seconds=.15, nudge_seconds=.05)
    with closing(Compositor(configured(fixture, "accordion-fold", timing=timing, **pins),
                            scene=drawing)) as treatment:
        _, row = report(treatment, 47)
        assert row["phase"] == "lead"
        assert row["source_anchor_seconds"] == .81
        assert row["trigger_source_seconds"] == pytest.approx(.86)
        assert row["impact_source_seconds"] == pytest.approx(1.58)
        assert row["rejoin_source_seconds"] == pytest.approx(1.73)
        assert report(treatment, 49)[1]["phase"] == "tail"


@pytest.mark.parametrize(("settings", "error"), [
    ({"lead_seconds": .3, "lead_beats": .5}, "lead_beats or lead_seconds"),
    ({"tail_seconds": .3, "tail_beats": .5}, "tail_beats or tail_seconds"),
    ({"rejoin_grid": {}, "tail_beats": .5}, "rejoin_grid, tail_beats or tail_seconds"),
    ({"lead_beats": -1}, "outside"),
])
def test_beat_and_wall_clock_controls_do_not_conflict(fixture, settings, error):
    with pytest.raises(ValueError, match=error):
        Compositor(configured(fixture, "chromatic-shatter", timing=dict(source="peak", **settings)))
