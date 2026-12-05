"""Stateless shooting-star reveal for an entire transparent artwork branch."""
from __future__ import annotations

import math

from PIL import Image, ImageColor

METEOR_DEFAULTS = dict(star_angle=8., star_trail=.24, star_width=.11, star_brightness=.75)
METEOR_RANGES = dict(star_angle=(1., 80.), star_trail=(.02, 1.), star_width=(.002, .5),
                     star_brightness=(0., 1.))
METEOR_FIELDS = frozenset(METEOR_RANGES) | {'star_colour', 'star_light_mask'}


def validate_meteor(config):
    if config.get('transition_style') != 'shooting_star':
        if METEOR_FIELDS.intersection(config):
            raise ValueError('star parameters require shooting_star transition')
        return
    if config.get('direction', 'right') not in {'right', 'left'}:
        raise ValueError('shooting_star direction must be left or right; trajectory always descends')
    if not isinstance(config.get('star_light_mask', 'paint'), str) or config.get('star_light_mask', 'paint') not in {'paint', 'bounds'}:
        raise ValueError('star_light_mask must be paint or bounds')
    for name, (low, high) in METEOR_RANGES.items():
        value = config.get(name, METEOR_DEFAULTS[name])
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f'{name} must be finite in [{low}, {high}]')
    colour = config.get('star_colour', '#8bffcf')
    if not isinstance(colour, str):
        raise ValueError('star_colour must be a CSS colour')
    try:
        ImageColor.getrgb(colour)
    except (ValueError, TypeError) as error:
        raise ValueError('star_colour must be a CSS colour') from error


def meteor_transition(before, after, config):
    """A moving bright head and tapering trail uncover the incoming alpha.

    By default light is confined to incoming paint, preserving letter counters.
    ``star_light_mask: bounds`` allows a bright head/glint in a padded local
    area for a more visible reveal. Group a carrier and editable lettering
    before this node to reveal both with one source-clocked progress value.
    Rendering only the alpha union bounds keeps 4K lyric layers inexpensive.
    """
    import numpy as np

    validate_meteor(config)
    if before.mode != 'RGBA' or after.mode != 'RGBA' or before.size != after.size:
        raise ValueError('shooting_star requires equal-sized RGBA inputs')
    progress = config.get('progress', 0.)
    if type(progress) not in (int, float) or not math.isfinite(progress) or not 0 <= progress <= 1:
        raise ValueError('shooting_star progress must be finite in [0, 1]')
    if progress == 0:
        return before.copy()
    if progress == 1:
        return after.copy()
    bounds = [b for b in (before.getchannel('A').getbbox(), after.getchannel('A').getbbox()) if b]
    if not bounds:
        return Image.new('RGBA', before.size)
    box = (min(b[0] for b in bounds), min(b[1] for b in bounds),
           max(b[2] for b in bounds), max(b[3] for b in bounds))
    bounded_light = config.get('star_light_mask', 'paint') == 'bounds'
    if bounded_light:
        margin = math.ceil(min(box[2]-box[0], box[3]-box[1])*
                           config.get('star_width', METEOR_DEFAULTS['star_width'])*2)
        box = (max(0, box[0]-margin), max(0, box[1]-margin),
               min(before.width, box[2]+margin), min(before.height, box[3]+margin))
    width, height = box[2]-box[0], box[3]-box[1]
    angle = math.radians(config.get('star_angle', METEOR_DEFAULTS['star_angle']))
    direction = -1 if config.get('direction', 'right') == 'left' else 1
    dx, dy = direction*math.cos(angle), math.sin(angle)
    span = abs(dx)*width+dy*height
    radius = max(.6, min(width, height)*config.get('star_width', METEOR_DEFAULTS['star_width']))
    length = max(1., span*config.get('star_trail', METEOR_DEFAULTS['star_trail']))
    front = (progress-.5)*(span+4*radius)
    colour = np.array(ImageColor.getrgb(config.get('star_colour', '#8bffcf'))[:3], np.float32)/255
    strength = config.get('star_brightness', METEOR_DEFAULTS['star_brightness'])*math.sin(math.pi*progress)**.5
    source_a, source_b = np.asarray(before.crop(box)), np.asarray(after.crop(box))
    result = np.zeros((height, width, 4), np.uint8)
    x = np.arange(width, dtype=np.float32)[None, :]+.5-width/2
    feather = max(config.get('feather', .055)*span, 1.)
    for row in range(0, height, 64):
        y = np.arange(row, min(row+64, height), dtype=np.float32)[:, None]+.5-height/2
        along, across = x*dx+y*dy, -x*dy+y*dx
        t = np.clip((front-along)/feather+.5, 0, 1)
        weight = (t*t*(3-2*t))[..., None]
        a, b = source_a[row:row+64].astype(np.float32)/255, source_b[row:row+64].astype(np.float32)/255
        alpha = a[..., 3:4]*(1-weight)+b[..., 3:4]*weight
        premul = a[..., :3]*a[..., 3:4]*(1-weight)+b[..., :3]*b[..., 3:4]*weight
        behind = front-along
        taper = np.clip(1-behind/length, 0, 1)
        tail = np.exp(-np.square(across/(radius*(.2+.6*taper))))*taper*taper*(behind >= 0)
        core = np.exp(-np.square(behind/(radius*.6))-np.square(across/(radius*.5)))
        glint = (np.exp(-np.square(behind/(radius*2.4))-np.square(across/(radius*.11)))+
                 np.exp(-np.square(behind/(radius*.11))-np.square(across/(radius*1.7))))*.45
        light = np.clip((tail*.48+core*.85+glint)*strength, 0, .96)[..., None]
        if not bounded_light:
            light *= b[..., 3:4]
        tint = colour[None, None, :]*(1-core[..., None]*.75)+core[..., None]*.75
        premul, alpha = premul*(1-light)+tint*light, alpha*(1-light)+light
        rgb = np.divide(premul, alpha, out=np.zeros_like(premul), where=alpha > 0)
        result[row:row+64] = np.uint8(np.rint(np.clip(np.concatenate((rgb, alpha), axis=-1), 0, 1)*255))
    output = Image.new('RGBA', before.size)
    output.paste(Image.fromarray(result, 'RGBA'), box[:2])
    return output
