import numpy as np
import pytest

from framerudiments.sonic_pack_optics import OPTICS_MODES, render_optics


PALETTE = ((65, 240, 254), (252, 65, 204), (253, 209, 115))
CONTROLS = {"amount": 0.65, "speed": 0.46, "density": 0.55}


def frame(mode, *, size=(128, 80), time=2.375, beat=4.875, bands=(0.38, 0.42, 0.6), hits=(), **opts):
    return render_optics(mode, size, time, beat, bands, hits, PALETTE,
                         opts.get("seed", 419), opts.get("controls", CONTROLS))


@pytest.mark.parametrize("size", [(128, 80), (80, 128), (1, 1)])
def test_optical_plate_sizes_and_alpha(size):
    for mode in OPTICS_MODES:
        image = frame(mode, size=size)
        assert image.mode == "RGBA"
        assert image.size == size
        assert image.getchannel("A").getextrema() == (255, 255)


@pytest.mark.parametrize("mode", OPTICS_MODES)
def test_optical_signals_and_out_of_order_seek_are_deterministic(mode):
    first = frame(mode).tobytes()
    assert first != frame(mode, time=3.8).tobytes()
    assert first == frame(mode).tobytes()
    assert first != frame(mode, bands=(0.90, 0.42, 0.6)).tobytes()
    assert first != frame(mode, bands=(0.38, 0.42, 0.05)).tobytes()
    assert first != frame(mode, hits=((0.05, 0.93),)).tobytes()
    assert first == frame(mode, hits=((1.0, 1.0),)).tobytes()
    for field in ("amount", "density", "speed"):
        assert first != frame(mode, controls=CONTROLS | {field: 0.0}).tobytes()


def test_optical_modes_are_structurally_distinct():
    plates = [np.asarray(frame(mode), dtype=np.float32)[..., :3] for mode in OPTICS_MODES]
    for index, left in enumerate(plates):
        assert left.std() > 17
        for right in plates[index + 1:]:
            assert np.abs(left - right).mean() > 13
