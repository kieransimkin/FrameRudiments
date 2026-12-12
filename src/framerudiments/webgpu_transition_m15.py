"""Explicit offline WebGPU adapter for pinned two-source RGBA8 transitions."""
import argparse
from hashlib import sha256 as digest_bytes
import json
from io import BytesIO
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from PIL import Image

from .gpu_dissolve_fixture import DIRECTIONS, PROFILES, wire_parameters
from .gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _target_directory
from .io import fields, number, parse_json, sha256, write_json
from .webgpu_m15 import _browser_result, _browser_runtime, _check_browser_runtime, _validate_runtime_receipt


SCHEMA = 'framerudiments.webgpu-transition.v1'
RECEIPT = 'framerudiments.webgpu-transition-receipt.v1'
MAX_CASES = 16
MAX_PNG = 16 * 1024**2
MAX_OUTPUT = 32 * 1024**2
MAX_REQUEST = 16384


def _bounded_read(path, limit):
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('WebGPU input exceeds its byte limit')
    return data


def _exact_file(path, data):
    return path.is_file() and _bounded_read(path, len(data)) == data


def _rgba(root, reference):
    fields(reference, {'path', 'sha256'}, 'WebGPU source')
    name, digest = reference.get('path'), reference.get('sha256')
    if (not isinstance(name, str) or not name or '\\' in name or ':' in name or
            Path(name).is_absolute() or '..' in Path(name).parts):
        raise ValueError('WebGPU source must be a local PNG beneath the manifest directory')
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', digest):
        raise ValueError('WebGPU source requires a SHA-256 pin')
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('WebGPU source must resolve to a local file beneath the manifest directory')
    payload = _bounded_read(path, MAX_PNG)
    if digest_bytes(payload).hexdigest() != digest.lower():
        raise ValueError('WebGPU source SHA-256 differs')
    # PNG's IHDR bit depth is not preserved by Pillow when it converts a 16-bit
    # RGBA PNG to an 8-bit image. Reject the conversion at the source boundary.
    if payload[:8] != b'\x89PNG\r\n\x1a\n' or payload[12:16] != b'IHDR' or payload[24:26] != b'\x08\x06':
        raise ValueError('WebGPU source must be an RGBA8 PNG')
    with Image.open(BytesIO(payload), formats=('PNG',)) as image:
        if (image.mode != 'RGBA' or image.width > 1920 or image.height > 1080 or
                getattr(image, 'n_frames', 1) != 1):
            raise ValueError('WebGPU source must be a single RGBA8 PNG up to 1920x1080')
        return image.size, image.tobytes(), digest.lower(), path


def _cases(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_CASES:
        raise ValueError('WebGPU transition requires 1..16 authored cases')
    result = []
    for case in value:
        if not isinstance(case, dict) or case.get('transition_style') not in PROFILES:
            raise ValueError('WebGPU supports only dissolve, wipe and radial')
        style = case['transition_style']
        allowed = {'transition_style', 'progress'}
        if style != 'dissolve':
            allowed |= {'feather', 'direction' if style == 'wipe' else 'center'}
        fields(case, allowed, 'transition case')
        config = dict(transition_style=style, progress=number(case.get('progress'), 'progress', minimum=0, maximum=1))
        if style != 'dissolve':
            config['feather'] = number(case.get('feather', 0), 'feather', minimum=0, maximum=1)
        if style == 'wipe':
            direction = case.get('direction', 'right')
            if direction not in DIRECTIONS:
                raise ValueError('Invalid wipe direction')
            config['direction'] = direction
        if style == 'radial':
            center = case.get('center', [.5, .5])
            if not isinstance(center, list) or len(center) != 2:
                raise ValueError('Radial center requires two normalized coordinates')
            config['center'] = [number(x, 'center', minimum=0, maximum=1) for x in center]
        result.append(config)
    return result


def render_transition_batch(manifest, output, *, browser, runtime, mode, node=None):
    """Render a finite, pinned transition batch. No implicit CPU or GL fallback."""
    manifest = Path(manifest).resolve(strict=True)
    if not manifest.is_file():
        raise ValueError('WebGPU manifest must be a regular local file')
    raw = _bounded_read(manifest, MAX_REQUEST)
    request = parse_json(raw.decode('utf-8-sig'))
    fields(request, {'schema', 'from', 'to', 'frames'}, 'WebGPU transition manifest')
    if request.get('schema') != SCHEMA:
        raise ValueError(f'Expected {SCHEMA}')
    cases = _cases(request.get('frames'))
    size, a, a_pin, a_path = _rgba(manifest.parent, request.get('from'))
    other_size, b, b_pin, b_path = _rgba(manifest.parent, request.get('to'))
    if other_size != size or len(a) * len(cases) > MAX_OUTPUT:
        raise ValueError('WebGPU requires equal-size sources and at most 32 MiB of output pixels')
    command, pins = _browser_runtime(browser, runtime, mode, node)
    target = _target_directory(output)
    _probe_capture_parent(target.parent)
    with TemporaryDirectory(prefix='.wg-', dir=target.parent) as name:
        staging = Path(name)
        (staging / 'a.rgba').write_bytes(a)
        (staging / 'b.rgba').write_bytes(b)
        fixture = staging / 'inputs.json'
        write_json(fixture, {'input': 'rgba-files-v1', 'width': size[0], 'height': size[1],
                             'cases': [wire_parameters(case) for case in cases]})
        result = _browser_result(command, fixture, staging)
        _validate_runtime_receipt(result, mode=mode, expected_bytes=len(a))
        _check_browser_runtime(pins)
        if (not _exact_file(manifest, raw) or sha256(a_path) != a_pin or sha256(b_path) != b_pin or
                not _exact_file(staging / 'a.rgba', a) or not _exact_file(staging / 'b.rgba', b)):
            raise ValueError('WebGPU inputs changed during execution')
        expected = {f'frame-{i}.rgba' for i in range(len(cases))}
        if (type(result.get('frame_count')) is not int or result['frame_count'] != len(cases) or
                set(path.name for path in staging.iterdir()) != expected | {'inputs.json', 'a.rgba', 'b.rgba'}):
            raise ValueError('WebGPU returned an incomplete or unexpected frame batch')
        rendered = []
        for i, case in enumerate(cases):
            readback = staging / f'frame-{i}.rgba'
            if readback.is_symlink() or not readback.is_file() or readback.stat().st_size != len(a):
                raise ValueError('WebGPU returned an invalid RGBA8 frame')
            data = _bounded_read(readback, len(a))
            progress = case['progress']
            if len(data) != len(a) or (progress == 0 and data != a) or (progress == 1 and data != b):
                raise ValueError('WebGPU returned invalid bytes or changed an exact endpoint')
            path = staging / f'frame-{i:04d}.png'
            Image.frombytes('RGBA', size, data).save(path)
            rendered.append({'index': i, **case, 'path': path.name, 'sha256': sha256(path)})
            readback.unlink()
        for path in (fixture, staging / 'a.rgba', staging / 'b.rgba'):
            path.unlink()
        report = {'schema': RECEIPT, 'manifest_sha256': digest_bytes(raw).hexdigest(),
                  'source_sha256': {'from': a_pin, 'to': b_pin}, 'dimensions': list(size), 'frames': rendered,
                  'adapter': result['adapter'], 'browser': result['browser'], 'node': result['node'], 'mode': mode,
                  'browser_sha256': pins[Path(command[3])], 'worker_sha256': pins[Path(command[1])],
                  'package_lock_sha256': pins[Path(command[2]) / 'package-lock.json'],
                  'logical_buffer_bytes': result['logical_buffer_bytes'], 'cpu_fallback_used': False}
        write_json(staging / 'receipt.json', report)
        _publish_directory(target, staging)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    parser.add_argument('--output', required=True)
    parser.add_argument('--browser', required=True)
    parser.add_argument('--runtime', required=True)
    parser.add_argument('--mode', choices=('default', 'swiftshader'), required=True)
    parser.add_argument('--node')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(render_transition_batch(**vars(args)), indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f'FrameRudiments WebGPU: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())