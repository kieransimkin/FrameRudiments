import numpy as np
from PIL import Image, ImageDraw
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.lava_lamp import lava_phases, light_room, render_lamp


def silhouette():
    m = Image.new("L", (96, 150))
    d = ImageDraw.Draw(m)
    d.polygon([(11, 6), (80, 23), (47, 65), (84, 136), (22, 136)], 255)
    d.ellipse((25, 27, 41, 43), 0)
    d.rectangle((86, 10, 90, 50), 93)
    return m


def test_phase_integration_pause_loop_seek_and_60fps():
    phases = lava_phases([1, 2, 0, 0, 0.5], 60, period=1)
    assert phases == pytest.approx([0, 1 / 60, 3 / 60, 3 / 60, 3 / 60])
    m = silhouette()
    assert render_lamp(m, 0).tobytes() == render_lamp(m, 1).tobytes()
    samples = lava_phases([1] * 60, 60)
    assert len({render_lamp(m, phase).tobytes() for phase in samples}) == 60


def test_mask_fit_coverage_and_modulation():
    m = silhouette()
    img = render_lamp(m, 0.2)
    assert img.getchannel("A").tobytes() == m.tobytes()
    assert not np.asarray(img)[np.asarray(m) == 0].any()
    box = m.getbbox()
    assert img.crop(box).tobytes() == render_lamp(m.crop(box), 0.2).tobytes()
    assert not render_lamp(Image.new("L", m.size), 0.2).getbbox()
    assert np.asarray(render_lamp(m, 0.2, intensity=0.4)).sum() < np.asarray(img).sum()
    assert np.asarray(render_lamp(m, 0.2, size=1.5)).sum() > np.asarray(img).sum()
    assert render_lamp(img, 0.2).tobytes() == img.tobytes()


def test_graph_controls_random_access():
    graph = EffectGraph(
        dict(
            nodes=[
                dict(id="s", type="source"),
                dict(
                    id="f",
                    type="procedural_field",
                    inputs=["s"],
                    field_type="lava_lamp",
                    field_alpha_source="current",
                ),
            ],
            output="f",
        )
    )
    ref = Image.new("RGBA", (96, 150))
    ref.putalpha(silhouette())

    def pose(phase, size, intensity):
        return graph.render(
            {"s": ref},
            parameter_values={
                ("f", "field_phase"): phase,
                ("f", "field_lava_size"): size,
                ("f", "field_lava_intensity"): intensity,
            },
        ).tobytes()

    first = pose(0.4, 1, 1)
    assert len({first, pose(0.6, 1, 1), pose(0.4, 1.3, 1), pose(0.4, 1, 0.5)}) == 4
    assert first == pose(0.4, 1, 1)


def test_room_tracks_colour_masks_and_alpha():
    room = Image.new("RGBA", (120, 120), (12, 12, 12, 83))
    receiver = Image.new("L", room.size)
    receiver.paste(255, (0, 0, 60, 120))
    for channel in (0, 2):
        lamp = Image.new("RGBA", (12, 12), (255, 0, 0, 255) if not channel else (0, 0, 255, 255))
        result = light_room(room, lamp, (24, 24), receiver=receiver, reach=16)
        assert result.getpixel((30, 30))[channel] > result.getpixel((30, 60))[channel] > 12
        assert result.getpixel((30, 30))[2 - channel] == 12
        assert result.crop((60, 0, 120, 120)).tobytes() == room.crop((60, 0, 120, 120)).tobytes()
        assert result.getchannel("A").tobytes() == room.getchannel("A").tobytes()
        assert light_room(room, lamp, strength=0).tobytes() == room.tobytes()
        assert light_room(room, lamp, (999, 999), reach=4).tobytes() == room.tobytes()
    lamp.putalpha(0)
    assert light_room(room, lamp).tobytes() == room.tobytes()


@pytest.mark.parametrize("value", [float("nan"), -1, True, 20])
def test_invalid_controls(value):
    with pytest.raises(ValueError):
        lava_phases([value], 60)
    with pytest.raises(ValueError):
        render_lamp(silhouette(), 0, size=value)
    with pytest.raises(ValueError):
        light_room(Image.new("RGB", (8, 8)), Image.new("RGBA", (8, 8)), strength=value)
