"""Real compositor AOV relighting, stage controls and exact replay."""

from contextlib import closing
import hashlib
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.colour_aov import AOVFrame, write_exr
from framerudiments.sonic_relight import RelightSet
from test_sonic_visualisers import build
from test_sonic_visualisers import fixture as fixture


def _relight(fixture, **overrides):
    project, _, _, root = fixture
    cue_path = root / "relight.cue"
    cue_path.write_text('TITLE "Drop"\nINDEX 01 00:00:40\n', encoding="utf-8")
    cfg = {
        "native": {},
        "protected": [[0.39, 0.38, 0.61, 0.62]],
        "lights": {
            "near": {"band": None, "peak_lane": "Kick"},
            "far": {"band": "low", "base": 0},
            "rim": {"band": None, "peak_lane": "Snare", "base": 0},
        },
    }
    cfg.update(overrides)

    def changed(layer):
        layer["relight"] = cfg
        layer["stage_track"] = {"cues": {"Drop": {"state": {"sweep": 30}}}}

    pin = {"path": cue_path.name, "sha256": hashlib.sha256(cue_path.read_bytes()).hexdigest()}
    source = Project(dict(project, cues=pin), root)
    changed_project = dict(source.data)
    return build((changed_project, None, None, root), "relight-the-set", changes=changed, repeats=2)


def test_real_native_aov_reports_stems_cues_and_repeat(fixture):
    with closing(Compositor(_relight(fixture), layer_cache=False)) as comp:
        shot = comp.frame(15)[0]
        report = comp.frame_reports()["sonic"]["relight"]
        assert report["visible_pixels"] > 500
        assert report["scene"]["name"] == "Default"
        assert report["lights"]["near"]["peak"] == pytest.approx(0.95)
        assert report["lights"]["far"]["band"] == pytest.approx(0.8)
        late = comp.frame(17)[0]
        after = comp.frame_reports()["sonic"]["relight"]
        assert after["scene"]["name"] == "Drop"
        assert after["scene"]["state"]["sweep"] == 30
        assert after["lights"]["rim"]["peak"] > 0
        assert shot.tobytes() != late.tobytes()
        assert comp.frame(15)[0].tobytes() == shot.tobytes()
        assert comp.frame(135)[0].tobytes() == shot.tobytes()
        assert comp.evidence()["sonic_visualisers"]["sonic"]["relight"]["geometry"]["producer"] == (
            "native-depth-tested-solid"
        )


def test_native_geometry_not_screen_space_wash_and_matte_bit_exact(fixture):
    with (
        closing(Compositor(_relight(fixture), layer_cache=False)) as on,
        closing(Compositor(_relight(fixture, reactive=False), layer_cache=False)) as off,
    ):
        actual = np.asarray(on.frame(15, apply_quality=False)[0])
        baseline = np.asarray(off.frame(15, apply_quality=False)[0])
        changed = np.any(actual != baseline, axis=-1)
        relight = on.layers[0].relight
        aov = relight.still
        roi = changed[8:142, 12:228]
        assert np.count_nonzero(roi) > 500
        assert not np.any(roi[aov.depth == 0])
        assert not np.any(roi[relight.mask == 1])
        assert np.count_nonzero((relight.mask == 1) & (aov.depth > 0)) > 100
        assert np.unique((actual.astype(int) - baseline)[changed], axis=0).shape[0] > 10


def _pin_exr(root, arrays):
    pytest.importorskip("OpenEXR")
    path = root / "relight.exr"
    write_exr(path, AOVFrame(*arrays))
    return dict(path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def test_native_pipeline_exr_units_and_saved_mask(fixture):
    payload, _, _, root = fixture
    size = (32, 24)
    rgb = np.full((24, 32, 3), 0.12, dtype=np.float32)
    depth = np.full((24, 32), 3.5, dtype=np.float32)
    depth[:, 16:] = 4.7
    normals = np.tile(np.array((0, 0, 1), dtype=np.float32), (24, 32, 1))
    normals[:12, :, :] = (1, 0, 0)
    pin = _pin_exr(root, (rgb, "Linear-sRGB", None, depth, normals))
    mask = Image.new("L", size, 0)
    mask.paste(255, (0, 12, 2, 24))
    path = root / "relight.png"
    mask.save(path)
    protection = dict(path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    project = Project(payload, root)
    opt = dict(aov=pin, protect_mask=protection, lights={
        "near": dict(direction=[0, 0, 1], gain=0, base=0.7),
        "far": dict(base=0, gain=0),
        "rim": dict(base=0, gain=0),
    })
    eff = RelightSet(project, opt, {}, [], size)
    out = Image.new("RGBA", size)
    eff.draw(out, SimpleNamespace(source_seconds=0.5), (0, 0, 0), ())
    assert out.getpixel((4, 20)) != out.getpixel((4, 8))
    assert out.getpixel((4, 8)) == out.getpixel((24, 20)) == out.getpixel((0, 20))
    with pytest.raises(ValueError, match="exactly match"):
        RelightSet(project, dict(aov=pin), {}, [], (31, 24))
