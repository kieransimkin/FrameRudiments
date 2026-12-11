"""Calibrated photographs stay aligned with exact MIDI events and crops."""

from contextlib import closing
from hashlib import sha256

from PIL import Image
import pytest

from framerudiments import Compositor
from framerudiments.note_photo_fretboard import FretCalibration, Perspective, scale_distance
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named

LANDMARKS = [
    {"fret": 0, "first": [0.13, 0.29], "last": [0.15, 0.63]},
    {"fret": 5, "first": [0.78, 0.35], "last": [0.80, 0.75]},
]


def photo(named, path):
    Image.new("RGB", (480, 240), "#60463e").save(path)
    return {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}


def test_perspective_maps_every_corner_and_diagonal_intersection():
    points = ((0.0, 0.0), (2.0, 0.0), (3.0, 2.0), (0.0, 2.0))
    p = Perspective.create(points)
    for i, point in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        assert p(*point) == pytest.approx(points[i])
    # Diagonal intersection differs from bilinear midpoint under perspective.
    assert p(0.5, 0.5) == pytest.approx((1.2, 0.8))


def test_calibration_checks_string_order_and_places_with_nonuniform_fret_spacing():
    c = FretCalibration(LANDMARKS, 12, 4, 0, [0, 0.29, 0.65, 1])
    plane, u, v, _ = c.locate(2, 3)
    assert u == pytest.approx(
        (0.74 * scale_distance(2, 0) + 0.26 * scale_distance(1, 0)) / scale_distance(5, 0)
    )
    assert v == 0.65
    assert plane(0, 0) == pytest.approx((0.13, 0.29))
    assert c.locate(6, 1) is None
    with pytest.raises(ValueError, match="string order"):
        FretCalibration([LANDMARKS[0], dict(fret=5, first=[0.8, 0.75], last=[0.78, 0.35])], 12, 4, 0)


def test_photo_sound_and_off_camera_reports_and_seek(named):
    pin = write_notes(
        named,
        [interval(key=43, start=0.25, end=0.85, release_seconds=0.45), interval(key=55, start=0.5, end=0.85)],
    )
    settings = dict(
        photo=photo(named, named.base / "neck.png"),
        landmarks=LANDMARKS,
        fingering=dict(
            tuning=[43, 38, 33, 28],
            fret_count=15,
            notes_sha256=pin["sha256"],
            positions=[dict(note_index=0, string=1, fret=0), dict(note_index=1, string=1, fret=12)],
        ),
    )
    with closing(
        Compositor(project_with(named, pin, "photo-fretboard", photo_fretboard=settings), layer_cache=False)
    ) as c:
        baseline = c.frame(10)[0].tobytes()
        active = c.frame(30)[0].tobytes()
        assert active != baseline
        r = c.frame_reports()["notes"]
        assert r["off_camera_positions"] == [
            dict(note_index=1, key=55, string=1, fret=12, reason="outside_calibration")
        ]
        assert not r["fingering_inferred"]
        assert r["photo_positions"][0]["string"] == 1
        assert r["photo_positions"][0]["x"] == pytest.approx(0.13)
        # Image aspect 2:1 in a 16:9 viewport: centered vertical letterbox.
        assert r["photo_positions"][0]["y"] == pytest.approx((10 + 0.29 * 160) / 180, abs=0.001)
        c.frame(59)
        assert c.frame(30)[0].tobytes() == active


def test_photo_crop_and_source_hash(named):
    path = named.base / "bass.png"
    ref = photo(named, path)
    pin = write_notes(named, [interval(key=43)])
    settings = dict(
        photo=ref,
        landmarks=LANDMARKS,
        crop=[0.3, 0.1, 0.9, 0.9],
        fit="cover",
        fingering={"tuning": [43, 38, 33, 28]},
    )
    project = project_with(named, pin, "photo-fretboard", photo_fretboard=settings)
    with closing(Compositor(project, layer_cache=False)) as c:
        c.frame(20)
        r = c.frame_reports()["notes"]
        assert r["fingering_inferred"] and r["off_camera_positions"][0]["reason"] == "outside_viewport"
    Image.new("RGB", (480, 240), "red").save(path)
    with pytest.raises(ValueError, match="hash mismatch"):
        Compositor(project)
