"""Timed cue control changes and one-shot events use source time and deterministic replay."""
import json
from hashlib import sha256

import pytest

from framerudiments import Compositor, Project
import test_sprite_groups as shared

fixture = shared.fixture


def as_pin(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def test_project_lrc_cue_changes_replay_on_repeat_and_restore_defaults(fixture):
    payload, _, predator, root = fixture
    path = root / "structure.lrc"
    path.write_text("[00:00.25]Gather\n[00:01.00]Break\n[00:01.50]\n", encoding="utf8")
    cfg = dict(predator=dict(asset=predator, spawn_mode="cue", lifetime_beats=.3),
        cue_actions={
            "Gather": dict(style=dict(mode="beacon-gather"), spawn_predator=True),
            "Break": dict(style=dict(mode="scatter-burst", count=18, speed=.35),
                          individuals=[dict(index=0, controls=dict(width=25))], spawn_predator=True),
        }, modulations=[dict(target="style.speed", axis="x", range=[.01,.02], combine="add",
                             motion=dict(kind="named",pattern="circle"))])
    audio = dict(payload["audio"], start_sample=4000, end_sample=24000, repeats=2)
    a = shared.compositor(fixture, cfg, cues=as_pin(path), audio=audio)
    cold = shared.compositor(fixture, cfg, cues=as_pin(path), audio=audio)
    try:
        group = a.layers[0]
        assert group._style(0)[0]["mode"] == "beacon-gather"
        assert not group._state(0).predators  # carried-in cue is not entered
        assert group._style(29)[0]["mode"] == "beacon-gather"
        assert group._style(30)[0]["mode"] == "scatter-burst"
        assert .36 <= group._style(30)[0]["speed"] <= .37
        assert len(group._state(30).bodies) == 18
        assert [x.birth for x in group._state(30).predators] == [2]
        assert not group._state(40).predators
        assert group._style(60)[0]["mode"] == "flock"
        assert group._style(150)[0]["mode"] == "beacon-gather"
        assert not group._state(150).predators
        assert [x.birth for x in group._state(180).predators] == [7]
        expected = a.frame(90)[0].tobytes()
        assert expected == cold.frame(90)[0].tobytes()
        assert cold.frame_reports()["group"]["individuals"]["style.0"]["controls"]["width"] == 25
        cold.frame(5)
        assert cold.frame(90)[0].tobytes() == expected
    finally:
        a.close()
        cold.close()


def test_pinned_per_layer_json_changes_properties_and_fires_once(fixture):
    payload, original, predator, root = fixture
    path = root / "cues.json"
    rows = [
        dict(seconds=.2,label="kick",update=dict(style=dict(mode="vortex",count=6),
              predator=dict(spawn_count=2, max_active=2), spawn_predator=True,
              predator_individuals=[dict(index=1,controls=dict(opacity=.37))])),
        dict(seconds=.27,label="still",update=dict(style=dict(mode="shoal"))),
        dict(seconds=.4,label="kick",update=dict(style=dict(mode="figuRe-eight"))),
    ]
    def save(events, digest):
        path.write_text(json.dumps(dict(schema="framerudiments.sprite-cues.v1",
              source_sha256=digest, events=events)), encoding="utf8")
    good_sha = payload["audio"]["source"]["sha256"]
    config = dict(original, predator=dict(asset=predator, spawn_mode="cue"))
    save(rows, good_sha)
    cfg = dict(config, cue_file=as_pin(path))
    with pytest.raises(ValueError,match="expected one of"):
        Compositor(Project(dict(payload,layers=[cfg]),root))
    save(rows[:-1], "3"*64)
    with pytest.raises(ValueError,match="different audio source"):
        Compositor(Project(dict(payload,layers=[dict(cfg,cue_file=as_pin(path))]),root))
    save(rows[:-1],good_sha)
    comp = Compositor(Project(dict(payload,layers=[dict(cfg,cue_file=as_pin(path))]),root))
    try:
        comp.frame(6)
        data = comp.frame_reports()["group"]
        assert data["cue"]["label"] == "kick" and data["count"] == 6
        assert len(data["predators"]) == 2
        assert data["individuals"]["predator.1"]["controls"]["opacity"] == .37
        assert [p.birth for p in comp.layers[0]._state(15).predators] == pytest.approx([.4,.4])
        assert comp.layers[0]._style(17)[0]["mode"] == "shoal"
    finally:
        comp.close()


def test_local_cd_cue_and_same_sample_clear_uses_last_event(fixture):
    _, _, _, root = fixture
    path = root / "clips.cue"
    path.write_text('TITLE "Swirl"\nINDEX 01 00:00:15\nTITLE "Scatter"\nINDEX 01 00:00:15\n',
                    encoding="utf8")
    comp = shared.compositor(fixture, dict(cue_file=as_pin(path), cue_actions={
        "Swirl": dict(style=dict(mode="vortex")),
        "Scatter": dict(style=dict(mode="scatter-burst")),
    }))
    try:
        assert comp.layers[0]._style(11)[0]["mode"] == "flock"
        assert comp.layers[0]._style(12)[0]["mode"] == "scatter-burst"
    finally:
        comp.close()
