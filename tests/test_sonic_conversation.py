"""Causal cohorts, true onset gaps, and seeks on the same source-time chart."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_conversation import StemConversation, cohort_index
import test_sonic_visualisers as shared

fixture = shared.fixture


def test_nearby_onsets_do_not_chain_forever():
    rows = [(0.0, 0, 0.9), (0.032, 1, 0.8), (0.064, 2, 0.7)]
    a, b = cohort_index(rows, 0.04)
    assert a.lanes == (0, 1) and b.lanes == (2,)
    assert a.last == 0.032 and a.closed == 0.04
    assert (a.first_lane, a.last_lane) == (0, 1)


def test_causal_relationships_and_stable_gap(fixture):
    project = shared.build(fixture, "stem-conversation")
    peaks = [(0.5, 0, 0.9), (0.53, 1, 0.7), (0.71, 2, 0.8), (1.23, 0, 0.65)]
    view = StemConversation(
        project,
        dict(together_seconds=0.04, reply_seconds=0.28, gap_seconds=0.35),
        peaks,
        ["Bass", "Drums", "Synth"],
    )
    before = view.at(0.52)[0]
    assert [x["lane"] for x in before["visible_hits"]] == ["Bass"]
    assert before["together"] == []
    grouped = view.at(0.54)[0]
    assert grouped["together"] == [dict(start_seconds=0.5, end_seconds=0.53, lanes=["Bass", "Drums"])]
    assert view.at(0.72)[0]["replies"] == []
    linked = view.at(0.76)[0]["replies"]
    assert linked[0]["from_seconds"] == 0.53
    assert linked[0]["to_seconds"] == 0.71 and linked[0]["delay_seconds"] == pytest.approx(0.18)
    assert linked[0]["from_lanes"] == ["Bass", "Drums"] and linked[0]["to_lanes"] == ["Synth"]
    assert view.at(1.2)[0]["onset_free_spans"][-1] == dict(start_seconds=0.71, end_seconds=1.2)
    assert view.at(1.24)[0]["onset_free_spans"][-1] == dict(start_seconds=0.71, end_seconds=1.23)


def test_same_lane_does_not_count_as_reply(fixture):
    project = shared.build(fixture, "stem-conversation")
    rows = [(0.15, 0, 0.6), (0.28, 0, 0.9)]
    assert not StemConversation(project, {}, rows, ["Kick", "Snare"]).at(0.4)[0]["replies"]


def test_native_report_seek_and_repeat_preserve_original_onset_pixels(fixture):
    def style(cfg):
        cfg["conversation"] = {"together_seconds": 0.035, "reply_seconds": 0.25, "gap_seconds": 0.3}

    project = shared.build(fixture, "stem-conversation", changes=style, repeats=2)
    with closing(Compositor(project, layer_cache=False)) as c:
        opening = c.frame(14)[0].tobytes()
        assert c.frame_reports()["sonic"]["conversation"]["visible_hits"] == []
        after = c.frame(18)[0].tobytes()
        report = c.frame_reports()["sonic"]["conversation"]
        assert [row["source_seconds"] for row in report["visible_hits"]] == [0.5, 0.53125, 0.546875]
        assert report["together"][0]["lanes"] == ["Kick", "Snare"]
        assert after != opening
        assert after == c.frame(138)[0].tobytes() == c.frame(18)[0].tobytes()
    with pytest.raises(ValueError, match="two named peak"):
        Compositor(shared.build(fixture, "stem-conversation", changes=lambda cfg: cfg["peaks"].pop()))


def test_caps_dense_visible_onsets(fixture):
    project = shared.build(fixture, "stem-conversation")
    rows = [(i / 250, i % 2, 0.8) for i in range(400)]
    report = StemConversation(project, {}, rows, ["One", "Two"]).at(1.6)[0]
    assert len(report["visible_hits"]) == 128 and report["omitted_hits"] == 272
