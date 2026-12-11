"""Calibrated spectrum comparisons keep true cue boundaries and native power units."""

from contextlib import closing
from hashlib import sha256
import json
import math

from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording
import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_fingerprint import compare_profiles, section_db_profiles
import test_sonic_visualisers as shared

fixture = shared.fixture


def pin(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def test_power_averaging_and_silence_floor_never_fabricate_a_delta():
    rows = [(0.0, 0.5, (0.1, 0.0)), (0.5, 1.0, (0.2, 0.0))]
    (first,) = section_db_profiles(rows, [(0.0, "One")], 1.0)
    assert first["bands_dbfs"] == (pytest.approx(10 * math.log10(0.025)), None)
    assert first["bands_dbfs"][0] != pytest.approx((-20 + 20 * math.log10(0.2)) / 2)
    assert compare_profiles((-21, None, -55), (-25, -40, -90), -72) == (4, None, None)


def make(fixture, *, clipped=False, wrong_source=False, repeats=1, named=None):
    data, _, _, root = fixture
    path = root / "calibrated.json"
    axes = ("bass", "voice", "air")
    source = "a" * 64 if wrong_source else data["audio"]["source"]["sha256"]
    rows = [
        dict(
            name=name,
            mode="fourier",
            output_scale="bipolar",
            clipped_windows=int(clipped),
            silent_axis=False,
            normalization_divisor=1.0,
            gain=1.0,
            frequency_low_hz=lo,
            frequency_high_hz=hi,
            source_sha256=source,
            source_sample_rate=8000,
            fourier=dict(fft_size=256),
        )
        for name, (lo, hi) in zip(axes, [(20, 150), (150, 900), (900, 3000)])
    ]
    values = tuple((-0.8 if i < 128 else -0.6, -0.7, -1.0) for i in range(520))
    write_recording(
        path,
        Recording(
            "fingerprint_demo",
            axes,
            values,
            RecordingClock(120, "fixture", "confirmed", 0, "supplied", 0),
            json.dumps(dict(producer="StemLab", axes=rows)),
        ),
    )
    cue = root / "fingerprint.lrc"
    cue.write_text("[00:00.000]Verse\n[00:01.035]Chorus\n", encoding="utf-8")
    cfg = dict(file=pin(path), axes=list(axes), sample_seconds=0.01)
    if named is not None:
        cfg["reference_section"] = named
    layer = dict(
        id="fp",
        type="sonic-visualiser",
        mode="spectral-fingerprint",
        bounds=[10, 10, 230, 140],
        fingerprint=cfg,
    )
    return Project(
        dict(data, cues=pin(cue), layers=[layer], audio=dict(data["audio"], repeats=repeats)), root
    )


def test_native_integration_preserves_exact_cues_and_repeats(fixture):
    project = make(fixture, repeats=2)
    with closing(Compositor(project, layer_cache=False)) as c:
        before = c.frame(31)[0].tobytes()
        a = c.frame_reports()["fp"]["fingerprint"]
        assert a["section"]["name"] == "Verse" and a["reference"] is None
        after = c.frame(32)[0].tobytes()
        b = c.frame_reports()["fp"]["fingerprint"]
        assert b["section"]["name"] == "Chorus" and b["section"]["start_seconds"] == 1.035
        assert b["reference"]["name"] == "Verse"
        assert b["differences_db"][0] == pytest.approx(6.02, abs=0.6)
        assert b["differences_db"][1] == pytest.approx(0, abs=1e-8) and b["differences_db"][2] is None
        assert before != after and after == c.frame(152)[0].tobytes() == c.frame(32)[0].tobytes()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (dict(clipped=True), "Clipped Fourier"),
        (dict(wrong_source=True), "pinned master"),
        (dict(named="Missing"), "unique source cue label"),
    ],
)
def test_reject_unrecoverable_calibration_and_missing_reference(fixture, options, message):
    with pytest.raises(ValueError, match=message):
        Compositor(make(fixture, **options))


def test_named_reference_can_be_later_section_and_reports_negative_delta(fixture):
    with closing(Compositor(make(fixture, named="Chorus"), layer_cache=False)) as c:
        c.frame(0)
        report = c.frame_reports()["fp"]["fingerprint"]
        assert report["section"]["name"] == "Verse" and report["reference"]["name"] == "Chorus"
        assert report["differences_db"][0] < -5
