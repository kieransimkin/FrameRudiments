"""Authored circuit routing is exact, source-timed and latched at each peak."""

from contextlib import closing
from hashlib import sha256

import pytest

from framerudiments import Compositor, Project
import test_sonic_visualisers as shared

fixture = shared.fixture


def make_project(fixture, repeats=1, changes=None):
    base = shared.build(fixture, "circuit-atlas", repeats=repeats)
    root = fixture[3]
    cues = root / "patchbay.lrc"
    cues.write_text("[00:00.520]Patch\n", encoding="utf-8")
    ref = dict(path=cues.name, sha256=sha256(cues.read_bytes()).hexdigest())
    layer = base.data["layers"][0]
    layer["circuit"] = dict(
        nodes=[
            dict(id="start", label="Source", at=[0.12, 0.5]),
            dict(id="upper", label="Bus", at=[0.5, 0.25]),
            dict(id="lower", label="Fork", at=[0.5, 0.75]),
            dict(id="out", label="Out", at=[0.85, 0.5]),
        ],
        routes=[
            dict(id="direct", lane="Kick", via=["start", "upper", "out"], travel_seconds=0.8),
            dict(id="fork", lane="Kick", via=["start", "lower", "out"], travel_seconds=0.6, gain=0),
        ],
    )
    layer["stage_track"] = dict(cues=dict(Patch=dict(state=dict(route_direct=0, route_fork=1))))
    if changes:
        changes(layer)
    return Project(dict(base.data, cues=ref), root)


def test_cue_reroutes_new_launches_not_old_packets_and_repeats(fixture):
    with closing(Compositor(make_project(fixture, repeats=2), layer_cache=False)) as c:

        def frame(i):
            image, _ = c.frame(i)
            return image.tobytes(), c.frame_reports()["sonic"]["circuit"]

        before = frame(15)
        assert before[1]["stage"]["name"] == "Default"
        assert [(p["route"], p["launch_source_seconds"]) for p in before[1]["packets"]] == [("direct", 0.5)]
        cue = frame(16)[1]
        assert cue["stage"]["name"] == "Patch" and cue["stage"]["cue_seconds"] == 0.52
        assert cue["route_gains"] == {"direct": 0, "fork": 1}
        assert [p["route"] for p in cue["packets"]] == ["direct"]
        both = frame(17)
        old, new = both[1]["packets"]
        assert (old["route"], new["route"]) == ("direct", "fork")
        assert old["latched_gain"] == new["latched_gain"] == 1
        assert new["launch_source_seconds"] == 0.546875
        assert old["arrival_source_seconds"] == pytest.approx(1.3)
        assert new["arrival_source_seconds"] == pytest.approx(1.146875)
        at = frame(39)[1]
        assert [p["phase"] for p in at["packets"]] == ["arrived", "arrived"]
        assert all(p["progress"] == 1 for p in at["packets"])
        assert both[0] != before[0] and frame(137) == both == frame(17)


def test_branching_fans_out_from_the_same_original_peak(fixture):
    def branches(layer):
        layer["circuit"]["routes"][1]["gain"] = 0.5

    with closing(Compositor(make_project(fixture, changes=branches), layer_cache=False)) as c:
        c.frame(15)
        a, b = c.frame_reports()["sonic"]["circuit"]["packets"]
        assert a["launch_source_seconds"] == b["launch_source_seconds"] == 0.5
        assert a["strength"] == pytest.approx(b["strength"] * 2)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda layer: layer["circuit"]["routes"][0].update(via=["start", "start"]), "distinct existing"),
        (lambda layer: layer["circuit"]["routes"][0].update(lane="No lane"), "existing peak lane"),
        (
            lambda layer: layer["stage_track"]["cues"]["Patch"]["state"].update(route_missing=1),
            "Unknown scene state",
        ),
    ],
)
def test_reject_bad_authored_routing(fixture, edit, message):
    with pytest.raises(ValueError, match=message):
        Compositor(make_project(fixture, changes=edit))


def test_disabled_audio_leaves_configured_cue_routing(fixture):
    with closing(
        Compositor(
            make_project(fixture, changes=lambda c: c["circuit"].update(reactive=False)), layer_cache=False
        )
    ) as c:
        c.frame(17)
        status = c.frame_reports()["sonic"]["circuit"]
        assert status["route_gains"] == {"direct": 0, "fork": 1} and not status["packets"]
