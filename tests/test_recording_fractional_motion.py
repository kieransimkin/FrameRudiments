"""Continuous recording controls interpolate adjacent native samples on their own clock."""
from pathlib import Path

from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording
import pytest

from framerudiments.motion import Motion
from framerudiments.timeline import BeatClock
from framerudiments.io import sha256


def test_fractional_recording_sampling_preserves_clock_edges_and_all_dimensions(tmp_path):
    path = Path(tmp_path)/'control.json'
    clock = RecordingClock(60, 'synthetic control', 'confirmed', 0, 'supplied', 0)
    write_recording(path, Recording('control', ('x', 'y', 'other'),
                    ((0, -.2, .2), (.4, .2, .6), (.8, .6, 1.)), clock))
    config = dict(kind='recording', file=dict(path=str(path), sha256=sha256(path)), interpolate=True)
    native = Motion(config, tmp_path, BeatClock(bpm=120))
    assert native.values(.5/64) == pytest.approx((.2, 0, .4))
    assert native.sample(1/64) == pytest.approx((.4, .2, .6))
    assert native.values(2.75/64) == pytest.approx((.8, .6, 1.))
    native.values(2/64)
    assert native.values(.5/64) == pytest.approx((.2, 0, .4))
    held = Motion(dict(config, interpolate=False), tmp_path, BeatClock(bpm=120))
    assert held.values(.5/64) == pytest.approx((0, -.2, .2))
    with pytest.raises(ValueError, match='outside'):
        native.values(3/64)
