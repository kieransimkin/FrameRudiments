"""Separate scene, spectral, transient and beat controls for Pressure Emblem."""

from contextlib import closing
from hashlib import sha256

from PIL import Image, ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_stage_track import StageTrack
import test_sonic_visualisers as shared

fixture = shared.fixture


def pin(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def base(fixture, *, cues=True, reactive=True, repeats=1):
    data, _, _, root = fixture
    recording = shared.pin_record(root, data["audio"]["source"]["sha256"])
    art = Image.new("RGBA", (96, 96))
    ImageDraw.Draw(art).polygon(
        [(48, 2), (61, 34), (94, 48), (61, 62), (48, 94), (34, 62), (2, 48), (34, 34)], fill="#c4f6ff"
    )
    asset = root / "mark.png"
    art.save(asset)
    config = dict(
        id="pressure",
        type="sonic-visualiser",
        mode="pressure-emblem",
        bounds=[6, 6, 234, 144],
        emblem=dict(
            asset=pin(asset),
            reactive=reactive,
            kick_lanes=["Kick"],
            scale=0.5,
            beat=dict(subdivision_beats=1, release=0.15),
        ),
        spectrum=dict(file=recording),
        peaks=[
            dict(name="Kick", axis="hit", file=recording),
            dict(name="Other", axis="second", file=recording),
        ],
    )
    data = dict(data, layers=[config], audio=dict(data["audio"], repeats=repeats))
    if cues:
        cue = root / "stage.lrc"
        cue.write_text("[00:00.505]Build\n[00:01.035]Drop\n[00:01.100]Unrelated\n", encoding="utf-8")
        data["cues"] = pin(cue)
        config["stage_track"] = dict(
            default=dict(field=0.2),
            cues=dict(
                Build=dict(transition_seconds=1, state=dict(field=1.2)),
                Drop=dict(transition_seconds=0.4, state=dict(field=1.8, spread=1.4)),
            ),
        )
    return Project(data, root)


def test_scene_clock_ignores_unmapped_cues_and_interrupts_smoothly(fixture):
    project = base(fixture)
    cfg = project.data["layers"][0]["stage_track"]
    from framerudiments.sonic_pressure import PARAMETERS

    stage = StageTrack(project, cfg, PARAMETERS)
    assert stage.at(0.504)["name"] == "Default"
    at = stage.at(0.505)
    assert at["name"] == "Build" and at["transition_fraction"] == 0
    left, right = stage.at(1.035 - 1e-7), stage.at(1.035)
    assert left["name"] == "Build" and right["name"] == "Drop"
    assert abs(left["state"]["field"] - right["state"]["field"]) < 1e-6
    assert stage.at(1.11)["name"] == "Drop"
    assert stage.at(1.5)["state"]["field"] == pytest.approx(1.8)


def test_native_a_b_isolates_audio_controls_preserves_mark_and_repeats(fixture):
    on_project = base(fixture, repeats=2)
    off_project = base(fixture, repeats=2, reactive=False)
    with (
        closing(Compositor(on_project, layer_cache=False)) as on,
        closing(Compositor(off_project, layer_cache=False)) as off,
    ):
        first = on.frame(15)[0]
        alternate = off.frame(15)[0]
        hit = on.frame_reports()["pressure"]["emblem"]
        disabled = off.frame_reports()["pressure"]["emblem"]
        assert hit["stage"] == disabled["stage"]
        assert hit["stage"]["name"] == "Default"
        assert hit["protected_bounds"] == disabled["protected_bounds"]
        assert hit["beat"] == 1.0 and hit["waves"][0][0] == pytest.approx(0)
        assert hit["low_mid_high"][0] > 0.5
        assert (
            disabled["waves"] == () and disabled["beat"] == 0 and disabled["low_mid_high"] == (0.0, 0.0, 0.0)
        )
        assert first.tobytes() != alternate.tobytes()
        # The central face of the emblem stays readable and fixed.
        assert first.getpixel((120, 75)) == alternate.getpixel((120, 75))
        assert on.frame(135)[0].tobytes() == first.tobytes()
        on.frame(16)
        assert on.frame_reports()["pressure"]["emblem"]["stage"]["name"] == "Build"


def test_invalid_lanes_and_stage_values_are_not_silently_ignored(fixture):
    p = base(fixture)
    cfg = p.data["layers"][0]
    cfg["emblem"]["kick_lanes"] = ["Not a lane"]
    with pytest.raises(ValueError, match="kick_lanes"):
        Compositor(p)
    cfg["emblem"]["kick_lanes"] = ["Kick"]
    cfg["stage_track"]["cues"]["Build"]["state"]["rim"] = 5
    with pytest.raises(ValueError, match="Scene rim"):
        Compositor(p)


def test_excerpt_inherits_matching_inflight_cue_even_after_unmapped_marker(fixture):
    p = base(fixture)
    root = fixture[3]
    cfg = p.data["layers"][0]["stage_track"]
    shortened = Project(dict(p.data, audio=dict(p.data["audio"], start_sample=9200)), root)
    from framerudiments.sonic_pressure import PARAMETERS

    stage = StageTrack(shortened, cfg, PARAMETERS).at(1.15)
    assert stage["name"] == "Drop"
    assert stage["transition_fraction"] == pytest.approx((1.15 - 1.035) / 0.4)
