"""Whole-excerpt energy data and exact section transitions on the native clock."""

from contextlib import closing
from hashlib import sha256

import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_energy_map import EnergyMap, section_boundaries, summarize_sections
import test_sonic_visualisers as shared

fixture = shared.fixture


def test_section_summary_weights_fractional_boundaries_without_retiming():
    rows = [(0.0, 0.5, (0.0, 0.2, 0.4)), (0.5, 1.0, (1.0, 0.2, 0.1))]
    a, b = summarize_sections(rows, [(0.0, "First"), (0.25, "Second")], 1.0)
    assert a["mean"] == pytest.approx((0, 0.2, 0.4))
    assert b["mean"] == pytest.approx((2 / 3, 0.2, 0.2))
    assert b["peak"] == pytest.approx((1, 0.2, 0.4))
    assert b["delta"] == pytest.approx((2 / 3, 0, -0.2))


def test_sections_preserve_carry_simultaneous_override_and_named_repeats():
    rows = [
        dict(cycle=0, source_seconds=t, text=text)
        for t, text in [
            (0, "Intro"),
            (1, "Verse"),
            (2.1, "Old"),
            (2.1, "Chorus"),
            (2.8, "Chorus"),
            (3, "End"),
        ]
    ]
    rows += [dict(cycle=1, source_seconds=2.3, text="No")]
    assert section_boundaries(rows, 1.5, 3) == [(1.5, "Verse"), (2.1, "Chorus"), (2.8, "Chorus")]


def test_native_switch_respects_cue_seconds_and_repeats(fixture):
    root = fixture[3]
    cues = root / "sections.lrc"
    cues.write_text("[00:00.000]Intro\n[00:01.035]Drop\n", encoding="utf-8")
    p = shared.build(fixture, "section-energy-map", repeats=2)
    proj = Project(
        dict(p.data, cues=dict(path=cues.name, sha256=sha256(cues.read_bytes()).hexdigest())), root
    )
    with closing(Compositor(proj, layer_cache=False)) as c:
        earlier = c.frame(31)[0].tobytes()
        assert c.frame_reports()["sonic"]["energy_map"]["section"]["name"] == "Intro"
        later = c.frame(32)[0].tobytes()
        section = c.frame_reports()["sonic"]["energy_map"]["section"]
        assert section["name"] == "Drop" and section["start_seconds"] == 1.035
        assert section["delta"][0] > 0
        assert earlier != later
        assert later == c.frame(152)[0].tobytes() == c.frame(32)[0].tobytes()


def test_budget_and_cue_free_map(fixture):
    base = shared.build(fixture, "section-energy-map")
    # A bounded overview decimates long input instead of allocating one bin per frame.
    data = dict(base.data, audio=dict(base.data["audio"], end_sample=8000 * 300))
    project = Project(data, fixture[3])
    calls = []

    def measure(seconds):
        calls.append(seconds)
        return (0.1, 0.3, 0.2)

    view = EnergyMap(project, dict(sample_seconds=0.01, sections=False), measure, [])
    assert len(calls) == 8192 and min(calls) > 0 and max(calls) < 300
    report = view.report(299, (0.1, 0.3, 0.2))
    assert report["section"]["name"] == "" and report["section"]["end_seconds"] == 300
    assert report["quieter_bands"] == ["low"]


def test_energy_map_requires_pinned_spectrum(fixture):
    with pytest.raises(ValueError, match="requires a spectrum"):
        Compositor(shared.build(fixture, "section-energy-map", changes=lambda cfg: cfg.pop("spectrum")))
