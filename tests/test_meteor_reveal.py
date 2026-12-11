"""Whole-branch reveal endpoints, transparent paint and source-clock replay."""
import numpy as np
from PIL import Image, ImageDraw
import pytest

from framerudiments.effect_graph import EffectGraph


def fixture():
    before = Image.new('RGBA', (241, 91), (240, 0, 0, 0))
    after = Image.new('RGBA', before.size)
    draw = ImageDraw.Draw(after)
    draw.rounded_rectangle((10, 25, 230, 75), radius=12, fill=(12, 50, 60, 150))
    draw.text((40, 40), 'Words into light', fill='white')
    draw.ellipse((111, 43, 121, 54), fill=(0, 0, 0, 0))
    return dict(a=before, b=after)


def graph(**settings):
    return EffectGraph(dict(nodes=[dict(id='a', type='source'), dict(id='b', type='source'),
        dict(id='reveal', type='transition', inputs=['a', 'b'], transition_style='shooting_star',
             **settings)], output='reveal'))


def test_exact_endpoints_and_seek_reconstruction():
    images = fixture()
    native = graph()
    assert native.render(images).tobytes() == images['a'].tobytes()
    assert native.render(images, parameter_values={('reveal', 'progress'): 1}).tobytes() == images['b'].tobytes()
    first = native.render(images, parameter_values={('reveal', 'progress'): .45}).tobytes()
    native.render(images, parameter_values={('reveal', 'progress'): .88})
    assert first == native.render(images, parameter_values={('reveal', 'progress'): .45}).tobytes()


def test_light_never_paints_outside_incoming_alpha_or_inside_letter_counters():
    images = fixture()
    absent = np.asarray(images['b'])[..., 3] == 0
    native = graph()
    frames = [native.render(images, parameter_values={('reveal', 'progress'): n/60}) for n in range(1, 60)]
    assert len({frame.tobytes() for frame in frames}) > 50
    assert all(np.all(np.asarray(frame)[absent, 3] == 0) for frame in frames)


def test_controls_are_discoverable_and_frame_local():
    native = graph(star_angle=9)
    descriptors = native.control_descriptors('reveal')
    assert descriptors['star_angle']['units'] == 'degrees'
    assert descriptors['star_angle']['range'] == [1., 80.]
    image = native.render(fixture(), parameter_values={('reveal', 'progress'): .5})
    other = native.render(fixture(), parameter_values={('reveal', 'progress'): .5, ('reveal', 'star_angle'): 24})
    assert image.tobytes() != other.tobytes()
    assert native.base_control_value('reveal', 'star_angle') == 9


def test_bounded_glint_is_opt_in_and_still_has_exact_endpoints():
    images = fixture()
    native = graph(star_light_mask='bounds')
    middle = np.asarray(native.render(images, parameter_values={('reveal', 'progress'): .5}))
    assert np.any(middle[..., 3][np.asarray(images['b'])[..., 3] == 0] > 0)
    assert native.render(images, parameter_values={('reveal', 'progress'): 1}).tobytes() == images['b'].tobytes()


@pytest.mark.parametrize('settings', [dict(star_angle=0), dict(star_angle=True), dict(star_trail=2),
                                     dict(star_width=float('nan')), dict(star_colour='no-such-colour'),
                                     dict(direction='up')])
def test_invalid_or_horizontal_trajectory_rejected(settings):
    with pytest.raises(ValueError):
        graph(**settings)


def test_star_fields_cannot_silently_apply_to_other_styles_or_node_families():
    spec = dict(nodes=[dict(id='a', type='source'), dict(id='b', type='source'),
                      dict(id='x', type='transition', inputs=['a', 'b'], star_angle=8)], output='x')
    with pytest.raises(ValueError, match='star'):
        EffectGraph(spec)
