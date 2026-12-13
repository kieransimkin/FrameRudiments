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


def test_profile_mirrors_about_translated_root_and_preserves_pixels(tmp_path):
    project = fake_project(tmp_path)
    image = Image.new("RGBA", (7, 4))
    image.putpixel((6, 2), (100, 80, 70, 145))
    image.putpixel((1, 0), (120, 220, 90, 255))
    image.save(tmp_path / "blue.png")
    cfg = config()
    cfg.update(position=[17, 15], x=2)
    cfg["bones"][1]["offset"] = [1, 0]
    cfg["parts"][1]["pivot"] = [1, 2]
    normal = RiggedSpriteLayer(project, cfg)
    mirrored = RiggedSpriteLayer(project, dict(cfg, facing="left"))
    for t in [0, .5, 1]:
        x, y, a = normal.pose(t)["hand"]
        assert mirrored.pose(t)["hand"] == pytest.approx((40-x, y, -a))
        frames = []
        for layer in (normal, mirrored):
            frame = Image.new("RGBA", (40, 32))
            layer.draw(frame, SimpleNamespace(source_seconds=t))
            frames.append(frame)
        assert frames[0].transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes() == frames[1].tobytes()


def test_default_direction_changes_cut_at_full_width(tmp_path):
    cfg = config()
    cfg["facing_keys"] = [{"time": 1, "facing": "left"}, {"time": 2, "facing": "right"}]
    layer = RiggedSpriteLayer(fake_project(tmp_path), cfg)
    for i in range(180):
        assert layer.facing_scale(i / 60) == (-1 if 60 <= i < 120 else 1)


def test_turn_and_return_with_left_source_and_world_travel(tmp_path):
    cfg = config()
    cfg.update(source_facing="left", facing="right", x={"keys": [
        {"time": 0, "value": 0}, {"time": 1, "value": 4}, {"time": 2, "value": 0}]},
        facing_keys=[{"time": .75, "duration": .5, "facing": "left"},
                     {"time": 2, "facing": "right"}])
    layer = RiggedSpriteLayer(fake_project(tmp_path), cfg)
    assert [layer.facing_scale(t) for t in (0, .75, 1, 1.25, 2)] == [-1, -1, .15, 1, -1]
    assert layer.pose(1)["shoulder"][0] == 16.5
    assert layer.pose(1.5)["shoulder"][0] == 14.5
    assert layer.pose(1)["hand"][1] == pytest.approx(1.75)
    assert layer.facing_scale(.875) == pytest.approx(-.575)

    def render(t):
        frame = Image.new("RGBA", (48, 32))
        assert layer.draw(frame, SimpleNamespace(source_seconds=t)) is not None
        return frame.tobytes()

    samples = {i: render(i / 60) for i in range(45, 76)}
    for i in reversed(samples):
        assert render(i / 60) == samples[i]


@pytest.mark.parametrize("bad", [
    {"source_facing": "front"}, {"facing": True}, {"facing_keys": {}},
    {"facing_keys": [{"time": 0, "facing": "left", "duration": -1}]},
    {"facing_keys": [{"time": 1, "facing": "left", "duration": 1},
                     {"time": 1.5, "facing": "right"}]},
    {"facing_keys": [{"time": 0, "facing": "right", "duration": 1}]},
    {"facing_keys": [{"time": 0, "facing": "left", "extra": 1}]},
])
def test_reject_invalid_facing_before_loading_art(bad):
    with pytest.raises(ValueError):
        RiggedSpriteLayer(None, dict(config(), **bad))
