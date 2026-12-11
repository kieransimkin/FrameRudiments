"""Direction, same-input A/B, bounded field admission, and deterministic seeks."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_club_footage import write_footage_manifest
from framerudiments.sonic_motion_flow import estimate
from framerudiments.sonic_motion_paint import CONVENTION, FLOW_SCHEMA, advect
import test_sonic_visualisers as shared

fixture = shared.fixture


def test_backward_sign_fractional_interpolation_and_outside():
    a = np.zeros((24, 30), dtype=np.float32)
    a[12, 8] = 1
    y, x = np.indices(a.shape, dtype=np.float32)
    velocity = np.zeros((*a.shape, 2), dtype=np.float16)
    velocity[:, :, 0] = -3.5
    moved = advect(a, x, y, velocity, 1)
    assert moved[12, 11:13].tolist() == [0.5, 0.5]
    assert moved.sum() == 1
    assert np.array_equal(advect(a, x, y, velocity, 0), a)
    velocity[:, :, 0] = 10
    assert not np.any(advect(a, x, y, velocity, 1))


def pin(root, f):
    return dict(path=f.relative_to(root).as_posix(), sha256=sha256(f.read_bytes()).hexdigest())


def project(fixture, *, layout="both", edit=None, binary_edit=None):
    payload, _, _, root = fixture
    plate = root / "plate"
    plate.mkdir()
    count, size = 12, (40, 28)
    field = np.zeros((count, size[1], size[0], 2), dtype="<f2")
    for i in range(count):
        img = Image.new("RGB", size)
        if i == 0:
            ImageDraw.Draw(img).rectangle((7, 6, 12, 12), fill="white")
        img.save(plate / f"{i:08d}.png")
    field[1:, :, :, 0] = -2
    already = Path(write_footage_manifest(plate, 12)["path"])
    vectors = root / "vectors.f16"
    if binary_edit:
        binary_edit(field)
    vectors.write_bytes(field.tobytes())
    data = dict(
        schema=FLOW_SCHEMA,
        footage_sha256=pin(root, already)["sha256"],
        width=size[0],
        height=size[1],
        frames=count,
        vectors=pin(root, vectors),
        producer="exact synthetic translation",
        convention=CONVENTION,
    )
    if edit:
        edit(data)
    receipt = root / "flow.json"
    receipt.write_text(json.dumps(data), encoding="utf-8")
    layer = dict(
        type="sonic-visualiser",
        mode="motion-paint",
        bounds=[12, 8, 92, 64],
        motion_paint=dict(
            footage=pin(root, already),
            flow=pin(root, receipt),
            show_footage=False,
            motion_floor=0,
            deposit=1,
            half_life=1,
            peak_gain=0,
        ),
    )
    layers = [dict(layer, id="moved")]
    if layout == "both":
        layers.append(
            dict(
                layer,
                id="static",
                bounds=[95, 8, 175, 64],
                motion_paint=dict(layer["motion_paint"], transport=0),
            )
        )
    return Project(
        dict(payload, audio=dict(payload["audio"], repeats=2, end_sample=8000), layers=layers), root
    )


def test_native_motion_advects_previous_paint_and_resets_each_repeat(fixture):
    p = project(fixture)
    with closing(Compositor(p)) as comp:
        assert comp.layers[0].paint.flow is comp.layers[1].paint.flow
        first = comp.frame(0)[0].tobytes()
        initial = [layer.paint.current[1] for layer in comp.layers]
        np.testing.assert_array_equal(*initial)
        changed = comp.frame(15)[0].tobytes()
        a, b = [layer.paint.current[1] for layer in comp.layers]
        assert a[8, 21] > 0.6 and b[8, 21] == 0
        assert b[8, 8] > 0.6 and a[8, 8] == 0
        assert comp.frame_reports()["moved"]["motion_paint"]["footage_frame"] == 6
        assert comp.frame(45)[0].tobytes() == changed
        assert comp.frame(30)[0].tobytes() == first
    with closing(Compositor(p, layer_cache=False)) as fresh:
        assert fresh.frame(15)[0].tobytes() == changed


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("footage_sha256", "wrong"),
        ("convention", "previous-to-current"),
        ("width", 39),
        ("frames", 11),
    ],
)
def test_reject_wrong_vector_identity(fixture, key, value):
    with pytest.raises(ValueError, match="identity"):
        Compositor(project(fixture, layout="one", edit=lambda field: field.update({key: value})))


@pytest.mark.parametrize(
    ("i", "value", "match"), [(0, 1, "first-frame"), (2, 99, "64 pixels"), (2, np.nan, "finite")]
)
def test_reject_bad_vector_data(fixture, i, value, match):
    def edit(array):
        array[i, 0, 0, 0] = value

    with pytest.raises(ValueError, match=match):
        Compositor(project(fixture, layout="one", binary_edit=edit))


def test_offline_estimator_translates_prepared_pixels_backwards():
    cv2 = pytest.importorskip("cv2")
    rng = np.random.default_rng(574)
    ref = np.zeros((100, 100), dtype=np.uint8)
    ref[20:70, 20:70] = rng.integers(65, 245, size=(50, 50), dtype=np.uint8)
    next_frame = np.zeros_like(ref)
    next_frame[22:72, 24:74] = ref[20:70, 20:70]
    flow = estimate(cv2, ref, next_frame)
    assert flow.dtype == np.dtype("<f2")
    np.testing.assert_allclose(np.median(flow[32:62, 34:64], axis=(0, 1)), [-4, -2], atol=0.25)
