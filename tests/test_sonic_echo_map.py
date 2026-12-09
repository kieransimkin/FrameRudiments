"""Separate similarity matching, source-clock admission, seek and repeat."""

from contextlib import closing
import json

import numpy as np
import pytest

from framerudiments import Compositor, Project
from framerudiments.io import sha256
from framerudiments.sonic_echo_analysis import boundaries, compile_echo, links
from framerudiments.sonic_echo_map import SCHEMA
import test_sonic_visualisers as shared

fixture = shared.fixture


def test_separates_reused_groove_from_reused_harmony():
    harmony = np.eye(2, dtype=np.float32)[[0, 0, 1, 1, 0, 0, 1, 1]]
    rhythm = np.eye(2, dtype=np.float32)[[0, 1, 0, 1, 0, 1, 0, 1]]
    valid = [True] * 7 + [False]
    a, b = ({(r["a"], r["b"]) for r in links(data, valid, 2, 0.9)} for data in (harmony, rhythm))
    assert (0, 2) in b - a and (0, 5) in a - b and (0, 4) in a & b
    assert all(x != 7 and y != 7 and y - x >= 2 for x, y in a | b)
    assert not links(np.zeros_like(harmony), valid, 2, 0.2)


def test_degree_limit_tie_order_and_sample_boundaries():
    result = links(np.ones((12, 3), dtype=np.float32), [True] * 12, 2, 0.8, degree=1)
    assert result[0]["a"] == 0 and result[0]["b"] == 2
    endpoints = [n for pair in result for n in (pair["a"], pair["b"])]
    assert len(endpoints) == len(set(endpoints))
    assert boundaries(510, 100, 2.0, 0.4) == [0, 40, 240, 440, 510]
    with pytest.raises(ValueError, match="640"):
        boundaries(100000, 100, 1.0, 0)


def project(fixture, mutate=None, echo_config=None):
    payload, _, _, root = fixture
    path = root / "song-echo.json"
    body = dict(
        schema=SCHEMA,
        source_sha256=payload["audio"]["source"]["sha256"],
        sample_rate=8000,
        bounds_samples=[0, 8000, 16000, 24000, 32000],
        lanes=dict(harmony=[dict(a=0, b=2, score=0.94)], rhythm=[dict(a=0, b=3, score=0.89)]),
        method=dict(
            producer="Synthetic",
            window_policy="one second bins",
            harmony="known chroma",
            rhythm="known hits",
            minimum_gap_windows=2,
        ),
    )
    if mutate:
        mutate(body)
    path.write_text(json.dumps(body), encoding="utf-8")
    layer = dict(
        type="sonic-visualiser",
        id="echo",
        mode="song-echo-map",
        bounds=[10, 10, 230, 140],
        echo_map=dict(file=dict(path=path.name, sha256=sha256(path)), **(echo_config or {})),
    )
    return Project(dict(payload, layers=[layer], audio=dict(payload["audio"], repeats=2)), root)


def test_source_window_and_both_lanes_update_on_trim_repeat_and_cold_seek(fixture):
    p = project(fixture)
    with closing(Compositor(p, layer_cache=False)) as c:
        core = c.frame(12)[0].tobytes()
        row = c.frame_reports()["echo"]["echo_map"]
        assert row["source_sample"] == 3200
        assert row["window"] == 0
        assert row["active_links"]["harmony"][0]["source_seconds"] == 2
        assert row["active_links"]["rhythm"][0]["source_seconds"] == 3
        assert c.frame(32)[0].tobytes() != core
        assert not any(c.frame_reports()["echo"]["echo_map"]["active_links"].values())
        assert c.frame(132)[0].tobytes() == core
        c.frame(60)
        assert c.frame_reports()["echo"]["echo_map"]["window"] == 2
    with closing(Compositor(p, layer_cache=False)) as fresh:
        assert fresh.frame(12)[0].tobytes() == core


@pytest.mark.parametrize(
    ("mutation", "match"),
    [
        (lambda d: d.update(source_sha256="bad"), "master identity"),
        (lambda d: d.update(sample_rate=16000), "sample rate"),
        (lambda d: d.update(bounds_samples=[0, 8, 16, 24000, 26000]), "cover"),
        (lambda d: d.update(bounds_samples=[0, 8, 8, 24000, 32000]), "increase"),
        (lambda d: d["lanes"]["harmony"].append(dict(a=0, b=1, score=0.9)), "local window gap"),
        (lambda d: d["lanes"]["harmony"].append(d["lanes"]["harmony"][0]), "unique"),
    ],
)
def test_inadmissible_sources_and_matches(fixture, mutation, match):
    with pytest.raises(ValueError, match=match):
        Compositor(project(fixture, mutation))


def test_lane_and_threshold_filter(fixture):
    p = project(fixture, echo_config={"lanes": ["rhythm"], "minimum_score": {"rhythm": 0.95}})
    with closing(Compositor(p)) as c:
        c.frame(10)
        assert c.frame_reports()["echo"]["echo_map"]["active_links"] == {"rhythm": []}


def test_offline_features_known_chords_and_grooves(tmp_path):
    pytest.importorskip("librosa")
    sf = pytest.importorskip("soundfile")
    rate = 16000
    time = np.arange(rate) / rate
    tones = [[261.63, 329.63, 392.0], [369.99, 466.16, 554.37]]
    harmonies = [sum(np.sin(2 * np.pi * hz * time) for hz in chord) * 0.10 for chord in tones]
    patterns = []
    for positions in ((0.22, 0.43, 0.80), (0.11, 0.63, 0.88)):
        noise = np.random.default_rng(177).uniform(-1, 1, size=rate // 30)
        click = noise * np.exp(-np.arange(noise.size) / 100) * 0.7
        signal = np.zeros(rate)
        for at in positions:
            i = round(at * rate)
            signal[i : i + len(click)] += click
        patterns.append(signal)
    order = [(0, 0), (1, 1), (0, 1), (1, 0), (0, 0), (1, 1), (0, 1), (1, 0)]
    audio = tmp_path / "fixture.wav"
    sf.write(audio, np.concatenate([harmonies[a] + patterns[b] for a, b in order]), rate)
    record = compile_echo(audio, tmp_path / "echo.json", window_seconds=1, harmony_min=0.75, rhythm_min=0.62)
    body = json.loads(record.read_text(encoding="utf-8"))
    a, b = ({(r["a"], r["b"]) for r in body["lanes"][lane]} for lane in ("harmony", "rhythm"))
    assert (0, 2) in a - b
    assert (0, 3) in b - a
    assert body["bounds_samples"] == list(range(0, rate * 9, rate))
