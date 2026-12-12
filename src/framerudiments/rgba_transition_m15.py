"""Shared admission and publication for bounded, offline RGBA8 transitions."""
from dataclasses import dataclass
from hashlib import sha256 as digest_bytes
from io import BytesIO
from pathlib import Path
import re

from PIL import Image

from .effect_graph_transition_geometry import GEOMETRY_DEFAULTS, GEOMETRY_RANGES
from .effect_graph_mattes import KEY_SPACES, MAX_KEY_COLOURS
from .gpu_dissolve_fixture import DIRECTIONS, PROFILES
from .io import fields, number, parse_json, sha256


SCHEMA = 'framerudiments.rgba-transition.v1'
LEGACY_SCHEMA = 'framerudiments.webgpu-transition.v1'
MAX_CASES = 16
MAX_PNG = 16 * 1024**2
MAX_OUTPUT = 32 * 1024**2
MAX_REQUEST = 16384


def bounded_read(path, limit):
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Transition input exceeds its byte limit')
    return data


def exact_file(path, data):
    return path.is_file() and bounded_read(path, len(data)) == data


def _rgba(root, reference):
    fields(reference, {'path', 'sha256'}, 'transition source')
    name, digest = reference.get('path'), reference.get('sha256')
    if (not isinstance(name, str) or not name or '\\' in name or ':' in name or
            Path(name).is_absolute() or '..' in Path(name).parts):
        raise ValueError('Transition source must be a local PNG beneath the manifest directory')
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', digest):
        raise ValueError('Transition source requires a SHA-256 pin')
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Transition source must resolve to a local file beneath the manifest directory')
    payload = bounded_read(path, MAX_PNG)
    if digest_bytes(payload).hexdigest() != digest.lower():
        raise ValueError('Transition source SHA-256 differs')
    # Pillow may silently reduce a 16-bit RGBA PNG to 8-bit. Verify the IHDR.
    if payload[:8] != b'\x89PNG\r\n\x1a\n' or payload[12:16] != b'IHDR' or payload[24:26] != b'\x08\x06':
        raise ValueError('Transition source must be an RGBA8 PNG')
    with Image.open(BytesIO(payload), formats=('PNG',)) as image:
        if (image.mode != 'RGBA' or image.width > 1920 or image.height > 1080 or
                getattr(image, 'n_frames', 1) != 1):
            raise ValueError('Transition source must be a single RGBA8 PNG up to 1920x1080')
        return image.size, image.tobytes(), digest.lower(), path


def _cases(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_CASES:
        raise ValueError('Transition requires 1..16 authored cases')
    result = []
    for case in value:
        if not isinstance(case, dict) or case.get('transition_style') not in (*PROFILES, 'matte'):
            raise ValueError('Only dissolve, wipe, radial, zoom and matte are supported')
        style = case['transition_style']
        allowed = {'transition_style', 'progress'}
        if style != 'dissolve':
            allowed.add('feather')
        if style in ('wipe', 'zoom'):
            allowed.add('direction')
        if style in ('radial', 'zoom'):
            allowed.add('center')
        if style == 'zoom':
            allowed |= {'strength', 'zoom'}
        if style == 'matte':
            allowed |= {'matte_channel', 'invert', 'threshold', 'mask_gamma'}
            if case.get('matte_channel') == 'chroma':
                allowed |= {'key_color', 'key_colors', 'key_space', 'tolerance', 'softness'}
        fields(case, allowed, 'transition case')
        config = dict(transition_style=style, progress=number(case.get('progress'), 'progress', minimum=0, maximum=1))
        if style != 'dissolve':
            config['feather'] = number(case.get('feather', 0), 'feather', minimum=0, maximum=1)
        if style in ('wipe', 'zoom'):
            direction = case.get('direction', 'right')
            if direction not in DIRECTIONS:
                raise ValueError(f'Invalid {style} direction')
            config['direction'] = direction
        if style in ('radial', 'zoom'):
            center = case.get('center', [.5, .5])
            if not isinstance(center, list) or len(center) != 2:
                raise ValueError(f'{style.capitalize()} center requires two normalized coordinates')
            config['center'] = [number(x, 'center', minimum=0, maximum=1) for x in center]
        if style == 'zoom':
            for key in ('strength', 'zoom'):
                low, high = GEOMETRY_RANGES[key]
                config[key] = number(case.get(key, GEOMETRY_DEFAULTS[key]), key, minimum=low, maximum=high)
        if style == 'matte':
            channel, invert = case.get('matte_channel', 'alpha'), case.get('invert', False)
            if channel not in ('alpha', 'luminance', 'chroma') or type(invert) is not bool:
                raise ValueError('Offline matte requires an alpha, luminance or chroma channel and a boolean invert')
            config.update(matte_channel=channel, invert=invert,
                          threshold=number(case.get('threshold', .5), 'threshold', minimum=0, maximum=1))
            if 'mask_gamma' in case:
                config['mask_gamma'] = number(case['mask_gamma'], 'mask_gamma', minimum=.1, maximum=8)
            if channel == 'chroma':
                space = case.get('key_space', 'rgb')
                if not isinstance(space, str) or space not in KEY_SPACES:
                    raise ValueError('Offline chroma key_space must be rgb or oklab')
                config['key_space'] = space
                if 'key_colors' in case:
                    colours = case['key_colors']
                    limit = MAX_KEY_COLOURS - int('key_color' in case)
                    if not isinstance(colours, list) or not 1 <= len(colours) <= limit:
                        raise ValueError(f'Offline chroma key_colors must contain 1..{limit} colours')
                    config['key_colors'] = [_key_colour(colour) for colour in colours]
                if 'key_color' in case or 'key_colors' not in case:
                    config['key_color'] = _key_colour(case.get('key_color', '#00ff00'))
                for key in ('tolerance', 'softness'):
                    config[key] = number(case.get(key, .1), key, minimum=0, maximum=1)
        result.append(config)
    return tuple(result)


def _key_colour(colour):
    if not isinstance(colour, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', colour):
        raise ValueError('Offline chroma key colours must be #RRGGBB')
    return colour.lower()


@dataclass(frozen=True)
class TransitionRequest:
    manifest: Path
    raw: bytes
    size: tuple
    a: bytes
    b: bytes
    sources: tuple
    cases: tuple
    matte: bytes | None = None

    @classmethod
    def load(cls, manifest):
        manifest = Path(manifest).resolve(strict=True)
        if not manifest.is_file():
            raise ValueError('Transition manifest must be a regular local file')
        raw = bounded_read(manifest, MAX_REQUEST)
        request = parse_json(raw.decode('utf-8-sig'))
        fields(request, {'schema', 'from', 'to', 'matte', 'frames'}, 'transition manifest')
        if request.get('schema') not in (SCHEMA, LEGACY_SCHEMA):
            raise ValueError(f'Expected {SCHEMA} or {LEGACY_SCHEMA}')
        cases = _cases(request.get('frames'))
        needs_matte = any(case['transition_style'] == 'matte' for case in cases)
        if needs_matte != ('matte' in request):
            raise ValueError('A pinned matte PNG is required exactly when the batch includes matte reveals')
        size, a, a_pin, a_path = _rgba(manifest.parent, request.get('from'))
        other_size, b, b_pin, b_path = _rgba(manifest.parent, request.get('to'))
        if other_size != size or len(a) * len(cases) > MAX_OUTPUT:
            raise ValueError('Transitions require equal-size sources and at most 32 MiB of output pixels')
        pins = ((a_path, a_pin), (b_path, b_pin))
        matte = None
        if needs_matte:
            matte_size, matte, pin, path = _rgba(manifest.parent, request['matte'])
            if matte_size != size:
                raise ValueError('Transition matte must have the same dimensions as both sources')
            pins += ((path, pin),)
        return cls(manifest, raw, size, a, b, pins, cases, matte)

    def verify(self):
        if not exact_file(self.manifest, self.raw) or any(
            digest_bytes(bounded_read(path, MAX_PNG)).hexdigest() != pin for path, pin in self.sources
        ):
            raise ValueError('Transition inputs changed during execution')

    def evidence(self):
        sides = ('from', 'to', 'matte') if self.matte is not None else ('from', 'to')
        return {'manifest_sha256': digest_bytes(self.raw).hexdigest(),
                'source_sha256': {side: pair[1] for side, pair in zip(sides, self.sources, strict=True)},
                'dimensions': list(self.size)}

    def save_frame(self, staging, index, data):
        case = self.cases[index]
        progress = case['progress']
        if len(data) != len(self.a) or (progress == 0 and data != self.a) or (progress == 1 and data != self.b):
            raise ValueError('Transition returned invalid bytes or changed an exact endpoint')
        path = staging / f'frame-{index:04d}.png'
        Image.frombytes('RGBA', self.size, data).save(path)
        return {'index': index, **case, 'path': path.name, 'sha256': sha256(path)}