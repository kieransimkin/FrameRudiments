"""Source provenance and same-clock signal changes across the four mix views."""

from contextlib import closing
from hashlib import sha256
import json

import pytest

from framerudiments import Compositor, Project
from framerudiments.note_timeline import NoteTimeline
from framerudiments.sonic_mix_inputs import STEREO_SCHEMA, stereo_metrics, tide_state
import test_sonic_visualisers as shared

fixture = shared.fixture


def pin(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def layer_project(fixture, mode, **kwargs):
    data, _, _, root = fixture
    layer = dict(id="mix", type="sonic-visualiser", mode=mode, bounds=[6, 7, 232, 139], **kwargs)
    return Project(dict(data, layers=[layer]), root)


def test_stereo_metrics_distinguish_mono_pan_antiphase_and_silence():
    assert stereo_metrics([[0.5, 0.5], [-0.5, -0.5]]) == pytest.approx((0.5, 0.5, 0, 1))
    assert stereo_metrics([[0, 0.5], [0, -0.5]]) == pytest.approx((0, 0.5, 0.5, 0))
    assert stereo_metrics([[0.5, -0.5], [-0.5, 0.5]]) == pytest.approx((0.5, 0.5, 1, -1))
    assert stereo_metrics([[0, 0], [0, 0]]) == (0, 0, 0, 0)


def test_stereo_silk_rejects_mismatched_source_and_reacts_to_panning(fixture):
    data, _, _, root = fixture
    audio = data["audio"]["source"]["sha256"]
    take = root / "stereo.json"
    doc = dict(
        schema=STEREO_SCHEMA,
        source_sha256=audio,
        sample_rate=8000,
        channels=2,
        samples=[[0, 0.4, 0.4, 0.05, 1], [1, 0.08, 0.5, 0.6, 0.1], [4, 0.1, 0.1, 0.7, -0.3]],
    )
    take.write_text(json.dumps(doc))
    p = layer_project(fixture, "stereo-silk", stereo=dict(file=pin(take), gain=1))
    with closing(Compositor(p, layer_cache=False)) as c:
        beginning = c.frame(0)[0].tobytes()
        assert c.frame_reports()["mix"]["mix"]["balance"] == 0
        wide = c.frame(30)[0].tobytes()
        report = c.frame_reports()["mix"]["mix"]
        assert report["width"] == pytest.approx(0.6)
        assert report["balance"] == pytest.approx(0.42 / 0.58)
        assert beginning != wide and c.frame(0)[0].tobytes() == beginning
    doc["source_sha256"] = "4" * 64
    take.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="pinned master"):
        Compositor(layer_project(fixture, "stereo-silk", stereo=dict(file=pin(take))))


def test_sand_combines_sounding_midi_and_pedal_without_reattacking(fixture):
    data, _, _, root = fixture
    notes = root / "sand-midi.json"
    NoteTimeline.from_notes(
        Project(data, root),
        [
            dict(key=69, start_seconds=0.5, release_seconds=0.8, end_seconds=1.5),
            dict(key=57, start_seconds=1.0, end_seconds=2.0),
            dict(key=76, start_seconds=1.0, end_seconds=2.0, track=2),
        ],
        provenance={"kind": "fixture"},
    ).write(notes)
    p = layer_project(fixture, "standing-wave-sand", pitch_midi=dict(file=pin(notes), tracks=[0]))
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(0)
        assert c.frame_reports()["mix"]["mix"]["pitches"] == ()
        single = c.frame(20)[0].tobytes()
        assert [freq for freq, _ in c.frame_reports()["mix"]["mix"]["pitches"]] == [440]
        combined = c.frame(30)[0].tobytes()
        assert [freq for freq, _ in c.frame_reports()["mix"]["mix"]["pitches"]] == [220, 440]
        c.frame(45)
        assert [freq for freq, _ in c.frame_reports()["mix"]["mix"]["pitches"]] == [220]
        assert single != combined and c.frame(30)[0].tobytes() == combined


def test_backwash_is_causal_and_survives_the_gap_not_the_excerpt_boundary():
    def swell(at):
        return (1.0, 0.2, 0.3) if 0.25 <= at < 0.6 else (0.0, 0.0, 0.0)

    opening = tide_state(swell, 0.25, 0.25, (), 1.2)
    assert opening["swell"] == 1 and opening["backwash"] == 0
    after = tide_state(swell, 0.7, 0.25, ((0, 0.03, 0.8),), 1.2)
    assert after["swell"] == 0 and after["backwash"] > 0.7 and after["foam"] > 0.3
    assert tide_state(swell, 2.1, 0.25, (), 1.2)["backwash"] == 0


def test_native_tides_follow_pinned_spectrum_and_display_correct_bands(fixture):
    data, _, _, root = fixture
    recording = shared.pin_record(root, data["audio"]["source"]["sha256"])
    p = layer_project(fixture, "spectral-tides", spectrum={"file": recording})
    with closing(Compositor(p, layer_cache=False)) as c:
        initial = c.frame(0)[0].tobytes()
        water = c.frame(16)[0].tobytes()
        assert c.frame_reports()["mix"]["mix"]["swell"] == pytest.approx(0.8)
        assert initial != water and c.frame(16)[0].tobytes() == water


def test_weather_keeps_separate_trails_and_maps_hit_by_track_name(fixture):
    data, _, _, root = fixture
    recording = shared.pin_record(root, data["audio"]["source"]["sha256"])
    p = layer_project(
        fixture,
        "stem-weather-map",
        weather_tracks=[
            dict(name="Chords", role="other", axis="mid", file=recording),
            dict(name="Snare", role="drums", axis="second", file=recording),
        ],
        peaks=[dict(name="Snare", axis="second", file=recording)],
        weather_history_seconds=0.5,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(2)
        a, b = c.frame_reports()["mix"]["mix"]["tracks"]
        assert a[0] == "other" and b[0] == "drums"
        assert a[1][0] == b[1][0] == 0 < a[1][-1]
        c.frame(17)
        (snare,) = c.frame_reports()["mix"]["mix"]["hits"]
        assert snare[0] == 1 and snare[1] >= 0
    p.data["layers"][0]["peaks"][0]["name"] = "Unknown"
    with pytest.raises(ValueError, match="peak names"):
        Compositor(p)
