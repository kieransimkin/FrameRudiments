"""Qualify a fixed native Vulkan transition outside the compositor."""
import argparse
import json
from pathlib import Path
import struct
import sys
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from PIL import Image

from framerudiments.effect_graph_transitions import render_transition
from framerudiments.gpu_dissolve_fixture import PROFILES, SIZE, configs, max_difference, sources, wire_parameters
from framerudiments.gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _run, _target_directory
from framerudiments.gstreamer_m15 import _executable
from framerudiments.io import sha256, write_json


FIXTURES = Path(__file__).with_name('fixtures')
NBYTES = SIZE[0] * SIZE[1] * 4
SCHEMA = 'framerudiments.vulkan-dissolve-qualification.v1'


def _device_receipt(text, device_class):
    lines = text.splitlines()
    positions = [n for n, line in enumerate(lines) if line.startswith('FR_VULKAN_DEVICE ')]
    if len(positions) != 1 or positions[0] + 1 >= len(lines):
        raise ValueError('Invalid Vulkan device receipt')
    row = positions[0]
    name = lines[row + 1]
    if not 1 <= len(name) <= 255 or not name.isascii() or not name.isprintable():
        raise ValueError('Invalid Vulkan device name')
    try:
        vendor, device, kind, api, driver, allocated = map(int, lines[row].split()[1:])
    except ValueError as exc:
        raise ValueError('Invalid Vulkan device receipt') from exc
    if (kind not in ({4} if device_class == 'software' else {1, 2}) or not 3 * NBYTES <= allocated <= 3 * 1024**2
            or not all(0 <= x < 2**32 for x in (vendor, device, api, driver)) or api < 1 << 22):
        raise ValueError('Vulkan device class, API or allocation does not match the plan')
    return {'vendor_id': vendor, 'device_id': device, 'name': name, 'device_type': kind,
            'api_version': f'{(api >> 22) & 127}.{(api >> 12) & 1023}.{api & 4095}',
            'driver_version_raw': driver, 'allocated_buffer_bytes': allocated}


def qualify(output, *, device_index, device_class, compiler=None, shader_compiler=None, sdk_root=None,
            profile='dissolve'):
    cases = configs(profile)
    if type(device_index) is not int or not 0 <= device_index < 32 or device_class not in {'software', 'hardware'}:
        raise ValueError('Select an explicit Vulkan device index (0–31) and software or hardware class')
    if not sys.platform.startswith('linux') or sys.byteorder != 'little':
        raise ValueError('This native Vulkan fixture requires a little-endian Linux host')
    target = _target_directory(output)
    cc = _executable(compiler, 'cc')
    glslang = _executable(shader_compiler, 'glslangValidator')
    if cc is None or glslang is None:
        raise ValueError('Install the optional C compiler, Vulkan development headers/loader and glslangValidator')
    _probe_capture_parent(target.parent)
    host = FIXTURES / 'vulkan-dissolve.c'
    shader = FIXTURES / 'vulkan-dissolve.comp'
    a, b = sources()
    source_pixels = a.tobytes() + b.tobytes()
    with TemporaryDirectory(prefix='.fr-m15-vulkan-', dir=target.parent) as work:
        directory = Path(work)
        exe = directory / 'vulkan-fixture'
        spirv = directory / 'dissolve.spv'
        extra = []
        if sdk_root is not None:
            sdk_root = Path(sdk_root).resolve(strict=True)
            extra = ['-I', str(sdk_root / 'include'), '-L', str(sdk_root / 'lib')]
        host_pin, shader_pin = sha256(host), sha256(shader)
        _run([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', *extra, str(host), '-o', str(exe), '-lvulkan'],
             cwd=directory, timeout=30)
        _run([glslang, '-V', '--target-env', 'vulkan1.0', '-o', str(spirv), str(shader)], cwd=directory, timeout=30)
        if (sha256(host), sha256(shader)) != (host_pin, shader_pin):
            raise RuntimeError('Vulkan fixture sources changed during compilation')
        pins = {'host_source_sha256': host_pin, 'shader_source_sha256': shader_pin,
                'spirv_sha256': sha256(spirv), 'compiled_fixture_sha256': sha256(exe)}
        (directory / 'sources.rgba').write_bytes(source_pixels)
        (directory / 'cases.bin').write_bytes(b''.join(struct.pack('<fIfff', *wire_parameters(case)) for case in cases))
        start = monotonic()
        metadata = _run([str(exe), str(device_index), device_class], cwd=directory, timeout=20)
        elapsed = monotonic() - start
        device = _device_receipt(metadata.strip(), device_class)
        if (sha256(spirv), sha256(exe)) != (pins['spirv_sha256'], pins['compiled_fixture_sha256']):
            raise RuntimeError('Vulkan fixture program changed during execution')
        raw = directory / 'result.rgba'
        if raw.stat().st_size != len(cases) * NBYTES:
            raise RuntimeError('Vulkan returned the wrong number of RGBA8 bytes')
        pixels = raw.read_bytes()
        reports = []
        for n, case in enumerate(cases):
            p = case['progress']
            actual = pixels[n * NBYTES:(n + 1) * NBYTES]
            expected = render_transition(a, b, case).tobytes()
            maximum = max_difference(actual, expected)
            if maximum > (0 if p in (0, 1) else 1):
                raise RuntimeError(f'Vulkan {profile} parity failed at {p}: maximum channel error {maximum}')
            path = directory / f'{profile}-{n}.png'
            Image.frombytes('RGBA', SIZE, actual).save(path)
            reports.append({**({} if profile == 'dissolve' else case), 'progress': p, 'max_cpu_error': maximum,
                            'path': path.name, 'sha256': sha256(path)})
        for name in ('result.rgba', 'sources.rgba', 'cases.bin', 'dissolve.spv', exe.name):
            (directory / name).unlink()
        report = {'schema': SCHEMA, 'dimensions': list(SIZE), 'device_class': device_class, 'device_index': device_index,
                  'device': device, 'cases': reports, 'logical_buffer_bytes': 3 * NBYTES, 'fixture_wall_seconds': elapsed,
                  'compiler': subprocess.check_output([cc, '--version'], text=True, timeout=10).splitlines()[0],
                  'shader_compiler': subprocess.check_output([glslang, '--version'], text=True, timeout=10).splitlines()[0],
                  'production_backend_supported': False, **pins}
        if profile != 'dissolve':
            report['schema'] = f'framerudiments.vulkan-{profile}-qualification.v1'
        write_json(directory / 'qualification.json', report)
        _publish_directory(target, directory)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--device-index', required=True, type=int)
    parser.add_argument('--device-class', required=True, choices=('software', 'hardware'))
    parser.add_argument('--compiler')
    parser.add_argument('--shader-compiler')
    parser.add_argument('--sdk-root')
    parser.add_argument('--profile', choices=PROFILES, default='dissolve')
    print(json.dumps(qualify(**vars(parser.parse_args())), indent=2, sort_keys=True))