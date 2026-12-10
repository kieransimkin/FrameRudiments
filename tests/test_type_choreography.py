"""Actual compositor pixels for beat-staggered, lead-protecting titles."""

from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import re

import numpy as np
from PIL import ImageFont
import pytest

from framerudiments import Compositor, Project
from framerudiments.type_choreography import Settle, _unit_outlines
import test_sonic_visualisers as shared

fixture = shared.fixture
pin_record = shared.pin_record


def pin(path):
    return dict(path=str(path), sha256=sha256(path.read_bytes()).hexdigest())


def font_path():
    configured = os.environ.get("FRAMERUDIMENTS_TEST_FONT")
    if configured:
        return Path(configured)
    try:
        return Path(ImageFont.truetype("DejaVuSans.ttf", 12).path)
    except OSError:
        pytest.skip("Set FRAMERUDIMENTS_TEST_FONT to an available font")


def build(fixture, *, edit=None, repeats=1, cue=False, temporal=1, variable=False, start_sample=0):
    payload, _, _, root = fixture
    recording = pin_record(root, payload["audio"]["source"]["sha256"])
    cfg = dict(
        id="title",
        type="type-choreography",
        bounds=[6, 10, 234, 140],
        text="NEON BEAT",
        style=dict(box=[34, 30, 208, 114], font_size=30, stroke=1),
        hats=dict(file=recording, axes=["hit"], threshold=0.04, release_seconds=0.08),
        bass=dict(file=recording, frequency_hz=[35, 180]),
        choreography=dict(stagger_beats=0.15, drift_px=22, flick_px=21),
    )
    if cue:
        path = root / "title-cues.lrc"
        path.write_text("[00:01.00]Muted\n[00:01.50]Reprise\n", encoding="utf-8")
        payload = dict(payload, cues=pin(path))
        cfg["stage_track"] = dict(cues={"Muted": {"state": {"response": 0}},
                                        "Reprise": {"state": {"response": 1}}})
    if variable:
        grid = root / "type-tempo.json"
        grid.write_text('{"beats": [0, 0.5, 1.2, 1.45, 2.4, 2.9, 3.5, 4.0]}', encoding="utf-8")
        payload = dict(payload, clock=dict(status="confirmed", authority="test accents", beat_grid=pin(grid)))
    if edit:
        edit(cfg)
    return Project(
        dict(payload, layers=[cfg], font=pin(font_path()), audio=dict(payload["audio"], repeats=repeats, start_sample=start_sample),
             render_quality={"spatial_scale": 2, "temporal_samples": temporal, "antialias": 0}), root
    )


def base_only(cfg):
    cfg["stage_track"] = dict(default={"response": 0}, cues={
        key: {"state": {"response": 0}}
        for key in cfg.get("stage_track", {}).get("cues", {})
    })


def test_actual_title_pixels_protected_and_warm_repeat_cold_seek_match(fixture):
    with (closing(Compositor(build(fixture, repeats=2))) as warm,
          closing(Compositor(build(fixture, repeats=2), layer_cache=False)) as cold,
          closing(Compositor(build(fixture, edit=base_only))) as plain):
        at_hit = warm.frame(15)[0]
        report = warm.frame_reports()["title"]
        assert report["bass"] == pytest.approx(0.8)
        assert report["hats"][0] > 0.8 and all(v == 0 for v in report["hats"][1:])
        warm.frame(10)
        warm.frame(23)
        assert at_hit.tobytes() == warm.frame(15)[0].tobytes() == cold.frame(15)[0].tobytes()
        assert warm.frame_reports()["title"] == report
        assert at_hit.tobytes() == warm.frame(135)[0].tobytes()
        assert warm.frame_reports()["title"] == report
        title = plain.frame(15)[0]
        assert at_hit.tobytes() != title.tobytes()
        layer = warm.layers[0]
        x0, y0, x1, y1 = layer.bounds
        mask = np.asarray(layer.lead.getchannel("A")) > 0
        assert np.array_equal(np.asarray(at_hit)[y0:y1, x0:x1][mask], np.asarray(title)[y0:y1, x0:x1][mask])
        assert at_hit.getpixel((0, 0)) == title.getpixel((0, 0))
        assert warm.evidence()["type_choreography"]["title"]["lead_protected"]
        assert len(warm.project.inputs) == 3


def test_authored_cue_changes_and_exact_bar_settle_reveal_untouched_title(fixture):
    with (closing(Compositor(build(fixture, cue=True))) as active,
          closing(Compositor(build(fixture, cue=True, edit=base_only))) as plain):
        for f in (0, 30, 42, 60):
            assert active.frame(f)[0].tobytes() == plain.frame(f)[0].tobytes()
        assert active.frame_reports()["title"]["settle"] == 0
        active.frame(30)
        assert active.frame_reports()["title"]["stage"]["name"] == "Muted"
        assert active.frame(45)[0].tobytes() != plain.frame(45)[0].tobytes()
        assert active.frame_reports()["title"]["stage"]["name"] == "Reprise"
        assert active.frame(66)[0].tobytes() != plain.frame(66)[0].tobytes()


def test_pinned_hats_and_bass_are_independent_distinct_drivers(fixture):
    def no_bass(cfg):
        del cfg["bass"]

    def no_hats(cfg):
        cfg["stage_track"] = dict(default={"hats": 0})

    with (closing(Compositor(build(fixture))) as both,
          closing(Compositor(build(fixture, edit=no_bass))) as hats,
          closing(Compositor(build(fixture, edit=no_hats))) as bass):
        frames = {comp.frame(15)[0].tobytes() for comp in (both, hats, bass)}
        assert len(frames) == 3
        assert hats.frame_reports()["title"]["bass"] == 0.0
        assert bass.frame_reports()["title"]["hats"] == [0] * 8
        both.frame(19)
        strengths = both.frame_reports()["title"]["hats"]
        assert strengths[0] == 0.0 and strengths[1] > 0


@pytest.mark.parametrize("mutation,match", [
    (lambda cfg: cfg["bass"].update(source_sha256="a" * 64), "source_sha256"),
    (lambda cfg: cfg["bass"].update(axes=["low"]), "either axes"),
    (lambda cfg: cfg["choreography"].update(settle={"hold_beats": 4, "recover_beats": 1}), "fit the downbeat"),
    (lambda cfg: cfg["style"].update(box=[0, 0, 10, 10]), "must be inside"),
    (lambda cfg: cfg["bass"].update(source_offset_seconds=1), "cover the source excerpt"),
])
def test_reject_mismatched_signals_and_invalid_placement(fixture, mutation, match):
    with pytest.raises(ValueError, match=re.escape(match)):
        Compositor(build(fixture, edit=mutation))


def test_shaped_row_fallback_preserves_marks_and_ligatures():
    font = ImageFont.truetype(str(font_path()), 36)
    assert _unit_outlines(font, "A\u0301bc") == ((("A\u0301bc", 0.0),), "shaped-row")
    rows, mode = _unit_outlines(font, "STAR LIGHTS")
    assert mode == "glyphs" and "".join(unit for unit, _ in rows) == "STARLIGHTS"
    if _unit_outlines(font, "ffi")[1] == "shaped-row":
        assert _unit_outlines(font, "ffi")[0] == (("ffi", 0.0),)
    for beat in (-2.5, 1.5, 5.5):
        settle = Settle({"phase_beats": 1.5, "hold_beats": 0, "recover_beats": 0.5})
        assert settle.at(beat) == 0 and 0 < settle.at(beat + 0.25) < 1 and settle.at(beat + 0.5) == 1


def test_subframe_render_keeps_seeking_deterministic(fixture):
    with closing(Compositor(build(fixture, temporal=2))) as compositor:
        at_hit = compositor.frame(15)[0]
        assert at_hit.tobytes() != compositor.frame(10)[0].tobytes()
        assert at_hit.tobytes() == compositor.frame(15)[0].tobytes()


def test_variable_beat_clock_delays_the_slot_on_the_source_grid(fixture):
    with (closing(Compositor(build(fixture))) as fixed,
          closing(Compositor(build(fixture, variable=True))) as variable,
          closing(Compositor(build(fixture, variable=True, edit=base_only))) as plain):
        fixed.frame(18)
        variable.frame(18)
        # 0.60s is beat 1.20 on the fixed clock, but beat 1.143 on the
        # variable clock. In the latter case slot 2 is still just before the
        # 0.50s hit; on the fixed clock that slot already sees the transient.
        assert fixed.frame_reports()["title"]["hats"][1] > 0
        assert variable.frame_reports()["title"]["hats"][1] == 0
        assert variable.frame(72)[0].tobytes() == plain.frame(72)[0].tobytes()
        assert variable.frame_reports()["title"]["source_beat"] == pytest.approx(4)
        variable.frame(19)
        assert variable.frame_reports()["title"]["hats"][1] > 0


def test_complex_title_renders_without_splitting_and_ignores_preroll(fixture):
    def accented(cfg):
        cfg["text"] = "E\u0301cho"
        cfg["choreography"]["settle"] = {"phase_beats": 0.5}

    with closing(Compositor(build(fixture, edit=accented, start_sample=4400))) as compositor:
        compositor.frame(0)
        assert len(compositor.frame_reports()["title"]["hats"]) == 1
        assert compositor.evidence()["type_choreography"]["title"]["shaping"] == ["shaped-row"]
        assert compositor.frame(0)[0].getbbox() is not None

    with closing(Compositor(build(fixture, start_sample=4400))) as compositor:
        compositor.frame(0)
        assert compositor.frame_reports()["title"]["hats"][0] > 0
        assert not any(compositor.frame_reports()["title"]["hats"][1:])
