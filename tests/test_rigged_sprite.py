from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments.rigged_sprite import RiggedSpriteLayer


def config():
    return {
        "id": "puppet", "type": "rigged-sprite", "position": [12.5, 14.25],
        "bones": [
            {"id": "hand", "parent": "elbow", "offset": [5.5, 0]},
            {"id": "shoulder", "rotation": {"keys": [
                {"time": 0, "value": 0}, {"time": 1, "value": 90},
            ]}},
            {"id": "elbow", "parent": "shoulder", "offset": [7.0, 0]},
        ],
        "parts": [
            {"bone": "shoulder", "asset": "red", "pivot": [2, 2]},
            {"bone": "hand", "asset": "lime", "pivot": [2, 2],
             "variants": {"alt": "blue"}, "variant_keys": [{"time": .5, "variant": "alt"}]},
        ],
    }


def fake_project(tmp_path):
    for name in ("red", "lime", "blue"):
        Image.new("RGBA", (4, 4), name).save(tmp_path / f"{name}.png")
    return SimpleNamespace(ref=lambda name: {"path": tmp_path / f"{name}.png"})


def test_hierarchy_interpolates_parent_and_keeps_subpixel_joint_positions(tmp_path):
    layer = RiggedSpriteLayer(fake_project(tmp_path), config())
    assert layer.pose(0)["hand"] == pytest.approx((25, 14.25, 0))
    assert layer.pose(1)["hand"] == pytest.approx((12.5, 1.75, 90))
    assert layer.pose(.5)["hand"] == pytest.approx((21.33883476, 5.41116524, 45))


def test_variant_swaps_without_changing_the_skeleton_and_render_seeks(tmp_path):
    layer = RiggedSpriteLayer(fake_project(tmp_path), config())
    joint = layer.pose(.5)["hand"]
    assert layer.parts[-1].at(.499).getpixel((2, 2))[:3] == (0, 255, 0)
    assert layer.parts[-1].at(.5).getpixel((2, 2))[:3] == (0, 0, 255)

    def draw(seconds):
        canvas = Image.new("RGBA", (32, 32))
        assert layer.draw(canvas, SimpleNamespace(source_seconds=seconds))
        return canvas

    alternate = draw(.5)
    draw(.25)
    assert draw(.5).tobytes() == alternate.tobytes()
    assert alternate.getpixel((round(joint[0]), round(joint[1])))[:3] == (0, 0, 255)


def test_disconnected_cycle_is_rejected_before_loading_sprites():
    cfg = config()
    cfg["bones"][2]["parent"] = "hand"
    with pytest.raises(ValueError, match="cycle"):
        RiggedSpriteLayer(None, cfg)
