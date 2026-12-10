"""Artwork and source timing regression tests through the normal compositor."""

from contextlib import closing
from hashlib import sha256

from PIL import ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_artwork_encores import ENCORE_MODES
from framerudiments.sonic_artwork_studio import STUDIO_MODES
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


def test_artwork_impact_renderer_names_are_unique():
    from framerudiments.sonic_pack_impact import IMPACT_MODES, PULSE_IMPACT_MODES

    assert len(IMPACT_MODES) == len(set(IMPACT_MODES))
    assert PULSE_IMPACT_MODES <= set(IMPACT_MODES)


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


@pytest.mark.parametrize("mode", ["chromatic-shatter", "tape-splice"])
def test_peak_artwork_rejoins_cleanly_on_chosen_beat_not_a_fixed_tail(fixture, mode):
    timing = dict(source="peak", lead_seconds=.2, rejoin_grid={"every_beats": 2})
    with (
        closing(Compositor(configured(fixture, mode, timing=timing), scene=drawing)) as shatter,
        closing(Compositor(clean(fixture), scene=drawing)) as plain,
    ):
        before, hit = report(shatter, 29)
        assert hit["rejoin_source_seconds"] == pytest.approx(1.)
        assert hit["phase"] == "tail" and hit["locked_rejoin"]
        assert before.tobytes() != plain.frame(29)[0].tobytes()
        joined, hit = report(shatter, 30)
        assert hit["phase"] == "rejoin" and hit["rejoin_frame"] == 30
        assert joined.tobytes() == plain.frame(30)[0].tobytes()


def test_beat_rejoin_still_rejects_other_impact_modes(fixture):
    with pytest.raises(ValueError, match="applies only to Chromatic Shatter and Tape Splice"):
        Compositor(configured(fixture, "pendulum-lens", timing={"source": "peak", "rejoin_grid": {}}))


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


@pytest.mark.parametrize("mode", ["orbital-squeeze", "relief-stamp"])
def test_held_pose_uses_live_plate_and_recovers_from_the_release_cue(fixture, mode):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.720]Release\n")
    timing = dict(source="cue", cue_names=["Drop"], lead_beats=.5, tail_beats=.75,
                  release_cue_names=["Release"])

    def moving(image, ctx):
        drawing(image, ctx)
        x = 28 + ctx.frame % 21
        ImageDraw.Draw(image).rectangle((x, 50, x+8, 64), fill="#fcea83")
        return image

    with (
        closing(Compositor(configured(fixture, mode, timing=timing, **pins), scene=moving)) as comp,
        closing(Compositor(clean(fixture, **pins), scene=moving)) as untouched,
    ):
        _, hit = report(comp, 42)
        assert hit["phase"] == "impact" and hit["release_cue"] == "Release"
        assert hit["release_frame"] == 52 and hit["release_source_seconds"] == 1.72
        held1, _ = report(comp, 44)
        held2, row = report(comp, 51)
        assert row["phase"] == "hold"
        assert held1.tobytes() != held2.tobytes() != untouched.frame(51)[0].tobytes()
        _, row = report(comp, 52)
        assert row["phase"] == "release" and row["progress"] == 0
        _, row = report(comp, 60)
        assert row["phase"] == "tail" and row["progress"] == pytest.approx(.35/.75)
        assert row["rejoin_source_seconds"] == pytest.approx(2.32)
        assert report(comp, 70)[0].tobytes() == untouched.frame(70)[0].tobytes()
        assert report(comp, 51)[0].tobytes() == held2.tobytes()


@pytest.mark.parametrize("zero_tail", [{"tail_beats": 0}, {"tail_seconds": 0}])
def test_release_cue_with_zero_tail_is_a_clean_cut(fixture, zero_tail):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Release\n")
    timing = dict(source="cue", cue_names=["Drop"], release_cue_names=["Release"], **zero_tail)
    with (
        closing(Compositor(configured(fixture, "relief-stamp", timing=timing, **pins),
                            scene=drawing)) as comp,
        closing(Compositor(clean(fixture, **pins), scene=drawing)) as untreated,
    ):
        assert report(comp, 50)[1]["phase"] == "hold"
        pixels, row = report(comp, 51)
        assert row["phase"] == "release" and row["progress"] == 1
        assert pixels.tobytes() == untreated.frame(51)[0].tobytes()
        assert report(comp, 52)[1] is None


def test_new_impact_supersedes_hold_and_no_release_carries_into_repeat(fixture):
    pins = tempo_fixture(fixture, "[00:00.200]Release\n[00:01.400]Drop\n[00:01.600]Drop\n")
    timing = dict(source="cue", cue_names=["Drop"], release_cue_names=["Release"])
    with closing(Compositor(configured(fixture, "orbital-squeeze", timing=timing, repeats=2, **pins),
                            scene=drawing)) as comp:
        assert report(comp, 45)[1]["phase"] == "hold"
        assert report(comp, 48)[1]["source_anchor_seconds"] == 1.6
        row = report(comp, 119)[1]
        assert row["phase"] == "hold" and row["release_frame"] is None
        assert report(comp, 120)[1] is None


def test_unknown_release_cue_and_conflicting_rejoin_are_rejected(fixture):
    pins = tempo_fixture(fixture)
    with pytest.raises(ValueError, match="must exist in the pinned cue file"):
        Compositor(configured(fixture, "relief-stamp", timing={"release_cue_names": ["Missing"]}, **pins))
    with pytest.raises(ValueError, match="release_cue_names or rejoin_grid"):
        Compositor(configured(fixture, "chromatic-shatter",
                              timing={"release_cue_names": ["Drop"], "rejoin_grid": {}}, **pins))


def test_nudged_recorded_peak_holds_until_first_named_release_without_moving_it(fixture):
    pins = tempo_fixture(fixture, "[00:00.300]Release\n[00:00.900]Lift\n[00:01.000]Release\n")
    timing = dict(source="peak", nudge_seconds=.025, tail_seconds=.1,
                  release_cue_names=["Release", "Lift"])
    with closing(Compositor(configured(fixture, "chromatic-shatter", timing=timing, **pins),
                            scene=drawing)) as comp:
        _, row = report(comp, 17)
        assert row["phase"] == "impact"
        assert row["source_anchor_seconds"] == .53125
        assert row["impact_source_seconds"] == pytest.approx(.55625)
        assert row["release_cue"] == "Lift" and row["release_source_seconds"] == .9
        assert report(comp, 26)[1]["phase"] == "hold"
        assert report(comp, 27)[1]["phase"] == "release"
        assert report(comp, 30)[1] is None


@pytest.mark.parametrize("mode", ["darkroom-sweep", "prismatic-outline"])
def test_recovery_counts_back_from_clean_cue_through_tempo_change(fixture, mode):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:02.100]Clean\n")
    timing = dict(source="cue", cue_names=["Drop"], clear_cue_names=["Clean"], tail_beats=1)
    with (
        closing(Compositor(configured(fixture, mode, timing=timing, **pins), scene=drawing)) as comp,
        closing(Compositor(clean(fixture, **pins), scene=drawing)) as untreated,
    ):
        _, hit = report(comp, 42)
        assert hit["phase"] == "impact" and hit["clear_cue"] == "Clean"
        assert hit["clear_frame"] == 63 and hit["clear_source_seconds"] == 2.1
        assert hit["release_source_seconds"] == pytest.approx(1.55)
        assert report(comp, 46)[1]["phase"] == "hold"
        assert report(comp, 47)[1]["phase"] == "release"
        mid, tail = report(comp, 51)
        assert tail["phase"] == "tail" and tail["progress"] == pytest.approx(.5)
        assert mid.tobytes() != untreated.frame(51)[0].tobytes()
        cleared, row = report(comp, 63)
        assert row["phase"] == "clear"
        assert cleared.tobytes() == untreated.frame(63)[0].tobytes()
        assert report(comp, 64)[1] is None
        assert report(comp, 51)[0].tobytes() == mid.tobytes()


def test_clear_shortens_long_tail_to_fit_and_does_not_move_impact(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.500]Clean\n")
    timing = dict(source="cue", cue_names=["Drop"], clear_cue_names=["Clean"], tail_beats=4)
    with closing(Compositor(configured(fixture, "prismatic-outline", timing=timing, **pins),
                            scene=drawing)) as comp:
        _, impact = report(comp, 42)
        assert impact["phase"] == "impact" and impact["release_source_seconds"] == 1.4
        _, tail = report(comp, 43)
        assert tail["phase"] == "tail" and tail["progress"] == pytest.approx(1/3)
        assert report(comp, 45)[1]["phase"] == "clear"


@pytest.mark.parametrize("tail", [{"tail_seconds": 0}, {"tail_beats": 0}])
def test_clear_can_cut_to_neutral_without_recovery(fixture, tail):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Clean\n")
    timing = dict(source="cue", cue_names=["Drop"], clear_cue_names=["Clean"], **tail)
    with (
        closing(Compositor(configured(fixture, "darkroom-sweep", timing=timing, **pins),
                            scene=drawing)) as comp,
        closing(Compositor(clean(fixture, **pins), scene=drawing)) as untreated,
    ):
        assert report(comp, 50)[1]["phase"] == "hold"
        cleared, row = report(comp, 51)
        assert row["phase"] == "clear" and row["release_frame"] is None
        assert cleared.tobytes() == untreated.frame(51)[0].tobytes()


def test_clear_requires_a_pinned_cue_and_excludes_other_recovery_anchors(fixture):
    pins = tempo_fixture(fixture)
    with pytest.raises(ValueError, match="Choose clear_cue_names"):
        Compositor(configured(fixture, "chromatic-shatter",
                              timing=dict(clear_cue_names=["Drop"], rejoin_grid={}), **pins))
    with pytest.raises(ValueError, match="must exist in the pinned cue file"):
        Compositor(configured(fixture, "prismatic-outline", timing={"clear_cue_names": ["Clean"]}, **pins))


def paired_timing(**extra):
    return dict(source="cue", cue_names=["Drop"], release_cue_names=["Release"], clear_cue_names=["Clean"],
                lead_beats=.5, **extra)


@pytest.mark.parametrize(("clock", "fraction"), [("beats", .4), ("seconds", .2)])
@pytest.mark.parametrize("mode", ["chromatic-refocus", "mirror-cascade", "photon-weave", "turbine-glass",
                                  "rain-glass", "risograph-bloom", "elastic-tiles", "orbit-imprints",
                                  "louver-flip", "pendulum-lens", "frost-bloom", "holographic-foil",
                                  "signal-stitches", "aurora-cutout", "gobo-orbit", "paper-shadow-stack",
                                  "collage-peel", "ink-drift", "tidal-mirror", "prism-current", "radial-punch"])
def test_paired_cues_keep_three_anchors_and_choose_the_clock_between_them(fixture, clock, fraction, mode):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.600]Release\n[00:02.100]Clean\n")
    with (
        closing(Compositor(configured(fixture, mode, timing=paired_timing(recovery_clock=clock), **pins),
                            scene=drawing)) as comp,
        closing(Compositor(clean(fixture, **pins), scene=drawing)) as untouched,
    ):
        pixels, hit = report(comp, 42)
        assert hit["phase"] == "impact" and hit["clear_frame"] == 63
        assert pixels.tobytes() != untouched.frame(42)[0].tobytes()
        assert report(comp, 47)[1]["phase"] == "hold"
        _, release = report(comp, 48)
        assert release["phase"] == "release" and release["release_cue"] == "Release"
        assert release["release_source_seconds"] == 1.6 and release["progress"] == 0
        _, tail = report(comp, 51)
        assert tail["phase"] == "tail" and tail["progress"] == pytest.approx(fraction)
        restored, row = report(comp, 63)
        assert row["phase"] == "clear" and row["clear_cue"] == "Clean"
        assert restored.tobytes() == untouched.frame(63)[0].tobytes()
        assert report(comp, 42)[0].tobytes() == pixels.tobytes()
        assert comp.layers[0].show_effect.timing.evidence["recovery_clock"] == clock


def test_paired_timing_does_not_borrow_release_from_after_the_first_clean(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.500]Clean\n[00:01.700]Release\n[00:02.000]Clean\n")
    with closing(Compositor(configured(fixture, "chromatic-refocus", timing=paired_timing(), **pins),
                            scene=drawing)) as treatment:
        _, before = report(treatment, 44)
        assert before["phase"] == "hold" and before["release_cue"] is None
        _, cleared = report(treatment, 45)
        assert cleared["phase"] == "clear" and cleared["clear_source_seconds"] == 1.5
        assert report(treatment, 51)[1] is None


def test_paired_timing_without_later_clean_holds_to_cut(fixture):
    pins = tempo_fixture(fixture, "[00:00.800]Clean\n[00:01.400]Drop\n[00:01.700]Release\n")
    with closing(Compositor(configured(fixture, "chromatic-refocus", timing=paired_timing(), repeats=2,
                                      **pins), scene=drawing)) as treatment:
        _, held = report(treatment, 119)
        assert held["phase"] == "hold" and held["release_frame"] is None and held["clear_frame"] is None
        assert report(treatment, 120)[1] is None
        assert report(treatment, 162)[1]["phase"] == "impact"


@pytest.mark.parametrize(("settings", "error"), [
    ({"tail_beats": 1.0}, "define the tail"),
    ({"tail_seconds": .2}, "define the tail"),
    ({"recovery_clock": "temporal"}, "beats or seconds"),
    ({"clear_cue_names": ["Release"]}, "must be distinct"),
])
def test_paired_endpoints_reject_competing_durations_and_ambiguous_labels(fixture, settings, error):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.600]Release\n[00:02.100]Clean\n")
    with pytest.raises(ValueError, match=error):
        Compositor(configured(fixture, "chromatic-refocus", timing=dict(paired_timing(), **settings), **pins))


@pytest.mark.parametrize("mode", ["mirror-cascade", "photon-weave", "rain-glass", "risograph-bloom",
                                  "elastic-tiles", "orbit-imprints", "louver-flip", "pendulum-lens", "frost-bloom", "holographic-foil",
                                  "signal-stitches", "aurora-cutout", "gobo-orbit", "paper-shadow-stack",
                                  "collage-peel", "ink-drift", "tidal-mirror", "prism-current", "radial-punch", "tape-splice", "wire-relief", "facet-mosaic", "spiral-tunnel", "halo-eclipse", "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print", "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts", *ENCORE_MODES, *STUDIO_MODES])
def test_sampled_artwork_responds_to_spectrum_and_keeps_alpha(mode):
    from PIL import Image

    from framerudiments.sonic_pack_impact import render_impact

    size = (79, 109)  # Crosses a render stripe boundary, in portrait.
    plate = Image.new("RGBA", size)
    plate.putdata([((x*7) % 256, y*3 % 256, (x*y) % 256, 194 if x > 15 else 0)
                   for y in range(size[1]) for x in range(size[0])])
    hidden = plate.copy()
    hidden.paste((255, 255, 255, 0), (0, 0, 16, size[1]))
    palette = [(73, 36, 255, 255), (255, 87, 99, 255), (95, 245, 255, 255), (255, 245, 190, 255)]
    controls = dict(amount=1, phase=.19, density=.48, speed=.65)
    impact = dict(phase="impact", progress=0, strength=1)

    def render(live=plate, bands=(0, 0, 0), seed=21, timing=impact):
        return render_impact(mode, size, live, 4, 7, bands, palette, seed, controls, timing)

    still = render()
    assert still.getchannel("A").tobytes() == plate.getchannel("A").tobytes()
    assert still.tobytes() != plate.tobytes()
    assert still.tobytes() == render().tobytes()
    assert still.tobytes() != render(bands=(1, .4, 1)).tobytes()
    if mode in ("signal-stitches", "aurora-cutout", "gobo-orbit", "paper-shadow-stack", "collage-peel", "ink-drift",
                "tidal-mirror", "prism-current", "radial-punch", "tape-splice", "wire-relief", "facet-mosaic", "spiral-tunnel", "halo-eclipse", "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print", "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts", *ENCORE_MODES, *STUDIO_MODES):
        # Each band must have its own visible effect, not just the all-band mix.
        bass, mids, highs = (render(bands=tuple(1. if k == i else 0. for k in range(3))).tobytes()
                             for i in range(3))
        assert len({still.tobytes(), bass, mids, highs}) == 4
    assert still.tobytes() != render(seed=22).tobytes()
    assert still.tobytes() != render(live=plate.transpose(Image.Transpose.FLIP_TOP_BOTTOM)).tobytes()
    assert still.convert("RGBa").tobytes() == render(live=hidden).convert("RGBa").tobytes()
    assert render(timing=dict(impact, phase="clear")) is plate


@pytest.mark.parametrize("lead", [{"lead_beats": .5}, {"lead_seconds": .2}])
@pytest.mark.parametrize("mode", ["turbine-glass", "elastic-tiles", "orbit-imprints", "holographic-foil", "aurora-cutout",
                                  "gobo-orbit", "paper-shadow-stack", "collage-peel", "ink-drift", "tidal-mirror", "prism-current", "wire-relief", "facet-mosaic", "spiral-tunnel", "halo-eclipse", "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print", "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts", *ENCORE_MODES, *STUDIO_MODES])
def test_kinetic_artwork_cycles_on_variable_beats_without_carry_into_repeat(fixture, lead, mode):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:02.700]Release\n[00:03.300]Clean\n")
    timing = paired_timing()
    del timing["lead_beats"]
    timing.update(lead)
    with (
        closing(Compositor(configured(fixture, mode, repeats=2,
                                      timing=dict(timing, pulse_period_beats=1), **pins), scene=drawing)) as moving,
        closing(Compositor(configured(fixture, mode,
                                      timing=dict(timing, pulse_period_beats=0), **pins), scene=drawing)) as still,
    ):
        on_hit, hit = report(moving, 42)
        assert hit["pulse_phase"] == 0
        for frame, expected in ((46, 4/9), (51, 0), (63, .5), (75, 0)):
            pixels, state = report(moving, frame)
            phase = state["pulse_phase"]
            assert min(abs(phase-expected), abs(phase-expected-1)) < 1e-9
            assert state["phase"] == "hold"
            frozen, frozen_state = report(still, frame)
            assert frozen_state["pulse_phase"] == 0
            if expected != 0:
                assert pixels.tobytes() != frozen.tobytes()
            else:
                assert pixels.tobytes() == frozen.tobytes()
        repeated, event = report(moving, 162)
        assert event["pulse_phase"] == 0 and event["impact_frame"] == 162
        assert repeated.tobytes() == on_hit.tobytes() == report(moving, 42)[0].tobytes()


@pytest.mark.parametrize("clock,fraction", [("beats", .4), ("seconds", .2)])
def test_lead_and_recovery_curves_move_artwork_not_cue_frames(fixture, clock, fraction):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.600]Release\n[00:02.100]Clean\n")
    timing = paired_timing(recovery_clock=clock)
    shaped = dict(timing, lead_curve=[[0, 0], [.5, .1], [1, 1]],
                  recovery_curve=[[0, 0], [.5, .1], [1, 1]])
    with (
        closing(Compositor(configured(fixture, "turbine-glass", timing=timing, **pins), scene=drawing)) as default,
        closing(Compositor(configured(fixture, "turbine-glass", timing=shaped, **pins), scene=drawing)) as altered,
        closing(Compositor(clean(fixture, **pins), scene=drawing)) as untreated,
    ):
        for frame, phase in [(38, "lead"), (42, "impact"), (45, "hold"),
                             (48, "release"), (51, "tail"), (63, "clear")]:
            left, a = report(default, frame)
            right, b = report(altered, frame)
            assert a["phase"] == b["phase"] == phase
            assert (a["progress"], a["pulse_phase"]) == (b["progress"], b["pulse_phase"])
            assert a["render_progress"] == a["progress"]
            assert (b["impact_frame"], b["release_frame"], b["clear_frame"]) == (42, 48, 63)
            if phase in ("lead", "tail"):
                assert 0 < b["render_progress"] < b["progress"] < 1
                assert left.tobytes() != right.tobytes()
                if phase == "tail":
                    assert b["progress"] == pytest.approx(fraction)
                    assert b["render_progress"] == pytest.approx(fraction * .2)
            else:
                assert a["render_progress"] == b["render_progress"]
                assert left.tobytes() == right.tobytes()
            if phase == "clear":
                assert right.tobytes() == untreated.frame(frame)[0].tobytes()
        assert report(altered, 51)[1]["render_progress"] == pytest.approx(fraction * .2)


def test_progress_curve_allows_pause_and_reversal_between_fixed_endpoints():
    from framerudiments.sonic_impact_timing import _ProgressCurve

    curve = _ProgressCurve.parse([[0, 0], [.2, .7], [.4, .7], [.6, .4], [1, 1]], "lead_curve")
    assert curve.sample(0) == 0
    assert curve.sample(.3) == pytest.approx(.7)
    assert curve.sample(.5) == pytest.approx(.55)
    assert curve.sample(1) == 1


@pytest.mark.parametrize("bad,error", [
    (None, "time, progress"),
    ([[0, 0], [1, .9]], "start at"),
    ([[0, 0], [.5, .4], [.5, .5], [1, 1]], "strictly increasing"),
    ([[0, 0], [.5, 1.1], [1, 1]], "outside"),
    ([[0, 0], [.5, False], [1, 1]], "finite"),
])
def test_bad_impact_curve_fails_project_validation(fixture, bad, error):
    with pytest.raises(ValueError, match=error):
        Compositor(configured(fixture, "turbine-glass", timing={"recovery_curve": bad}))


def test_pulse_swing_moves_the_offbeat_not_the_next_beat_on_variable_tempo(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:02.700]Release\n[00:03.300]Clean\n")
    timing = paired_timing(pulse_period_beats=.5)
    with (
        closing(Compositor(configured(fixture, "elastic-tiles", timing=timing, **pins), scene=drawing)) as straight,
        closing(Compositor(configured(fixture, "elastic-tiles", repeats=2,
                                      timing=dict(timing, pulse_swing=1/3), **pins), scene=drawing)) as swung,
    ):
        for frame, phases in ((42, (0, 0)), (47, (1/9, 5/6)), (50, (7/9, 2/3)),
                              (51, (0, 0)), (63, (0, .75)), (75, (0, 0))):
            base, a = report(straight, frame)
            moved, b = report(swung, frame)
            assert a["phase"] == b["phase"]
            assert (a["impact_frame"], a["release_frame"], a["clear_frame"]) == (
                b["impact_frame"], b["release_frame"], b["clear_frame"]
            )
            for state, expected in zip((a, b), phases, strict=True):
                phase = state["pulse_phase"]
                assert min(abs(phase-expected), abs(phase-expected-1)) < 1e-9
                assert state["render_pulse_phase"] == phase
            assert (base.tobytes() == moved.tobytes()) == (phases[0] == phases[1])
        first, second = report(swung, 47), report(swung, 167)
        assert second[1]["pulse_phase"] == first[1]["pulse_phase"]
        assert second[0].tobytes() == first[0].tobytes()


def test_pulse_curve_changes_visual_phase_without_rescheduling_pulses(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:02.700]Release\n[00:03.300]Clean\n")
    timing = paired_timing(pulse_swing=1/3, pulse_period_beats=1)
    shaped = dict(timing, pulse_curve=[[0, 0], [.5, .1], [1, 1]])
    with (
        closing(Compositor(configured(fixture, "orbit-imprints", timing=timing, **pins), scene=drawing)) as base,
        closing(Compositor(configured(fixture, "orbit-imprints", timing=shaped, **pins), scene=drawing)) as sculpted,
    ):
        for frame in (38, 42, 48, 75):
            a, x = report(base, frame)
            b, y = report(sculpted, frame)
            assert x["phase"] == y["phase"] and x["pulse_phase"] == y["pulse_phase"]
            assert (a.tobytes() == b.tobytes()) == (frame in (42, 75))
            if frame == 48:
                assert y["pulse_phase"] == pytest.approx(.5)
                assert y["render_pulse_phase"] == pytest.approx(.1)


def test_swing_pair_is_well_defined_on_both_sides_of_impact():
    from framerudiments.sonic_impact_timing import _pulse_progress

    assert _pulse_progress(-1/6, .5, 1/3) == pytest.approx(.5)
    assert _pulse_progress(0, .5, 1/3) == 0
    assert _pulse_progress(2/3, .5, 1/3) == pytest.approx(0)
    assert _pulse_progress(5/6, .5, 1/3) == pytest.approx(.5)
    assert _pulse_progress(1, .5, 1/3) == 0


@pytest.mark.parametrize(("fields", "message"), [
    ({"pulse_swing": .5}, "Impact pulse swing"),
    ({"pulse_swing": -.01}, "Impact pulse swing"),
    ({"pulse_curve": [[0, .25], [1, 1]]}, "start at"),
])
def test_invalid_pulse_movement_settings_are_rejected(fixture, fields, message):
    with pytest.raises(ValueError, match=message):
        Compositor(configured(fixture, "elastic-tiles", timing=fields))


def test_pulse_rate_cues_freeze_resume_and_repeat_without_phase_jumps(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.500]Freeze\n[00:01.700]Double\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    timing = paired_timing(pulse_rate_cues={"Freeze": 0, "Double": 2})
    p = configured(fixture, "orbit-imprints", timing=timing, repeats=2, **pins)
    p.data["layers"][0]["show_effect"]["reactive"] = False
    with closing(Compositor(p, scene=drawing)) as comp:
        frozen, first = report(comp, 45)
        assert first["pulse_rate"] == 0 and first["pulse_rate_cue"] == "Freeze"
        assert first["pulse_rate_source_seconds"] == 1.5
        assert first["pulse_phase"] == pytest.approx(1/3)
        for frame in range(45, 52):
            pixels, state = report(comp, frame)
            assert pixels.tobytes() == frozen.tobytes()
            assert state["pulse_phase"] == first["pulse_phase"]
        resumed = report(comp, 51)[1]
        assert resumed["pulse_rate"] == 2 and resumed["pulse_rate_cue"] == "Double"
        advanced, later = report(comp, 57)
        assert later["pulse_phase"] == pytest.approx(5/6)
        assert advanced.tobytes() != frozen.tobytes()
        assert report(comp, 99)[1]["phase"] == "clear"
        repeated, state = report(comp, 177)
        assert repeated.tobytes() == advanced.tobytes()
        assert state["pulse_phase"] == later["pulse_phase"]
        assert report(comp, 57)[0].tobytes() == advanced.tobytes()
        assert report(comp, 162)[1]["pulse_rate"] == 1


def test_rate_changes_do_not_bleed_between_activations(fixture):
    pins = tempo_fixture(fixture, "[00:00.800]Drop\n[00:00.900]Freeze\n"
                         "[00:01.400]Drop\n[00:01.700]Double\n[00:02.700]Release\n[00:03.300]Clean\n")
    timing = paired_timing(pulse_swing=1/3, pulse_period_beats=.5, pulse_rate_cues={"Freeze": 0, "Double": 2})
    with closing(Compositor(configured(fixture, "elastic-tiles", timing=timing, **pins), scene=drawing)) as comp:
        _, first = report(comp, 37)
        assert first["pulse_rate"] == 0 and first["pulse_rate_cue"] == "Freeze"
        _, second = report(comp, 42)
        assert second["pulse_rate"] == 1 and second["pulse_rate_cue"] is None and second["pulse_phase"] == 0
        _, resumed = report(comp, 51)
        assert resumed["pulse_rate"] == 2 and resumed["pulse_phase"] == 0


@pytest.mark.parametrize(("extra", "message"), [
    ({"pulse_rate_cues": {"Unknown": 1}}, "pinned cue file"),
    ({"pulse_rate_cues": {"Freeze": -1}}, "outside"),
    ({"pulse_rate_cues": {"Freeze": 0}, "pulse_period_beats": 0}, "nonzero pulse_period_beats"),
    ({"pulse_rate_cues": ["Freeze"]}, "must map exact cue names"),
    ({"pulse_rate": True}, "must be finite"),
])
def test_bad_pulse_rate_tracks_are_rejected(fixture, extra, message):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.500]Freeze\n")
    with pytest.raises(ValueError, match=message):
        Compositor(configured(fixture, "elastic-tiles", timing={"source": "cue", "cue_names": ["Drop"], **extra},
                              **pins))


@pytest.mark.parametrize(("easing", "mid_phase"), [("linear", .75), ("smoothstep", .6875)])
def test_named_pulse_rate_ramp_integrates_the_tempo_map(fixture, easing, mid_phase):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Accelerate\n[00:02.500]Lock\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    timing = paired_timing(pulse_rate_cues={"Accelerate": dict(rate=3, end_cue="Lock", easing=easing)})
    with closing(Compositor(configured(fixture, "orbit-imprints", timing=timing, repeats=2, **pins),
                            scene=drawing)) as comp:
        middle, state = report(comp, 63)
        assert state["pulse_rate"] == 2 and state["pulse_rate_target"] == 3
        assert state["pulse_rate_progress"] == .5 and state["pulse_phase"] == pytest.approx(mid_phase)
        start = report(comp, 51)[1]
        assert start["pulse_rate"] == 1 and start["pulse_phase"] == 0
        assert start["pulse_rate_cue"] == "Accelerate" and start["pulse_rate_end_cue"] == "Lock"
        assert start["pulse_rate_end_source_seconds"] == 2.5
        lock = report(comp, 75)[1]
        assert lock["pulse_rate"] == 3 and lock["pulse_rate_progress"] == 1 and lock["pulse_phase"] == 0
        repeat, repeated = report(comp, 183)
        assert repeat.tobytes() == middle.tobytes()
        assert repeated["pulse_rate"] == state["pulse_rate"] and repeated["pulse_phase"] == state["pulse_phase"]
        assert report(comp, 63)[0].tobytes() == middle.tobytes()


def test_beat_duration_retargeting_inherits_instantaneous_rate_and_phase(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Accelerate\n[00:02.100]Brake\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    acceleration = {"Accelerate": dict(rate=3, transition_beats=1)}
    brake = dict(rate=0, transition_beats=.5)
    original = configured(fixture, "elastic-tiles", timing=paired_timing(pulse_rate_cues=acceleration), **pins)
    changed = configured(fixture, "elastic-tiles",
                         timing=paired_timing(pulse_rate_cues={**acceleration, "Brake": brake}), **pins)
    with closing(Compositor(original, scene=drawing)) as baseline, closing(Compositor(changed, scene=drawing)) as comp:
        a, before = report(baseline, 63)
        b, redirected = report(comp, 63)
        assert a.tobytes() == b.tobytes()
        assert before["pulse_phase"] == redirected["pulse_phase"] == .75
        assert before["pulse_rate"] == redirected["pulse_rate"] == 2
        assert redirected["pulse_rate_progress"] == 0 and redirected["pulse_rate_target"] == 0
        assert redirected["pulse_rate_cue"] == "Brake"
        done = report(comp, 75)[1]
        assert done["pulse_phase"] == .25 and done["pulse_rate"] == 0 and done["pulse_rate_progress"] == 1
        assert report(comp, 80)[1]["pulse_phase"] == .25


def test_named_rate_ramp_ignores_target_beyond_clean(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Accelerate\n[00:02.700]Release\n"
                         "[00:03.300]Clean\n[00:03.500]Next Lock\n")
    t = paired_timing(pulse_rate_cues={"Accelerate": {"rate": 3, "end_cue": "Next Lock"}})
    with closing(Compositor(configured(fixture, "elastic-tiles", timing=t, **pins), scene=drawing)) as comp:
        state = report(comp, 70)[1]
        assert state["pulse_rate"] == 1 and state["pulse_rate_cue"] is None


@pytest.mark.parametrize(("change", "message"), [
    ({"rate": 2, "end_cue": "Lock", "transition_beats": .5}, "choose transition_beats or end_cue"),
    ({"rate": 2, "end_cue": "Missing"}, "must exist in the pinned cue file"),
    ({"rate": 2, "end_cue": None}, "exact cue name"),
    ({"rate": 2, "transition_beats": -1}, "outside"),
    ({"rate": 2, "easing": "bounce"}, "easing must be"),
])
def test_invalid_rate_ramps_fail_validation(fixture, change, message):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Accelerate\n[00:02.300]Lock\n")
    with pytest.raises(ValueError, match=message):
        Compositor(configured(fixture, "elastic-tiles", timing={"source": "cue", "cue_names": ["Drop"],
                                                               "pulse_rate_cues": {"Accelerate": change}}, **pins))


@pytest.mark.parametrize("mode", ["orbit-imprints", "louver-flip", "pendulum-lens"])
def test_pulse_pose_lock_lands_at_first_native_frame_without_retiming(fixture, mode):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.150]Lock\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    t = paired_timing(pulse_swing=1/3, pulse_period_beats=.5,
                      pulse_rate_cues={"Steer": dict(rate=2, transition_beats=.6)})
    pose = {"Steer": dict(phase=.25, end_cue="Lock")}
    p = configured(fixture, mode, timing=dict(t, pulse_pose_cues=pose), repeats=2, **pins)
    frozen = configured(fixture, mode, timing=paired_timing(pulse_period_beats=0), **pins)
    frozen.data["layers"][0]["show_effect"]["phase"] = .25
    with (
        closing(Compositor(p, scene=drawing)) as steered,
        closing(Compositor(configured(fixture, mode, timing=t, **pins), scene=drawing)) as free,
        closing(Compositor(frozen, scene=drawing)) as reference,
    ):
        assert report(steered, 51)[0].tobytes() == report(free, 51)[0].tobytes()
        assert not report(steered, 64)[1]["pulse_pose_locked"]
        pixels, lock = report(steered, 65)
        assert steered.context(65).source_seconds > 2.15
        assert lock["pulse_pose_end_cue"] == "Lock" and lock["pulse_pose_end_source_seconds"] == 2.15
        assert lock["pulse_pose_locked"] and lock["render_pulse_phase"] == .25
        pulse = report(free, 65)[1]
        assert lock["pulse_phase"] == pulse["pulse_phase"]
        assert lock["pulse_base_motion_phase"] == pulse["render_pulse_phase"]
        assert lock["pulse_rate"] == pulse["pulse_rate"]
        assert pixels.tobytes() == reference.frame(65)[0].tobytes()
        assert pixels.tobytes() != report(free, 65)[0].tobytes()
        after = report(steered, 66)[1]
        assert not after["pulse_pose_locked"] and after["render_pulse_phase"] != .25
        repeat, row = report(steered, 185)
        assert row["pulse_pose_locked"] and repeat.tobytes() == pixels.tobytes()
        assert report(steered, 65)[0].tobytes() == pixels.tobytes()


def test_second_pose_steer_inherits_the_current_correction(fixture):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.100]Redirect\n[00:02.500]Lock\n"
                         "[00:02.600]New Lock\n[00:02.700]Release\n[00:03.300]Clean\n")
    original = {"Steer": dict(phase=.4, end_cue="Lock")}
    redirect = {**original, "Redirect": dict(phase=.8, end_cue="New Lock")}
    # A stopped base pulse makes the direction of the steering unambiguous.
    t = paired_timing(pulse_period_beats=0)
    with (
        closing(Compositor(configured(fixture, "orbit-imprints", timing=dict(t, pulse_pose_cues=original),
                                      **pins), scene=drawing)) as baseline,
        closing(Compositor(configured(fixture, "orbit-imprints", timing=dict(t, pulse_pose_cues=redirect),
                                      **pins), scene=drawing)) as steered,
    ):
        assert report(baseline, 63)[0].tobytes() == report(steered, 63)[0].tobytes()
        assert report(steered, 63)[1]["render_pulse_phase"] == pytest.approx(.2)
        assert not report(steered, 75)[1]["pulse_pose_locked"]
        lock = report(steered, 78)[1]
        assert lock["pulse_pose_locked"] and lock["render_pulse_phase"] == .8


@pytest.mark.parametrize(("pose", "message"), [
    ({"phase": 1.1, "end_cue": "Lock"}, "outside"),
    ({"phase": .5, "end_cue": "Unknown"}, "must exist in the pinned cue file"),
    ({"phase": .5, "end_cue": "Lock", "easing": "bounce"}, "easing must be"),
])
def test_invalid_pose_cues_fail_validation(fixture, pose, message):
    t = paired_timing(pulse_pose_cues={"Steer": pose})
    # Supply the paired recovery landmarks so pose-specific validation runs.
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.300]Lock\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    with pytest.raises(ValueError, match=message):
        Compositor(configured(fixture, "elastic-tiles", timing=t, **pins))


@pytest.mark.parametrize(("direction", "turns", "travel", "mid"), [
    ("shortest", 0, .25, .0625),
    ("forward", 1, 1.25, .3125),
    ("backward", 0, -.75, .8125),
    ("backward", 1, -1.75, .5625),
])
def test_pose_routes_change_travel_but_converge_on_the_same_pixels(fixture, direction, turns, travel, mid):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.500]Lock\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    base = dict(phase=.25, end_cue="Lock", easing="linear")
    routed = dict(base, direction=direction, turns=turns)

    def project(rule):
        return configured(fixture, "pendulum-lens", **pins,
                          timing=paired_timing(pulse_period_beats=0, pulse_pose_cues={"Steer": rule}))

    with closing(Compositor(project(base), scene=drawing)) as free, closing(
            Compositor(project(routed), scene=drawing)) as comp:
        picture, moving = report(comp, 57)
        assert moving["pulse_pose_direction"] == direction and moving["pulse_pose_turns"] == turns
        assert moving["pulse_pose_travel"] == pytest.approx(travel)
        assert moving["render_pulse_phase"] == pytest.approx(mid)
        assert (picture.tobytes() == report(free, 57)[0].tobytes()) == (travel == .25)
        for f in (51, 75, 76, 99):
            left, a = report(free, f)
            right, b = report(comp, f)
            assert a["pulse_phase"] == b["pulse_phase"] == 0.
            assert a["pulse_pose_locked"] == b["pulse_pose_locked"] == (f == 75)
            assert left.tobytes() == right.tobytes()


@pytest.mark.parametrize(("extra", "message"), [
    ({"direction": "clockwise"}, "direction must be"),
    ({"turns": -1}, "nonnegative integer"),
    ({"turns": True}, "nonnegative integer"),
    ({"turns": .5}, "nonnegative integer"),
    ({"turns": 2**54}, "cannot be represented"),
])
def test_invalid_pose_routes_fail_validation(fixture, extra, message):
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.500]Lock\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    t = paired_timing(pulse_pose_cues={"Steer": dict(phase=.25, end_cue="Lock", **extra)})
    with pytest.raises(ValueError, match=message):
        Compositor(configured(fixture, "pendulum-lens", timing=t, **pins))


def test_impact_pulse_rejects_negative_period(fixture):
    with pytest.raises(ValueError, match="Impact pulse period beats"):
        Compositor(configured(fixture, "turbine-glass", timing={"pulse_period_beats": -1}))


def test_refocus_focal_planes_extend_edge_pixels_without_rectangular_borders():
    from PIL import Image

    tile = Image.new("L", (4, 7), 199)
    from framerudiments.sonic_pack_impact import _border_extended_plane
    for zoom, ox, oy in ((1.25, -3, 5), (.8, 4.2, -3.1)):
        assert _border_extended_plane(tile, zoom, ox, oy).getextrema() == (199, 199)


def handoff_project(fixture, *, blend, only_incoming=False, clear=2.1, use_beats=True):
    pins = tempo_fixture(fixture, f"[00:00.800]Wash\n[00:01.400]Glass\n[00:01.600]Release\n[00:{clear:06.3f}]Clean\n")
    timing = dict(source="cue", cue_names=["Glass"] if only_incoming else ["Wash", "Glass"],
                  lead_seconds=.4, release_cue_names=["Release"], clear_cue_names=["Clean"])
    if blend:
        timing["handoff_beats" if use_beats else "handoff_seconds"] = .45 if use_beats else .3
    p = configured(fixture, "stained-glass", timing=timing, **pins)
    cfg = p.data["layers"][0]
    cfg["show_effect"]["cue_looks"] = {"Glass": "stained-glass"}
    if not only_incoming:
        cfg["show_effect"]["cue_looks"]["Wash"] = "darkroom-sweep"
    return Project(p.data, fixture[3])


@pytest.mark.parametrize("use_beats", [True, False])
def test_handoff_blends_exactly_the_two_renderers_but_does_not_move_cues(fixture, use_beats):
    from PIL import Image

    with (
        closing(Compositor(handoff_project(fixture, blend=True, use_beats=use_beats), scene=drawing)) as fade,
        closing(Compositor(handoff_project(fixture, blend=False), scene=drawing)) as cut,
        closing(Compositor(handoff_project(fixture, blend=False, only_incoming=True), scene=drawing)) as lead,
    ):
        assert "handoff" not in report(fade, 30)[1]
        _, early = report(fade, 35)
        # Compare the actual composite before the default spatial AA pass,
        # which rounds local pixels independently of blending.
        tween = fade.frame(38, apply_quality=False)[0]
        state = fade.frame_reports()["sonic"]["show_effect"]["timing"]
        h = state["handoff"]
        assert early["handoff"]["mix"] < h["mix"] < 1
        assert state["anchor"] == "Wash"
        assert h["incoming"]["anchor"] == "Glass" and h["incoming_look"] == "stained-glass"
        a, b = cut.frame(38, apply_quality=False)[0], lead.frame(38, apply_quality=False)[0]
        assert a.tobytes() != b.tobytes()
        assert tween.tobytes() == Image.blend(a, b, h["mix"]).tobytes()
        for f, phase in ((24, "impact"), (42, "impact"), (48, "release"), (63, "clear")):
            picture, row = report(fade, f)
            assert row["phase"] == phase and "handoff" not in row
            assert picture.tobytes() == cut.frame(f)[0].tobytes()
        assert fade.frame(38, apply_quality=False)[0].tobytes() == tween.tobytes()


def test_handoff_does_not_paint_over_an_outgoing_clean_frame(fixture):
    spec = handoff_project(fixture, blend=True, clear=1.3)
    with (
        closing(Compositor(spec, scene=drawing)) as comp,
        closing(Compositor(clean(fixture), scene=drawing)) as untouched,
    ):
        assert "handoff" in report(comp, 38)[1]
        pixels, row = report(comp, 39)
        assert row["phase"] == "clear" and "handoff" not in row
        assert pixels.tobytes() == untouched.frame(39)[0].tobytes()
        assert report(comp, 40)[1]["anchor"] == "Glass"


def test_handoff_options_and_cue_looks_validate(fixture):
    pins = tempo_fixture(fixture)
    with pytest.raises(ValueError, match="handoff_beats or handoff_seconds"):
        Compositor(configured(fixture, "darkroom-sweep",
                              timing=dict(source="cue", cue_names=["Drop"], handoff_beats=.5,
                                          handoff_seconds=.2), **pins))
    project = configured(fixture, "darkroom-sweep", timing=dict(source="cue", cue_names=["Drop"]), **pins)
    cfg = project.data["layers"][0]["show_effect"]
    cfg["cue_looks"] = {"Unknown": "stained-glass"}
    with pytest.raises(ValueError, match="cue_looks"):
        Compositor(Project(project.data, fixture[3]))
    cfg["cue_looks"] = {"Drop": "mirror-choir"}
    with pytest.raises(ValueError, match="artwork impact modes"):
        Compositor(Project(project.data, fixture[3]))


def test_cue_variants_keep_separate_palettes_and_modulate_after_overrides(fixture):
    spec = handoff_project(fixture, blend=True)
    layer = spec.data["layers"][0]
    layer["mode"] = "contour-ink"
    layer["seed"] = 88
    layer["palette"] = ["#101010", "#404040", "#909090", "#efefef"]
    cool = ["#0c1643", "#2467aa", "#68cee1", "#edf7ff"]
    warm = ["#420e1a", "#ad2e43", "#f08251", "#f9eab6"]
    layer["stage_track"] = {"default": {"amount": .16, "speed": .21}}
    layer["show_effect"].update(
        cue_looks={
            "Wash": {"palette": cool, "amount": .30, "seed": 4},
            "Glass": {"mode": "contour-ink", "palette": warm, "amount": .55, "density": .8, "seed": 92},
        },
        modulations=[{"target": "style.amount", "combine": "add", "range": [.04, .13], "axis": "x",
                      "motion": {"kind": "named", "pattern": "circle", "repeat_clock": "source"}}],
    )
    with (
        closing(Compositor(Project(spec.data, fixture[3]), scene=drawing)) as comp,
        closing(Compositor(clean(fixture), scene=drawing)) as untreated,
    ):
        pixels, row = report(comp, 38)
        current = comp.frame_reports()["sonic"]["show_effect"]["look_style"]
        incoming = row["handoff"]["incoming_style"]
        assert current["mode"] == incoming["mode"] == "contour-ink"
        assert current["seed"] == 4 and incoming["seed"] == 92
        assert current["palette"][0] == (12, 22, 67)
        assert incoming["palette"][0] == (66, 14, 26)
        assert .34 <= current["controls"]["amount"] <= .43
        assert incoming["controls"]["amount"] - current["controls"]["amount"] == pytest.approx(.25)
        assert current["controls"]["speed"] == incoming["controls"]["speed"] == .21
        assert incoming["controls"]["density"] == .8
        assert current["modulation"]["style.amount"]["value"] == current["controls"]["amount"]
        assert incoming["modulation"]["style.amount"]["value"] == incoming["controls"]["amount"]
        assert pixels.tobytes() != untreated.frame(38)[0].tobytes()
        clear_pixels, clear = report(comp, 63)
        base = comp.frame_reports()["sonic"]["show_effect"]["look_style"]
        assert clear["phase"] == "clear" and "handoff" not in clear
        assert base["seed"] == 88 and base["palette"][0] == (16, 16, 16)
        assert .20 <= base["controls"]["amount"] <= .29
        assert clear_pixels.tobytes() == untreated.frame(63)[0].tobytes()
        assert report(comp, 38)[0].tobytes() == pixels.tobytes()


@pytest.mark.parametrize(("look", "error"), [
    ({"amount": 2}, "Cue look amount"),
    ({"seed": -1}, "Cue look seed"),
    ({"palette": ["#123", "#234"]}, "needs 4..8"),
    ({"palette": ["#123", "#234", "#456", "not-a-colour"]}, "invalid CSS colour"),
    ({"mode": "mirror-choir"}, "artwork impact modes"),
    ({"opacity": .5}, "Unknown show effect cue look"),
])
def test_cue_style_rejects_invalid_overrides(fixture, look, error):
    p = handoff_project(fixture, blend=True)
    p.data["layers"][0]["show_effect"]["cue_looks"]["Glass"] = look
    with pytest.raises(ValueError, match=error):
        Compositor(Project(p.data, fixture[3]))


def choreography(fixture, changes):
    pins = tempo_fixture(fixture, "[00:00.200]Early\n[00:00.800]Drop\n[00:01.000]Wash\n"
                                  "[00:01.200]Turn\n[00:01.700]Release\n[00:02.100]Clean\n")
    timing = dict(source="cue", cue_names=["Drop"], release_cue_names=["Release"], clear_cue_names=["Clean"])
    p = configured(fixture, "contour-ink", timing=timing, repeats=2, **pins)
    p.data["layers"][0]["show_effect"]["cue_looks"] = {"Drop": {
        "palette": ["#000000", "#204064", "#4090ad", "#e5feff"], "amount": .30, "density": .20,
        "seed": 42, "style_cues": changes,
    }}
    return Project(p.data, fixture[3])


def test_held_style_cues_interrupt_by_property_and_follow_tempo(fixture):
    style = {
        "Early": {"amount": .99},
        "Wash": {"amount": .80, "density": .90, "transition_seconds": .4, "easing": "linear",
                 "palette": ["#640000", "#603060", "#bd6070", "#ffe5d2"]},
        "Turn": {"amount": .95, "transition_beats": .5, "easing": "linear",
                 "palette": ["#006400", "#406044", "#94af72", "#ecf9ba"]},
    }
    with closing(Compositor(choreography(fixture, style), scene=drawing)) as c:
        def sample(frame):
            image, phase = report(c, frame)
            return image, phase, c.frame_reports()["sonic"]["show_effect"]["look_style"]

        _, hit, initial = sample(24)
        assert hit["phase"] == "impact" and initial["controls"]["amount"] == .30
        assert initial["style_cues"] == {}
        _, phase, switched = sample(36)
        assert phase["phase"] == "hold" and phase["impact_frame"] == 24
        assert switched["palette"][0] == (50, 0, 0)
        assert switched["controls"]["amount"] == pytest.approx(.55)
        assert switched["style_cues"]["amount"]["name"] == "Turn"
        assert switched["style_cues"]["density"]["name"] == "Wash"
        image, phase, advanced = sample(42)
        assert phase["phase"] == "hold" and advanced["seed"] == 42
        assert advanced["palette"][0] == (17, 67, 0)
        assert advanced["controls"]["amount"] == pytest.approx(.55 + (.95-.55)*2/3)
        assert advanced["controls"]["density"] == pytest.approx(.90)
        assert advanced["style_cues"]["amount"]["progress"] == pytest.approx(2/3)
        assert sample(51)[1]["phase"] == "release"
        _, clear, idle = sample(63)
        assert clear["phase"] == "clear" and idle["style_cues"] == {} and idle["seed"] == 0
        assert sample(144)[2]["style_cues"] == {}
        assert sample(162)[0].tobytes() == image.tobytes() == sample(42)[0].tobytes()


@pytest.mark.parametrize(("row", "error"), [
    ({"mode": "drop-iris"}, "Unknown cue look style cue"),
    ({"seed": 4}, "Unknown cue look style cue"),
    ({"amount": .4, "transition_beats": 1, "transition_seconds": .4}, "Choose transition"),
    ({"amount": .4, "easing": "springs"}, "linear or smoothstep"),
    ({"palette": ["#000", "#111", "#222", "#333", "#444"]}, "keep the cue look's number of colours"),
])
def test_style_cue_configs_fail_early(fixture, row, error):
    with pytest.raises(ValueError, match=error):
        Compositor(choreography(fixture, {"Wash": row}))


@pytest.mark.parametrize(("unit", "fraction"), [("beats", .4), ("seconds", 4/7)])
def test_style_finishes_on_named_cue_in_either_clock(fixture, unit, fraction):
    rules = {"Wash": {"amount": .90, "end_cue": "Release", "transition_clock": unit, "easing": "linear"}}
    with closing(Compositor(choreography(fixture, rules), scene=drawing)) as c:
        def sample(frame):
            picture, phase = report(c, frame)
            return picture, phase, c.frame_reports()["sonic"]["show_effect"]["look_style"]

        _, hold, mid = sample(42)
        assert hold["phase"] == "hold"
        assert mid["style_cues"]["amount"]["progress"] == pytest.approx(fraction)
        assert mid["controls"]["amount"] == pytest.approx(.30 + .60*fraction)
        _, _, just_before = sample(50)
        assert just_before["style_cues"]["amount"]["progress"] < 1
        pixels, release, locked = sample(51)
        assert release["phase"] == "release"
        assert locked["style_cues"]["amount"]["end_cue"] == "Release"
        assert locked["style_cues"]["amount"]["end_source_seconds"] == 1.7
        assert locked["style_cues"]["amount"]["progress"] == 1
        assert locked["controls"]["amount"] == .90
        assert sample(171)[0].tobytes() == pixels.tobytes() == sample(51)[0].tobytes()


@pytest.mark.parametrize("end", ["Early", "Clean"])
def test_style_ramp_with_no_end_inside_activation_never_begins(fixture, end):
    with closing(Compositor(choreography(fixture, {"Wash": {"amount": .99, "end_cue": end}}),
                            scene=drawing)) as c:
        report(c, 42)
        style = c.frame_reports()["sonic"]["show_effect"]["look_style"]
        assert style["style_cues"] == {} and style["controls"]["amount"] == .30


def test_style_endpoint_cannot_be_borrowed_from_the_next_impact(fixture):
    pins = tempo_fixture(fixture, "[00:00.800]Drop\n[00:01.000]Wash\n[00:01.400]Drop\n"
                                  "[00:01.700]End\n[00:02.100]Clean\n")
    timing = dict(source="cue", cue_names=["Drop"], clear_cue_names=["Clean"])
    p = configured(fixture, "contour-ink", timing=timing, **pins)
    p.data["layers"][0]["show_effect"]["cue_looks"] = {"Drop": {
        "amount": .30, "style_cues": {"Wash": {"amount": 1., "end_cue": "End"}},
    }}
    with closing(Compositor(Project(p.data, fixture[3]), scene=drawing)) as c:
        for f in (36, 42, 54):
            report(c, f)
            style = c.frame_reports()["sonic"]["show_effect"]["look_style"]
            assert style["controls"]["amount"] == .30 and style["style_cues"] == {}


@pytest.mark.parametrize(("fields", "message"), [
    ({"end_cue": "Missing"}, "must name a cue"),
    ({"end_cue": "Release", "transition_beats": .5}, "fixed style transition"),
    ({"end_cue": "Release", "transition_clock": "frames"}, "beats or seconds"),
    ({"transition_clock": "seconds"}, "requires end_cue"),
])
def test_style_endpoint_settings_are_checked(fixture, fields, message):
    with pytest.raises(ValueError, match=message):
        Compositor(choreography(fixture, {"Wash": {"amount": .90, **fields}}))


def test_artwork_cue_cli_matches_native_compositor_and_cannot_overwrite(fixture, capsys, monkeypatch):
    import json
    from framerudiments.cli import main
    from framerudiments.sonic_visualisers import SonicVisualiserLayer

    p = choreography(fixture, {"Wash": {"amount": .9, "end_cue": "Release"}})
    project_file = fixture[3] / "cue-audit.json"
    project_file.write_text(json.dumps(p.data), encoding="utf-8")
    report_file = fixture[3] / "marks.json"
    with monkeypatch.context() as guard:
        def forbidden(*_args):
            raise AssertionError("An inspection must not draw pixels")

        guard.setattr(SonicVisualiserLayer, "draw", forbidden)
        args = ["inspect-artwork-cues", str(project_file), "--cycle", "2", "--layer", "sonic",
                "--output", str(report_file)]
        assert main(args) == 0
        original = report_file.read_bytes()
        assert main(args) == 2 and report_file.read_bytes() == original
    document = json.loads(original)
    assert document["fps"] == 30 and document["cycle"] == 2
    marks = {r["kind"]: r for r in document["layers"][0]["marks"]}
    assert marks["impact"]["status"] == marks["style_start"]["status"] == marks["style_end"]["status"] == "landed"
    assert marks["style_end"]["frame"] == marks["release"]["frame"] == 171
    assert marks["style_end"]["value"] == .9 and marks["style_end"]["sampling_error_ms"] == 0
    with closing(Compositor(p, scene=drawing)) as compositor:
        _, state = report(compositor, marks["style_end"]["frame"])
        assert state["phase"] == marks["style_end"]["observed_phase"] == "release"
        assert compositor.frame_reports()["sonic"]["show_effect"]["controls"]["amount"] == .9
    assert main(["inspect-artwork-cues", str(project_file), "--cycle", "3"]) == 2
    assert "cycle must be" in capsys.readouterr().err


def test_artwork_inspection_reports_when_two_anchors_compete_for_one_sample(fixture):
    import json
    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    pins = tempo_fixture(fixture, "[00:00.801]First\n[00:00.807]Second\n")
    p = configured(fixture, "contour-ink", timing=dict(source="cue", cue_names=["First", "Second"]), **pins)
    path = fixture[3] / "collision.json"
    path.write_text(json.dumps(p.data), encoding="utf-8")
    rows = {r["cue"]: r for r in inspect_artwork_cues(path)["layers"][0]["marks"] if r["kind"] == "impact"}
    assert rows["First"]["frame"] == rows["Second"]["frame"] == 25
    assert rows["First"]["status"] == "superseded" and rows["First"]["observed_anchor"] == "Second"
    assert rows["Second"]["status"] == "landed" and rows["Second"]["sampling_error_ms"] > 0


def test_artwork_inspection_marks_paired_style_target_outside_activation(fixture):
    import json
    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    p = choreography(fixture, {"Wash": {"amount": .9, "end_cue": "Clean"}})
    path = fixture[3] / "unavailable-finish.json"
    path.write_text(json.dumps(p.data), encoding="utf-8")
    style = [r for r in inspect_artwork_cues(path)["layers"][0]["marks"] if r["kind"].startswith("style_")]
    assert len(style) == 2
    assert all(r["status"] == "outside_activation" and r["frame"] is None for r in style)


def test_exported_cues_compare_decoded_pts_and_report_rate_mismatch(fixture, capsys):
    import json
    import shutil
    import subprocess
    from framerudiments.cli import main
    from framerudiments.io import sha256

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("FFmpeg and ffprobe are required for the export-clock integration")
    p = choreography(fixture, {"Wash": {"amount": .9, "end_cue": "Release"}})
    root = fixture[3]
    project_file = root / "export-cue.json"
    project_file.write_text(json.dumps(p.data), encoding="utf-8")
    paths = {}
    for rate, count in ((30, 240), (24, 192), (12, 12)):
        video = root / f"test-{rate}.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"color=s=80x64:r={rate}",
                        "-frames:v", str(count), "-threads", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-output_ts_offset", "1", str(video)], check=True, timeout=30)
        paths[rate] = video

    command = ["inspect-artwork-cues", str(project_file), "--layer", "sonic", "--cycle", "2",
               "--require-video-match", "--ffprobe", ffprobe]

    def run(rate, exit_code):
        video = paths[rate]
        assert main([*command, "--video", str(video), "--video-sha256", sha256(video)]) == exit_code
        output = capsys.readouterr()
        document = json.loads(output.out)
        assert document["exported_video"]["first_pts"] > 0
        lock = next(r for r in document["layers"][0]["marks"] if r["kind"] == "style_end")
        assert lock["frame"] == 171 and lock["exported_video"]["expected_time"] == "57/10"
        return document["exported_video"], lock["exported_video"], output.err

    exact, lock, _ = run(30, 0)
    assert exact["exact_frame_grid"] is True
    assert lock["status"] == "exact" and lock["delta_ms"] == 0 and lock["at_or_after"]["frame"] == 171
    assert lock["at_planned_index"]["exact_time"] == "57/10"

    different, lock, error = run(24, 2)
    assert not different["exact_frame_grid"] and different["first_timestamp_difference"]["frame"] == 1
    assert lock["status"] == "late" and lock["delta_ms"] == 1425
    assert lock["at_or_after"]["frame"] == 137 and "native frame grid" in error

    _, lock, _ = run(12, 2)
    assert lock["status"] == "missing" and lock["at_or_after"] is None and lock["at_planned_index"] is None

    assert main([*command, "--video", str(paths[30]), "--video-sha256", "0" * 64]) == 2
    assert "SHA-256 differs" in capsys.readouterr().err


def test_export_named_cue_stills_deduplicates_frames_and_writes_a_pinned_index(fixture, capsys, monkeypatch):
    import json
    import shutil
    import subprocess
    from PIL import Image
    from framerudiments.cli import main
    from framerudiments.io import sha256
    from framerudiments.video_adapters import VideoInput

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("FFmpeg and ffprobe are required for the cue-still integration")
    p = choreography(fixture, {"Wash": {"amount": .9, "end_cue": "Release"}})
    root = fixture[3]
    project = root / "capture.json"
    project.write_text(json.dumps(p.data), encoding="utf-8")
    export = root / "export.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=80x64:r=30",
                    "-frames:v", "240", "-threads", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(export)], check=True, timeout=30)
    command = ["inspect-artwork-cues", str(project), "--cycle", "2", "--video", str(export),
               "--ffmpeg", ffmpeg, "--ffprobe", ffprobe]
    folder = root / "shots"
    assert main([*command, "--cue-stills", str(folder), "--cue", "Release", "--cue", "Clean"]) == 0
    report_doc = json.loads(capsys.readouterr().out)
    index = json.loads((folder / "stills.json").read_text(encoding="utf-8"))
    assert report_doc["cue_stills"] == index and index["video_sha256"] == sha256(export)
    assert [r["frame"] for r in index["frames"]] == [171, 183]
    image = index["frames"][0]
    assert image["exact_time"] == "57/10"
    assert {r["kind"] for r in image["markers"]} == {"release", "style_end"}
    still_path = folder / image["file"]
    assert image["sha256"] == sha256(still_path)
    with Image.open(still_path) as png:
        ref = VideoInput.open(export, sha256=sha256(export), ffprobe=ffprobe).read(171, ffmpeg=ffmpeg)
        assert png.tobytes() == ref.tobytes()

    assert main([*command, "--cue-stills", str(folder), "--cue", "Release"]) == 2
    assert "already exists" in capsys.readouterr().err
    assert sha256(still_path) == image["sha256"]

    missing = root / "missing"
    assert main([*command, "--cue-stills", str(missing), "--cue", "Release", "--cue", "Typo"]) == 2
    assert "No landed cue frames for: Typo" in capsys.readouterr().err
    assert not missing.exists()

    original = VideoInput.read
    def fail_on_clean(self, frame, **kwargs):
        if frame == 183:
            raise ValueError("simulated decode failure")
        return original(self, frame, **kwargs)

    with monkeypatch.context() as guard:
        guard.setattr(VideoInput, "read", fail_on_clean)
        broken = root / "broken"
        assert main([*command, "--cue-stills", str(broken), "--cue", "Release", "--cue", "Clean"]) == 2
        assert "simulated decode failure" in capsys.readouterr().err
        assert not broken.exists()


def test_pose_route_marks_and_named_stills_share_the_export_pts(fixture, tmp_path):
    import json
    import shutil
    import subprocess

    from framerudiments.io import sha256 as hash_file
    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("FFmpeg and ffprobe needed for decoded pose evidence")
    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.150]Pose Lock\n"
                         "[00:02.700]Release\n[00:03.300]Clean\n")
    routes = {"Steer": dict(phase=.25, end_cue="Pose Lock", direction="forward", turns=1)}
    p = configured(fixture, "pendulum-lens", timing=paired_timing(pulse_pose_cues=routes), **pins)
    project = fixture[3] / "pose-export.json"
    project.write_text(json.dumps(p.data), encoding="utf-8")
    export = tmp_path / "matching-timestamps.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=80x64:r=30",
                    "-frames:v", str(p.frame_count), "-threads", "1", "-c:v", "libx264", str(export)],
                   check=True, timeout=30)
    folder = tmp_path / "pose-stills"
    result = inspect_artwork_cues(project, video=export, cue_stills=folder,
                                  cue_names=["Pose Lock"], ffmpeg=ffmpeg, ffprobe=ffprobe)
    assert result["exported_video"]["exact_frame_grid"]
    rows = {r["kind"]: r for r in result["layers"][0]["marks"] if "pulse_pose" in r}
    start, lock = rows["pose_start"], rows["pose_lock"]
    assert start["status"] == lock["status"] == "landed"
    assert start["frame"] == 51 and lock["frame"] == 65
    assert lock["sampling_error_ms"] == pytest.approx(16.666667)
    assert lock["pose_locked"] and lock["render_pulse_phase"] == .25
    assert lock["exported_video"]["status"] == "exact"
    assert lock["pulse_pose"]["direction"] == "forward" and lock["pulse_pose"]["extra_turns"] == 1
    still, = result["cue_stills"]["frames"]
    assert still["frame"] == 65 and still["pts"] == lock["exported_video"]["at_planned_index"]["pts"]
    assert still["sha256"] == hash_file(folder / still["file"])
    assert still["markers"][0]["render_pulse_phase"] == .25 and still["markers"][0]["pose_locked"]


@pytest.mark.parametrize("mode", ["pendulum-lens", "contour-ink"])
def test_pose_audit_does_not_call_superseded_or_unused_locks_landed(fixture, mode):
    import json

    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    pins = tempo_fixture(fixture, "[00:01.400]Drop\n[00:01.700]Steer\n[00:02.000]Redirect\n[00:02.100]Old Lock\n"
                         "[00:02.500]New Lock\n[00:02.700]Release\n[00:03.300]Clean\n")
    routes = {"Steer": dict(phase=.25, end_cue="Old Lock"), "Redirect": dict(phase=.75, end_cue="New Lock")}
    p = configured(fixture, mode, timing=paired_timing(pulse_pose_cues=routes), **pins)
    project = fixture[3] / "pose-retarget.json"
    project.write_text(json.dumps(p.data), encoding="utf-8")
    rows = {r["cue"]: r for r in inspect_artwork_cues(project)["layers"][0]["marks"] if r["kind"] == "pose_lock"}
    assert rows["Old Lock"]["status"] == "superseded"
    assert rows["Old Lock"]["pulse_pose"]["target_phase"] == .25
    assert rows["New Lock"]["status"] == ("landed" if mode == "pendulum-lens" else "superseded")
    if mode == "pendulum-lens":
        assert rows["New Lock"]["render_pulse_phase"] == .75


def test_cue_stills_require_a_matching_export_before_creating_a_folder(fixture):
    import json
    import shutil
    import subprocess
    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("FFmpeg and ffprobe are required for the cue-still integration")
    p = choreography(fixture, {"Wash": {"amount": .9, "end_cue": "Release"}})
    root = fixture[3]
    project = root / "capture.json"
    project.write_text(json.dumps(p.data), encoding="utf-8")
    folder = root / "shots"
    with pytest.raises(ValueError, match="requires --video"):
        inspect_artwork_cues(project, cue_stills=folder, cue_names=["Release"])
    export = root / "wrong-grid.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=s=80x64:r=24",
                    "-frames:v", "192", "-threads", "1", "-c:v", "libx264", str(export)], check=True, timeout=30)
    with pytest.raises(ValueError, match="matching the native frame grid"):
        inspect_artwork_cues(project, video=export, ffprobe=ffprobe, cue_stills=folder, cue_names=["Release"])
    assert not folder.exists()


def mixed_project(fixture, *, labels="[00:00.250]Drop\n", blend=.25, reactive=True, **changes):
    config = dict(source="cue+peak", cue_names=["Drop"], lead_seconds=.22, tail_seconds=.55,
                  handoff_seconds=blend)
    project = configured(fixture, "radial-punch", timing=dict(config, **changes), repeats=2,
                         **tempo_fixture(fixture, labels))
    project.data["layers"][0]["show_effect"].update(
        reactive=reactive, cue_looks={"Drop": "radial-punch", "Snare": "tape-splice"})
    return project


def test_cues_handoff_to_unsnapped_peak_on_one_live_plate(fixture):
    import json

    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    project = mixed_project(fixture)
    audit_path = fixture[3] / "mixed.json"
    audit_path.write_text(json.dumps(project.data), encoding="utf-8")
    audit = inspect_artwork_cues(audit_path)["layers"][0]["marks"]
    assert [(r["anchor_source"], r["frame"], r["look"], r["status"])
            for r in audit if r["kind"] == "impact"] == [
                ("cue", 8, "radial-punch", "landed"), ("peak", 16, "tape-splice", "landed"),
            ]
    with (
        closing(Compositor(project, scene=drawing, layer_cache=False)) as mix,
        closing(Compositor(mixed_project(fixture, blend=0), scene=drawing, layer_cache=False)) as cut,
        closing(Compositor(mixed_project(fixture, reactive=False), scene=drawing, layer_cache=False)) as no_peaks,
    ):
        for f, source, anchor, seconds in [(8, "cue", "Drop", .25), (16, "peak", "Snare", .53125)]:
            image, row = report(mix, f)
            assert (row["phase"], row["source"], row["anchor"], row["impact_source_seconds"]) == (
                "impact", source, anchor, seconds)
            assert row["source_anchor_seconds"] == seconds
            assert mix.frame(f + 120)[0].tobytes() == image.tobytes() == cut.frame(f)[0].tobytes()
        image, row = report(mix, 13)
        handoff = row["handoff"]
        assert row["source"] == "cue" and handoff["incoming"]["source"] == "peak"
        assert handoff["incoming_look"] == "tape-splice" and 0 < handoff["mix"] < 1
        assert image.tobytes() != cut.frame(13)[0].tobytes()
        assert report(no_peaks, 8)[1]["phase"] == "impact"
        assert report(no_peaks, 16)[1]["source"] == "cue" and report(no_peaks, 16)[1]["phase"] == "tail"
        assert report(mix, 16)[1]["source"] == "peak"
        assert mix.frame(13)[0].tobytes() == image.tobytes()


def test_mixed_collisions_keep_authored_exact_hit_but_latest_distinct_sample(fixture):
    with closing(Compositor(mixed_project(fixture, labels="[00:00.53125]Drop\n"), scene=drawing)) as c:
        timing = c.layers[0].show_effect.timing
        assert [(p.anchor, p.seconds) for p in timing.impacts] == [("Drop", .53125)]
        assert report(c, 16)[1]["source"] == "cue"
    with closing(Compositor(mixed_project(fixture, labels="[00:00.530]Drop\n"), scene=drawing)) as c:
        timing = c.layers[0].show_effect.timing
        assert [(p.anchor, p.seconds) for p in timing.impacts] == [("Drop", .53), ("Snare", .53125)]
        assert report(c, 16)[1]["source"] == "peak"


@pytest.mark.parametrize(("labels", "names", "error"), [
    ("[00:00.250]Drop\n", ["Snare"], "must be distinct"),
    ("[00:00.250]Drop\n", ["Other"], "must exist"),
])
def test_mixed_source_validates_cue_and_peak_names(fixture, labels, names, error):
    with pytest.raises(ValueError, match=error):
        Compositor(mixed_project(fixture, labels=labels, cue_names=names))


def test_rejoin_allows_tape_splice_variant_but_checks_every_look(fixture):
    project = configured(fixture, "chromatic-shatter", timing=dict(source="peak", rejoin_grid={}))
    config = project.data["layers"][0]["show_effect"]
    config["cue_looks"] = {"Snare": "tape-splice"}
    with closing(Compositor(project, scene=drawing)) as c:
        _, state = report(c, 16)
        assert state["locked_rejoin"]
        assert c.frame_reports()["sonic"]["show_effect"]["look"] == "tape-splice"
    config["cue_looks"] = {"Snare": "radial-punch"}
    with pytest.raises(ValueError, match="including cue looks"):
        Compositor(project)


def test_drop_guard_keeps_cue_pose_and_reports_original_suppressed_peak(fixture):
    import json

    from framerudiments.sonic_cue_inspection import inspect_artwork_cues

    rule = {"Drop": {"after_beats": .5}}
    guarded = mixed_project(fixture, cue_peak_guards=rule)
    unguarded = mixed_project(fixture)
    with (
        closing(Compositor(guarded, scene=drawing, layer_cache=False)) as keep,
        closing(Compositor(unguarded, scene=drawing, layer_cache=False)) as normal,
    ):
        assert report(keep, 8)[0].tobytes() == report(normal, 8)[0].tobytes()
        assert report(keep, 13)[1].get("handoff") is None
        guarded_image, guarded_row = report(keep, 16)
        normal_image, normal_row = report(normal, 16)
        assert guarded_row["source"] == "cue" and guarded_row["phase"] == "tail"
        assert normal_row["source"] == "peak" and normal_row["phase"] == "impact"
        assert guarded_image.tobytes() != normal_image.tobytes()
        assert keep.frame(136)[0].tobytes() == keep.frame(16)[0].tobytes()
        assert keep.project.audio_ref == normal.project.audio_ref
    path = fixture[3] / "guarded.json"
    path.write_text(json.dumps(guarded.data), encoding="utf-8")
    doc = inspect_artwork_cues(path, cycle=2)["layers"][0]
    (hit,) = doc["guarded_peak_impacts"]
    assert hit["anchor"] == "Snare" and hit["protected_cue"] == "Drop"
    assert hit["anchor_source_seconds"] == hit["impact_source_seconds"] == .53125
    assert hit["would_sample_frame"] == 136
    assert {r["anchor"] for r in doc["marks"]} == {"Drop"}


def test_guard_boundaries_follow_variable_tempo_and_keep_distinct_cues(fixture):
    from framerudiments.sonic_impact_timing import ImpactTiming

    p = mixed_project(fixture, labels="[00:01.400]Drop\n[00:01.450]Accent\n")
    config = dict(source="cue+peak", cue_names=["Drop", "Accent"],
                  cue_peak_guards={"Drop": {"before_beats": .5, "after_beats": .5},
                                   "Accent": {"after_beats": .05}})
    peaks = [(t, 0, 1.) for t in (1.09, 1.10, 1.30, 1.50, 1.55, 1.56)]
    plan = ImpactTiming(p, config, peaks, ("Snare",), {0})
    # A half beat is .30 s before Drop but .15 s afterwards here. Accent's
    # short nested guard must not hide the later end of Drop's wider guard.
    assert [p.seconds for p in plan.impacts] == [1.09, 1.4, 1.45, 1.56]
    assert [r["impact_source_seconds"] for r in plan.guarded_peaks] == [1.10, 1.30, 1.50, 1.55]
    assert all(r["protected_cue"] == "Drop" for r in plan.guarded_peaks)
    assert plan.evidence["guarded_peak_count"] == 4


def test_guard_uses_resolved_impacts_not_raw_cues_or_peak_times(fixture):
    from framerudiments.sonic_impact_timing import ImpactTiming

    p = mixed_project(fixture, labels="[00:01.400]Drop\n")
    config = dict(source="cue+peak", cue_names=["Drop"], nudge_seconds=.1,
                  cue_peak_guards={"Drop": {"after_beats": .78}})
    peaks = [(1.65, 0, .8), (1.75, 0, 1.)]
    plan = ImpactTiming(p, config, peaks, ("Snare",), {0})
    assert [p.seconds for p in plan.impacts] == [1.5, 1.85]
    (hit,) = plan.guarded_peaks
    assert hit["anchor_source_seconds"] == 1.65
    assert hit["impact_source_seconds"] == 1.75 and hit["cue_impact_source_seconds"] == 1.5


@pytest.mark.parametrize(("change", "error"), [
    ({"source": "cue", "cue_peak_guards": {}}, r"requires cue\+peak source"),
    ({"cue_peak_guards": {"Missing": {}}}, "Unknown impact_timing.cue_peak_guards"),
    ({"cue_peak_guards": {"Drop": .5}}, "must be an object"),
    ({"cue_peak_guards": {"Drop": {"before_beats": -.5}}}, "outside"),
    ({"cue_peak_guards": {"Drop": {"after_beats": float("inf")}}}, "must be finite"),
])
def test_guard_settings_fail_early(fixture, change, error):
    with pytest.raises(ValueError, match=error):
        Compositor(mixed_project(fixture, **change))


def test_comet_bloom_only_projects_bright_visible_donors_and_turns_with_phase():
    from PIL import Image

    size = (129, 91)
    dark = Image.new("RGBA", size, (18, 20, 25, 255))
    plate = dark.copy()
    plate.paste((255, 255, 255, 255), (57, 40, 72, 52))
    palette = [(84, 62, 121), (133, 223, 255), (237, 159, 227), (255, 243, 193)]
    timing = dict(phase="impact", progress=1, strength=1)

    def draw(frame, phase):
        return render_impact("comet-bloom", size, frame, 0, 0, (.4, .4, .4), palette, 0,
                             dict(amount=1, phase=phase, density=.6, speed=.65), timing)

    assert draw(dark, 0).tobytes() == dark.tobytes()
    right, left = draw(plate, 0), draw(plate, .5)
    assert right.getpixel((84, 45)) != dark.getpixel((84, 45)) == left.getpixel((84, 45))
    assert left.getpixel((45, 45)) != dark.getpixel((45, 45)) == right.getpixel((45, 45))
    hidden = dark.copy()
    hidden.paste((255, 255, 255, 0), (57, 40, 72, 52))
    assert draw(hidden, 0).tobytes() == hidden.tobytes()


@pytest.mark.parametrize("mode", ["crosshatch-press", "salt-print"])
def test_print_responds_to_live_tones_without_flattening_them(mode):
    from PIL import Image

    size = (121, 93)
    plate = Image.new("RGBA", size, (32, 32, 32, 255))
    plate.paste((227, 227, 227, 255), (61, 0, size[0], size[1]))
    palette = [(32, 24, 41), (90, 56, 80), (183, 145, 114), (255, 240, 191)]
    timing = dict(phase="impact", progress=1, strength=1)
    options = dict(amount=1, phase=.16, density=.48, speed=.65)

    def render(pulse):
        return render_impact(mode, size, plate, 0, 0, (.2, .3, .4), palette, 17,
                             options, dict(timing, render_pulse_phase=pulse)).convert("L")

    sample = render(0)
    shadows = sample.crop((4, 4, 57, 88)).tobytes()
    lights = sample.crop((65, 4, 117, 88)).tobytes()
    assert len(set(shadows)) > 12 and len(set(lights)) > 8
    assert sum(shadows)/len(shadows) + 36 < sum(lights)/len(lights)
    assert sample.tobytes() != render(.5).tobytes()


@pytest.mark.parametrize("mode", ["zipper-split", "cylinder-roll"])
def test_axial_artwork_wraps_on_its_cycle_and_keeps_transparent_pixels_invisible(mode):
    from PIL import Image

    size = (131, 83)
    plate = Image.new("RGBA", size, (25, 42, 57, 255))
    plate.paste((218, 170, 96, 210), (9, 6, 52, 71))
    plate.paste((80, 205, 250, 0), (90, 4, 130, 46))
    palette = [(21, 32, 58), (244, 150, 140), (113, 229, 203), (255, 245, 189)]
    options = dict(amount=1, phase=.12, density=.55, speed=.7)

    def render(pulse):
        timing = dict(phase="hold", progress=1, strength=1, render_pulse_phase=pulse)
        return render_impact(mode, size, plate, 0, 0, (.56, .3, .4), palette, 0, options, timing)

    pose = render(.375)
    assert pose.getchannel("A").tobytes() == plate.getchannel("A").tobytes()
    assert pose.tobytes() == render(1.375).tobytes()
    assert pose.tobytes() != render(.875).tobytes()


def test_chroma_dial_changes_hues_without_changing_neutral_pixels_or_luma():
    from PIL import Image

    size = (107, 81)
    plate = Image.new("RGBA", size, (225, 225, 225, 255))
    plate.paste((18, 121, 180, 255), (12, 7, 61, 69))
    palette = [(255, 69, 94), (246, 198, 58), (67, 230, 188), (81, 118, 239), (217, 77, 238)]
    options = dict(amount=1, phase=.1, density=.6, speed=.53)

    def draw(pulse):
        timing = dict(phase="hold", progress=1, strength=1, render_pulse_phase=pulse)
        return render_impact("chroma-dial", size, plate, 0, 0, (.32, .5, .4), palette, 17, options, timing)

    original, recoloured = plate.getpixel((43, 29)), draw(.5).getpixel((43, 29))
    assert recoloured != original and recoloured != draw(0).getpixel((43, 29))
    assert draw(.5).getpixel((100, 12)) == plate.getpixel((100, 12))
    assert abs(sum(w*(a-b) for w, a, b in zip((.2126, .7152, .0722), recoloured[:3], original[:3]))) <= .5


def test_lens_ghosts_reflect_visible_highlights_not_hidden_rgb():
    from PIL import Image

    size = (131, 107)
    plate = Image.new("RGBA", size, (18, 20, 25, 255))
    lit = plate.copy()
    hidden = plate.copy()
    lit.paste((255, 255, 255, 255), (9, 41, 32, 65))
    hidden.paste((255, 255, 255, 0), (9, 41, 32, 65))
    palette = [(97, 255, 206), (255, 160, 131), (158, 185, 255), (242, 177, 235)]
    timing = dict(phase="impact", progress=1, strength=1)
    options = dict(amount=1, phase=0, density=.59, speed=.50)

    def draw(frame):
        return render_impact("lens-ghosts", size, frame, 0, 0, (.3, .4, .2), palette, 0, options, timing)

    untouched = plate.crop((74, 31, 131, 76)).tobytes()
    assert draw(plate).tobytes() == plate.tobytes()
    assert draw(hidden).tobytes() == hidden.tobytes()
    assert draw(lit).crop((74, 31, 131, 76)).tobytes() != untouched


@pytest.mark.filterwarnings("error:invalid value encountered:RuntimeWarning")
def test_new_artwork_batch_uses_visibly_distinct_current_frame_treatments():
    from PIL import Image

    size = (109, 77)
    plate = Image.new("RGBA", size, "#2e2045")
    brush = ImageDraw.Draw(plate)
    brush.ellipse((18, 10, 70, 54), fill="#fef3cc", outline="#3debcf", width=3)
    brush.rectangle((61, 28, 97, 65), fill="#4ba7ea")
    brush.line((11, 55, 91, 9), fill="#fe9e9e", width=3)
    timing = dict(phase="hold", progress=1, strength=1, render_pulse_phase=.32)
    palette = [(25, 32, 58), (255, 77, 101), (73, 207, 232), (246, 224, 160)]
    options = dict(amount=1, phase=.095, density=.59, speed=.60)
    modes = ("chroma-dial", "lens-ghosts", *ENCORE_MODES, *STUDIO_MODES)
    pixels = {render_impact(mode, size, plate, 2, 6, (.6, .4, .5), palette, 19, options, timing).tobytes()
              for mode in modes}
    assert len(pixels) == len(modes) == 24 and plate.tobytes() not in pixels


@pytest.mark.filterwarnings("error:invalid value encountered:RuntimeWarning")
def test_chromatic_bleed_deposits_from_edges_but_not_uniform_fields():
    from PIL import Image

    size = (119, 81)
    plate = Image.new("RGBA", size, "#202839")
    source = plate.copy()
    source.paste("#f5d0a0", (60, 7, 110, 74))
    options = dict(amount=1, phase=0, density=.6, speed=.65)
    palette = [(38, 33, 60), (240, 83, 120), (95, 190, 255), (255, 228, 178)]
    timing = dict(phase="hold", progress=1, strength=1, pulse_phase=.21)

    def draw(value):
        return render_impact("chromatic-bleed", size, value, 0, 0, (.6, .25, .35),
                             palette, 0, options, timing)

    assert draw(plate).tobytes() == plate.tobytes()
    bleed = draw(source)
    assert bleed.getpixel((57, 41)) != source.getpixel((57, 41))
    assert bleed.crop((2, 20, 35, 61)).tobytes() == source.crop((2, 20, 35, 61)).tobytes()
