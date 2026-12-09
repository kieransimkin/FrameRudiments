"""Test RGBA orientation, pin admission, and exact CFR filter feedback."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.sonic_club_footage import write_footage_manifest
import test_sprite_groups as shared
from test_isf_feedback_bank import need_context

fixture = shared.fixture
ROOT = Path(__file__).resolve().parents[1]


def pin(root, path):
    return dict(path=path.relative_to(root).as_posix(), sha256=sha256(path.read_bytes()).hexdigest())


def scene(fixture, source, *, key="image-pass", end=8000, changes=None, bounds=(10, 10, 74, 58)):
    base, _, _, root = fixture
    path = root / "filter.fs"
    shader = ROOT / "examples" / "isf-filters" / f"{key}.fs"
    path.write_bytes(shader.read_bytes())
    opts = dict(shader=pin(root, path), trusted_shader=True)
    if source is not None:
        opts["input_image"] = source
    if changes:
        changes(opts)
    layer = dict(type="sonic-visualiser", id="visible", mode="isf-audio", bounds=list(bounds), isf_audio=opts)
    base = dict(
        base,
        audio=dict(base["audio"], end_sample=end, repeats=2),
        layers=[layer],
        render_quality=dict(enabled=False),
    )
    return Project(base, root)


def still(root):
    path = root / "art.png"
    im = Image.new("RGBA", (64, 48), (0, 0, 255, 255))
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 0, 31, 23), fill=(255, 0, 0, 255))
    draw.rectangle((32, 0, 63, 23), fill=(0, 255, 0, 128))
    draw.rectangle((32, 24, 63, 47), fill=(255, 255, 255, 0))
    im.save(path)
    return pin(root, path)


def footage(root):
    path = root / "footage"
    path.mkdir()
    for n, hue in enumerate(("#ffb4d0", "#4091f8", "#ffb46c", "#c0f275", "#845abf", "#22a88a")):
        im = Image.new("RGB", (64, 48), "#111727")
        ImageDraw.Draw(im).rectangle((4 + n * 5, 8, 27 + n * 5, 30), fill=hue)
        im.save(path / f"{n:08d}.png")
    output = Path(write_footage_manifest(path, 6)["path"])
    return pin(root, output)


@pytest.mark.isf_gl
def test_still_orientation_alpha_and_no_pcm_needed(fixture):
    need_context()
    root = fixture[3]
    p = scene(fixture, {"file": still(root)})
    with closing(Compositor(p, layer_cache=False)) as c:
        frame = c.frame(0)[0]
        assert frame.getpixel((19, 18)) == (255, 0, 0)
        assert frame.getpixel((61, 18)) == (0, 128, 0)
        assert frame.getpixel((19, 46)) == (0, 0, 255)
        assert frame.getpixel((61, 46)) == (0, 0, 0)
        assert c.frame_reports()["visible"]["isf_audio"]["input_image_frame"] == 0
        assert c.layers[0].isf.pcm is None


@pytest.mark.isf_gl
def test_filtered_footage_holds_native_frames_and_feedback_reconstructs(fixture):
    need_context()
    root = fixture[3]
    source = {"footage": dict(manifest=footage(root), edge="error")}
    p = scene(fixture, source, key="footage-afterimage")
    with closing(Compositor(p, layer_cache=False)) as c:
        first = c.frame(0)[0].tobytes()
        one = c.frame(19)[0].tobytes()
        assert one != first
        assert c.frame_reports()["visible"]["isf_audio"]["input_image_frame"] == 3
        c.frame(0)
        assert c.frame(19)[0].tobytes() == one
        assert c.frame(30)[0].tobytes() == first
        assert c.frame(49)[0].tobytes() == one
    with closing(Compositor(p, layer_cache=False)) as c:
        assert c.frame(19)[0].tobytes() == one


@pytest.mark.isf_gl
def test_offset_and_hold_on_explicit_footage(fixture):
    need_context()
    root = fixture[3]
    source = {"footage": dict(manifest=footage(root), offset_seconds=0.5, edge="hold")}
    p = scene(fixture, source)
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(0)
        assert c.frame_reports()["visible"]["isf_audio"]["input_image_frame"] == 3
        c.frame(29)
        assert c.frame_reports()["visible"]["isf_audio"]["input_image_frame"] == 5


@pytest.mark.parametrize("case", ["unbound", "pin", "range"])
def test_inadmissible_image_inputs(fixture, case):
    root = fixture[3]
    if case == "unbound":
        p, match = scene(fixture, None), "require input_image"
    elif case == "pin":
        p, match = scene(fixture, {"file": dict(still(root), sha256="0" * 64)}), "hash mismatch"
    else:
        p, match = scene(fixture, {"footage": dict(manifest=footage(root), edge="error")}, end=16000), "cover"
    with pytest.raises(ValueError, match=match):
        Compositor(p)


def test_catalogue_marks_image_bindings_distinct_from_controls():
    report = inspect_bank(ROOT / "examples" / "isf-filters")
    assert report["matches"] == report["total"] == 12
    assert all(row["kind"] == "filter" and row["needs_input_image"] for row in report["files"])
    assert all("inputImage" not in row["requires_controls"] for row in report["files"])
