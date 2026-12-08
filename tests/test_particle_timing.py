"""Cross-layer qualification of musical scheduling and paint-time native controls."""
from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.io import sha256
from framerudiments.particle_timing import BeatCells
from test_music_motion import record
from test_particle_program import fixture, layer, make, node  # noqa: F401 - fixture


def pulse(target, interval):
    return dict(target="style."+target, axis="pulse", range=interval,
                motion=dict(kind="beat-envelope", hold=.08, release=.17, curve="linear"))


def tempo(inputs):
    root = inputs[3]
    path = root/"native-grid.json"
    path.write_text('{"beats":[0,0.5,1.0,1.6,2.2,2.6,3.0,3.4,3.8,4.2]}',encoding="utf-8")
    return dict(beat_grid=dict(path=path.name, sha256=sha256(path)),
                authority="authored variable grid", status="synthetic")


def test_apex_alignment_samples_launch_kinematics_at_the_target(fixture):  # noqa: F811
    comet = node(children=[dict(event="apex",node="spark")])
    comet["style"].update(gravity=1.6)
    # At either selected downbeat the root sees full native energy, even
    # though the anticipated launch lies on completely different beat phases.
    comet["modulations"] = [pulse("speed", [.4,1.2])]
    p = make(fixture, layer(dict(root=comet,spark=node()),dict(beats=[2,6],align_event="apex")),
             clock=tempo(fixture))
    with closing(Compositor(p)) as owner, closing(Compositor(p,layer_cache=False)) as cold:
        vm = owner.layers[0].program
        assert vm.roots == pytest.approx([.25,2.25])
        for frame, expected in ((30,1.0),(90,3.0)):
            golden = owner.frame(frame)[0].tobytes()
            report = owner.frame_reports()["fx"]
            assert report["events"] == {"apex":1}
            assert report["beat_targets"][0]["target_seconds"] == pytest.approx(expected)
            cold.frame(frame-3)
            assert cold.frame(frame)[0].tobytes() == golden
            assert cold.frame_reports()["fx"] == report


def test_death_alignment_locks_actual_expiry(fixture):  # noqa: F811
    bubble = node(children=[dict(event="death",node="pop")])
    bubble["style"]["lifetime"] = .37
    p=make(fixture,layer(dict(root=bubble,pop=node()),dict(beats=[4],align_event="death")),clock=tempo(fixture))
    with closing(Compositor(p)) as owner:
        assert owner.layers[0].program.roots == pytest.approx([1.83])
        owner.frame(65)
        assert not owner.frame_reports()["fx"]["events"]
        owner.frame(66)
        assert owner.frame_reports()["fx"]["events"] == {"death":1}
        assert owner.frame_reports()["fx"]["beat_targets"][0]["beat"] == 4


def test_swing_and_accents_follow_variable_grid(fixture):  # noqa: F811
    root = node()
    root["style"]["burst_count"] = 4
    p=make(fixture,layer(dict(root=root),dict(grid=dict(every_beats=1,subdivision=2,
                                                       swing=.25,accents=[1,.5,0,.25]))),clock=tempo(fixture))
    with closing(Compositor(p)) as owner:
        vm=owner.layers[0].program
        assert [mark.beat for mark in vm.root_marks[:4]] == pytest.approx([0,.625,1.625,2])
        assert vm.roots[:4] == pytest.approx([0,.3125,.8125,1.])
        assert [vm._tree(i,vm.roots[i])[2] for i in range(4)] == [4,2,1,4]
    grid=BeatCells(dict(subdivision=2,swing=.25,mode="next",window_beats=.2),snap=True)
    assert grid.snap(.51) == .625
    assert grid.snap(.2) == .2


def test_cues_quantize_once_per_beat_without_moving_distant_cues(fixture):  # noqa: F811
    path=fixture[3]/"moves.lrc"
    path.write_text("[00:00.94][SECTION: HIT]\n[00:01.04][SECTION: HIT]\n[00:01.31][SECTION: HIT]\n",
                    encoding="utf-8")
    cfg=layer(dict(root=node()),dict(cue_labels=["HIT"],quantize=dict(subdivision=1,window_beats=.15)))
    p=make(fixture,cfg,clock=tempo(fixture),cues=dict(path=path.name,sha256=sha256(path)))
    with closing(Compositor(p)) as owner:
        assert owner.layers[0].program.roots == pytest.approx([1.,1.31])
        owner.frame(30)
        report=owner.frame_reports()["fx"]
        assert report["births"] == 1 and report["beat_targets"][0]["beat"] == 2


def test_pinned_native_recording_onset_gates_and_quantizes(fixture):  # noqa: F811
    ref=record(fixture[3])
    cfg=layer(dict(root=node()),dict(signal=dict(motion=dict(kind="analysis",file=ref,axes=["peak"],
            response="pulse",outside="quiet"),axis="value",threshold=.6,release=.15,cooldown_beats=.5),
            quantize=dict(subdivision=1,window_beats=.2)))
    with closing(Compositor(make(fixture,cfg))) as owner:
        vm=owner.layers[0].program
        assert vm.roots == pytest.approx([.5])
        owner.frame(15)
        report=owner.frame_reports()["fx"]
        assert report["births"] == 1 and report["beat_targets"][0]["trigger"] == "signal"
        assert any(pin["sha256"] == ref["sha256"] for pin in owner.project.inputs)


def test_live_path_and_pixels_while_particle_is_already_alive(fixture):  # noqa: F811
    comet=node(trail=dict(seconds=.3,samples=8))
    comet["style"].update(speed=.1,lifetime=1.9)
    baseline=layer(dict(root=comet),dict(beats=[0]))
    live=node(trail=dict(seconds=.3,samples=8),live_modulations=[pulse("path_x",[0,.2]),
              pulse("size",[3,11]),pulse("hue",[0,12]),pulse("trail_opacity",[.1,.7])])
    live["style"].update(comet["style"])
    p=make(fixture,layer(dict(root=live),dict(beats=[0])))
    with closing(Compositor(p)) as on, closing(Compositor(make(fixture,baseline))) as off:
        actor=on.layers[0].program._tree(0,0)[0][0]
        old=on.layers[0].program._live(actor,.4)[1]
        current=on.layers[0].program._live(actor,.5)[1]
        assert current["x"]-old["x"] == pytest.approx(.2)
        saved=on.frame(15)[0].tobytes()
        result=on.frame_reports()["fx"]
        assert result["births"]==0 and result["live_modulations"]["root"]["style.path_x"]["value"] == .2
        assert saved != off.frame(15)[0].tobytes()
        on.frame(40)
        assert on.frame(15)[0].tobytes() == saved


@pytest.mark.parametrize("setup",[
    dict(beats=[1],align_event="impact"), dict(beats=[1],align_event="apex",lead_seconds=.1),
    dict(rate=5,quantize={}), dict(beats=[1],grid={}), dict(grid=dict(subdivision=33)),
    dict(beats=[1],align_event="apex"), dict(beats=[1],align_event="death"),
])
def test_bad_music_control_configuration_fails_closed(fixture,setup):  # noqa: F811
    with pytest.raises(ValueError):
        Compositor(make(fixture,layer(dict(root=node()),setup)))
