"""Render a pinned, offline transition batch on an explicitly selected Vulkan device."""
import argparse
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from .gpu_dissolve_fixture import wire_parameters
from .gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _run, _target_directory
from .gstreamer_m15 import _executable
from .io import sha256, write_json
from .rgba_transition_m15 import MAX_CASES, MAX_OUTPUT, TransitionRequest, bounded_read, exact_file


ASSETS = Path(__file__).with_name('vulkan_assets')
RECEIPT = 'framerudiments.vulkan-transition-receipt.v1'
MAX_ALLOCATION = 3 * 16 * 1024**2


def device_receipt(text, device_class, frame_bytes):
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
    if (kind not in ({4} if device_class == 'software' else {1, 2}) or
            not 3 * frame_bytes <= allocated <= MAX_ALLOCATION or
            not all(0 <= x < 2**32 for x in (vendor, device, api, driver)) or api < 1 << 22):
        raise ValueError('Vulkan device class, API or allocation does not match the plan')
    return {'vendor_id': vendor, 'device_id': device, 'name': name, 'device_type': kind,
            'api_version': f'{(api >> 22) & 127}.{(api >> 12) & 1023}.{api & 4095}',
            'driver_version_raw': driver, 'allocated_buffer_bytes': allocated}


def native_frames(parent, size, a, b, cases, *, device_index, device_class, compiler=None,
                  shader_compiler=None, sdk_root=None):
    """Run the same bounded C/SPIR-V host for authored and qualification inputs."""
    if type(device_index) is not int or not 0 <= device_index < 32 or device_class not in ('software', 'hardware'):
        raise ValueError('Select an explicit Vulkan device index (0–31) and software or hardware class')
    if not sys.platform.startswith('linux') or sys.byteorder != 'little':
        raise ValueError('This native Vulkan adapter requires a little-endian Linux host')
    width, height = size
    frame_bytes = width * height * 4
    count = len(cases)
    expected_bytes = frame_bytes * count
    if (not 1 <= width <= 1920 or not 1 <= height <= 1080 or len(a) != frame_bytes or len(b) != frame_bytes or
            not 1 <= count <= MAX_CASES or expected_bytes > MAX_OUTPUT):
        raise ValueError('Vulkan transition exceeds its image or readback limits')
    cc = _executable(compiler, 'cc')
    glslang = _executable(shader_compiler, 'glslangValidator')
    if cc is None or glslang is None:
        raise ValueError('Install the optional C compiler, Vulkan development headers/loader and glslangValidator')
    extra = []
    if sdk_root is not None:
        sdk_root = Path(sdk_root).resolve(strict=True)
        extra = ['-I', str(sdk_root / 'include'), '-L', str(sdk_root / 'lib')]
    _probe_capture_parent(parent)
    host, shader = ASSETS / 'transition.c', ASSETS / 'transition.comp'
    host_pin, shader_pin = sha256(host), sha256(shader)
    params = b''.join(struct.pack('<fIfff', *wire_parameters(case)) for case in cases)
    with TemporaryDirectory(prefix='.vk-', dir=parent) as work:
        directory = Path(work)
        exe = directory / 'vulkan-transition'
        spirv = directory / 'transition.spv'
        _run([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', *extra, str(host), '-o', str(exe), '-lvulkan'],
             cwd=directory, timeout=30)
        _run([glslang, '-V', '--target-env', 'vulkan1.0', '-o', str(spirv), str(shader)], cwd=directory, timeout=30)
        if (sha256(host), sha256(shader)) != (host_pin, shader_pin):
            raise RuntimeError('Vulkan sources changed during compilation')
        pins = {'host_source_sha256': host_pin, 'shader_source_sha256': shader_pin,
                'spirv_sha256': sha256(spirv), 'compiled_fixture_sha256': sha256(exe)}
        staged = {'a.rgba': a, 'b.rgba': b, 'cases.bin': params}
        for name, data in staged.items():
            (directory / name).write_bytes(data)
        start = monotonic()
        metadata = _run([str(exe), str(device_index), device_class, str(width), str(height)], cwd=directory, timeout=45)
        elapsed = monotonic() - start
        device = device_receipt(metadata, device_class, frame_bytes)
        if (sha256(spirv), sha256(exe)) != (pins['spirv_sha256'], pins['compiled_fixture_sha256']):
            raise RuntimeError('Vulkan program changed during execution')
        if not all(exact_file(directory / name, data) for name, data in staged.items()):
            raise RuntimeError('Vulkan inputs changed during execution')
        raw = directory / 'result.rgba'
        if raw.is_symlink() or not raw.is_file() or raw.stat().st_size != expected_bytes:
            raise RuntimeError('Vulkan returned the wrong number of RGBA8 bytes')
        pixels = bounded_read(raw, expected_bytes)
        if len(pixels) != expected_bytes:
            raise RuntimeError('Vulkan returned the wrong number of RGBA8 bytes')
        compiler_version = _run([cc, '--version'], cwd=directory, timeout=10).strip().splitlines()
        shader_version = _run([glslang, '--version'], cwd=directory, timeout=10).strip().splitlines()
        if not compiler_version or not shader_version:
            raise RuntimeError('Vulkan tool version is unavailable')
        return pixels, {'device_class': device_class, 'device_index': device_index, 'device': device,
                        'logical_buffer_bytes': 3 * frame_bytes, 'fixture_wall_seconds': elapsed,
                        'compiler': compiler_version[0], 'shader_compiler': shader_version[0], **pins}


def render_transition_batch(manifest, output, *, device_index, device_class, compiler=None,
                            shader_compiler=None, sdk_root=None):
    request = TransitionRequest.load(manifest)
    target = _target_directory(output)
    pixels, native = native_frames(target.parent, request.size, request.a, request.b, request.cases,
                                   device_index=device_index, device_class=device_class, compiler=compiler,
                                   shader_compiler=shader_compiler, sdk_root=sdk_root)
    size = len(request.a)
    with TemporaryDirectory(prefix='.vk-publish-', dir=target.parent) as name:
        staging = Path(name)
        frames = [request.save_frame(staging, n, pixels[n * size:(n + 1) * size]) for n in range(len(request.cases))]
        evidence = {'schema': RECEIPT, **request.evidence(), **native, 'frames': frames, 'cpu_fallback_used': False}
        write_json(staging / 'receipt.json', evidence)
        request.verify()
        _publish_directory(target, staging)
    return evidence


def add_device_arguments(parser):
    parser.add_argument('--device-index', required=True, type=int)
    parser.add_argument('--device-class', required=True, choices=('software', 'hardware'))
    parser.add_argument('--compiler')
    parser.add_argument('--shader-compiler')
    parser.add_argument('--sdk-root')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    parser.add_argument('--output', required=True)
    add_device_arguments(parser)
    try:
        print(json.dumps(render_transition_batch(**vars(parser.parse_args(argv))), indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f'FrameRudiments Vulkan: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())