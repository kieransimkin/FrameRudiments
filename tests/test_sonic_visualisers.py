"""Source timing, six compositor render paths, and bounded sampled peak indexing."""

from contextlib import closing
from hashlib import sha256
import json

from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording
import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_visualisers import SPECTRAL_MODES, TRANSIENT_MODES, peak_samples
import test_sprite_groups as shared

fixture = shared.fixture
CLASSIC_MODES = SPECTRAL_MODES + TRANSIENT_MODES


def pin_record(root, source):
    path = root / "sonic-bands.json"
    if path.exists():
        return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
    names = ("low", "mid", "high", "hit", "second")
    rows = tuple(
        (
            -0.6 if i < 64 else 0.6,
            0.2 if i < 96 else -0.7,
            -0.5 if i < 90 else 0.8,
            0.9 if i in {64, 65, 70} else -1.0,
            0.7 if i == 68 else -1.0,
        )
        for i in range(520)
    )
    meta = [
        dict(
            name=name,
            mode="fourier",
            frequency_low_hz=lo,
            frequency_high_hz=hi,
            output_scale="bipolar",
            source_sha256=source,
        )
        for name, (lo, hi) in zip(names, [(35, 180), (180, 1500), (1500, 9000)])
    ]
    meta.extend(
        dict(name=name, mode="peak", output_scale="bipolar", source_sha256=source) for name in names[3:]
    )
    write_recording(
        path,
        Recording(
            "sonic_test",
            names,
            rows,
            RecordingClock(120, "synthetic", "confirmed", 0, "supplied", 0),
            json.dumps(dict(producer="StemLab", axes=meta)),
        ),
    )
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def build(fixture, mode, *, changes=None, repeats=1):
    payload, _, _, root = fixture
    pin = pin_record(root, payload["audio"]["source"]["sha256"])
    cfg = dict(
        id="sonic",
        type="sonic-visualiser",
        mode=mode,
        bounds=[12, 8, 228, 142],
        spectrum=dict(file=pin),
        lifetime_seconds=0.55,
        peaks=[
            dict(name="Kick", file=pin, axis="hit", minimum_gap_seconds=0.025),
            dict(name="Snare", file=pin, axis="second"),
        ],
    )
    if changes:
        changes(cfg)
    return Project(dict(payload, layers=[cfg], audio=dict(payload["audio"], repeats=repeats)), root)


def test_plateaus_flams_boundaries_and_refractory_policy():
    samples = [0, 0.8, 0.8, 0, 0.9, 0, 0.4, 0, 0.7]
    assert list(peak_samples(samples, 0.5, 2)) == [(1, 0.8), (4, 0.9)]
    assert list(peak_samples(samples, 0.5, 4)) == [(1, 0.8)]
    assert list(peak_samples([0.9, 0, 0.1, 0.2, 0.9], 0.5, 0)) == []


@pytest.mark.parametrize("mode", CLASSIC_MODES)
def test_native_pixels_follow_saved_inputs_and_replay_at_same_source_time(fixture, mode):
    project = build(fixture, mode, repeats=2)
    with closing(Compositor(project, layer_cache=False)) as c:
        previous = c.frame(14)[0]
        assert c.frame_reports()["sonic"]["active_peaks"] == []
        start = c.frame(15)[0]
        row = c.frame_reports()["sonic"]
        assert row["source_seconds"] == 0.5 and row["bands"][0] == pytest.approx(0.8)
        assert row["active_peaks"] == [
            dict(name="Kick", source_seconds=0.5, strength=pytest.approx(0.95), age_seconds=0.0)
        ]
        mixed = c.frame(21)[0]
        assert c.frame_reports()["sonic"]["active_peaks"][1]["source_seconds"] == 0.53125
        assert c.frame_reports()["sonic"]["active_peaks"][2]["source_seconds"] == 0.546875
        assert previous.tobytes() != mixed.tobytes()
        assert start.tobytes() == c.frame(135)[0].tobytes()
        assert c.frame_reports()["sonic"]["active_peaks"] == row["active_peaks"]
        assert mixed.tobytes() == c.frame(21)[0].tobytes()
        assert c.evidence()["sonic_visualisers"]["sonic"]["peaks"][0]["peak_count"] == 2
        assert len(project.inputs) == 2
        assert mixed.getpixel((0, 0)) == (0, 0, 0)


def test_source_mismatch_and_bad_band_order_fail_admission(fixture):
    def mismatch(cfg):
        cfg["peaks"][0]["source_sha256"] = "a" * 64

    with pytest.raises(ValueError, match="explicit stem SHA"):
        Compositor(build(fixture, "stem-relay", changes=mismatch))

    def overlap(cfg):
        cfg["spectrum"]["bands"] = [[35, 180], [135, 1500], [1500, 9000]]

    with pytest.raises(ValueError, match="non-overlapping"):
        Compositor(build(fixture, "band-braid", changes=overlap))


def test_relay_peak_duration_must_fit_travel(fixture):
    def invalid(cfg):
        cfg["lifetime_seconds"] = 0.12
        cfg["travel_seconds"] = 0.2

    with pytest.raises(ValueError, match="shorter"):
        Compositor(build(fixture, "stem-relay", changes=invalid))


def test_all_six_scenes_are_visually_distinct(fixture):
    pixels = set()
    for mode in CLASSIC_MODES:
        with closing(Compositor(build(fixture, mode), layer_cache=False)) as c:
            pixels.add(c.frame(22)[0].tobytes())
    assert len(pixels) == len(CLASSIC_MODES)


@pytest.mark.parametrize("mode", CLASSIC_MODES)
def test_changing_signal_at_same_timestamp_changes_pixels(fixture, mode):
    def vary(cfg):
        if mode in ("spectral-caustics", "frequency-weather", "band-braid"):
            cfg["spectrum"]["gain"] = 0.1
        else:
            for peak in cfg["peaks"]:
                peak["threshold"] = 1

    a = build(fixture, mode)
    b = build(fixture, mode, changes=vary)
    with (
        closing(Compositor(a, layer_cache=False)) as original,
        closing(Compositor(b, layer_cache=False)) as changed,
    ):
        assert original.frame(22)[0].tobytes() != changed.frame(22)[0].tobytes()


def test_null_spectral_input_cannot_drive_silent_bands(fixture):
    def silence(cfg):
        source = fixture[0]["audio"]["source"]["sha256"]
        root = fixture[3]
        from dancerudiments_authoring.recording import load_recording

        path = root / cfg["spectrum"]["file"]["path"]
        rec = load_recording(path)
        meta = rec.provenance
        for axis in meta["axes"][:3]:
            assert axis["source_sha256"] == source
            axis["silent_axis"] = True
        quiet = root / "quiet.json"
        write_recording(quiet, Recording(rec.name, rec.dimensions, rec.samples, rec.clock, json.dumps(meta)))
        cfg["spectrum"]["file"] = dict(path=quiet.name, sha256=sha256(quiet.read_bytes()).hexdigest())

    with closing(Compositor(build(fixture, "band-braid", changes=silence), layer_cache=False)) as c:
        c.frame(21)
        assert c.frame_reports()["sonic"]["bands"] == (0.0, 0.0, 0.0)


def test_relay_only_combines_independent_arrivals_within_window(fixture):
    def tighter(cfg):
        cfg["rendezvous_seconds"] = 0.005

    def wider(cfg):
        cfg["rendezvous_seconds"] = 0.045

    a = build(fixture, "stem-relay", changes=tighter)
    b = build(fixture, "stem-relay", changes=wider)
    with (
        closing(Compositor(a, layer_cache=False)) as narrow,
        closing(Compositor(b, layer_cache=False)) as wide,
    ):
        delayed = narrow.frame(22)[0].getpixel((120, 75))
        together = wide.frame(22)[0].getpixel((120, 75))
        assert all(bright > quiet for bright, quiet in zip(together, delayed))
