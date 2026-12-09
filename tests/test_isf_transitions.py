"""Test native ISF progress, independent sources and historical feedback."""

from contextlib import closing

from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.sonic_isf import _working_texture_bytes, plans
from test_isf_feedback_bank import need_context
from test_isf_image_filters import ROOT, footage, pin, still
import test_sprite_groups as shared

fixture = shared.fixture

BANK = ROOT / "examples/isf-transitions"


def project(fixture, key="crossfade", *, change=None):
    base, _, _, root = fixture
    shader = root / "transition.fs"
    shader.write_bytes((BANK / f"{key}.fs").read_bytes())
    incoming = root / "incoming.png"
    Image.new("RGB", (16, 24), (255, 255, 0)).save(incoming)
    opts = dict(
        shader=pin(root, shader),
        trusted_shader=True,
        transition=dict(
            start_image={"file": still(root)},
            end_image={"file": pin(root, incoming)},
            start_seconds=0.25,
            duration_seconds=0.5,
        ),
    )
    if change:
        change(root, opts)
    return Project(
        dict(
            base,
            audio=dict(base["audio"], start_sample=8000, end_sample=16000, repeats=2),
            layers=[
                dict(
                    type="sonic-visualiser",
                    mode="isf-audio",
                    id="cut",
                    bounds=[10, 10, 74, 58],
                    isf_audio=opts,
                )
            ],
            render_quality=dict(enabled=False),
        ),
        root,
    )


@pytest.mark.parametrize("key", sorted(p.stem for p in BANK.glob("*.fs")))
@pytest.mark.isf_gl
def test_all_transitions_clamp_and_keep_alpha_at_endpoints(fixture, key):
    need_context()
    with closing(Compositor(project(fixture, key), layer_cache=False)) as c:
        start = c.frame(7)[0]
        assert c.frame_reports()["cut"]["isf_audio"]["progress"] == 0.0
        assert start.getpixel((19, 18)) == (255, 0, 0)
        assert start.getpixel((61, 46)) == (0, 0, 0)
        middle = c.frame(15)[0]
        assert c.frame_reports()["cut"]["isf_audio"]["progress"] == pytest.approx(0.5)
        assert middle.crop((10, 10, 74, 58)).tobytes() != start.crop((10, 10, 74, 58)).tobytes()
        if key == "crossfade":
            # Transparent white cannot bleed into the straight-alpha composite of yellow.
            assert middle.getpixel((61, 46)) == (128, 128, 0)
        end = c.frame(23)[0]
        assert c.frame_reports()["cut"]["isf_audio"]["progress"] == 1.0
        assert end.getpixel((19, 18)) == end.getpixel((61, 46)) == (255, 255, 0)
        assert c.layers[0].isf.pcm is None


@pytest.mark.isf_gl
def test_transition_feedback_with_independent_footage_offsets(fixture):
    need_context()

    def change(root, opts):
        clip = footage(root)
        opts["transition"].update(
            start_image={"footage": {"manifest": clip, "edge": "error"}},
            end_image={"footage": {"manifest": clip, "offset_seconds": 0.5, "edge": "loop"}},
        )

    p = project(fixture, "echo-ribbons", change=change)
    with closing(Compositor(p, layer_cache=False)) as comp:
        for index in range(16):
            before = comp.frame(index)[0].tobytes()
        report = comp.frame_reports()["cut"]["isf_audio"]
        assert report["transition_image_frames"] == {"startImage": 3, "endImage": 0}
        assert report["progress"] == pytest.approx(0.5)
        comp.frame(2)
        assert comp.frame(15)[0].tobytes() == before
        assert comp.frame(45)[0].tobytes() == before
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert cold.frame(15)[0].tobytes() == before


@pytest.mark.parametrize(
    ("case", "match"),
    [
        ("missing", "require transition settings"),
        ("unpaired", "requires start_image, end_image"),
        ("pin", "hash mismatch"),
        ("override", "Unknown ISF controls fields"),
        ("zero", "positive duration"),
        ("range", "within the source excerpt"),
        ("negative", "within the source excerpt"),
        ("bool", "finite"),
        ("input_image", "must not supply"),
    ],
)
def test_disallowed_transition_bindings(fixture, case, match):
    def change(root, opts):
        timing = opts["transition"]
        if case == "missing":
            del opts["transition"]
        elif case == "unpaired":
            del timing["end_image"]
        elif case == "pin":
            timing["end_image"]["file"]["sha256"] = "0" * 64
        elif case == "override":
            opts["controls"] = {"progress": 0.8}
        elif case == "zero":
            timing["duration_seconds"] = 0
        elif case == "range":
            timing["duration_seconds"] = 0.9
        elif case == "negative":
            timing["start_seconds"] = -0.1
        elif case == "bool":
            timing["start_seconds"] = True
        else:
            opts["input_image"] = timing["start_image"]

    with pytest.raises(ValueError, match=match):
        Compositor(project(fixture, change=change))


def test_static_catalogue_and_combined_texture_estimate():
    report = inspect_bank(BANK)
    assert report["matches"] == report["total"] == 10
    assert sum(row["persistent"] for row in report["files"]) == 2
    assert all(row["kind"] == "transition" and row["needs_transition"] for row in report["files"])
    assert all(not row["needs_input_image"] and not row["requires_controls"] for row in report["files"])
    meta = {
        "pass_plan": [{"target": "store", "width": 1160, "height": 1160, "float": True, "persistent": True}]
    }
    # The estimate includes both input textures, without refusing the layout.
    layout = plans(meta, (1920, 1080))
    one = _working_texture_bytes(layout, (1920, 1080), 2_097_152 * 4)
    several = _working_texture_bytes(layout, (1920, 1080), 2 * 2_097_152 * 4)
    assert one < 64 * 1024**2 < several
