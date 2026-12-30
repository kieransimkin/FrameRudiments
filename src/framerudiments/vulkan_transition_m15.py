"""Render a pinned, offline transition batch on an explicitly selected Vulkan device."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from .asset_ipc import asset_job
from .gpu_dissolve_fixture import VULKAN_CASE_FORMAT, wire_parameters
from .gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _run, _target_directory
from .gstreamer_m15 import _executable
from .io import sha256, write_json
from .rgba_transition_m15 import MAX_CASES, MAX_OUTPUT, TransitionRequest, bounded_read, exact_file


ASSETS = Path(__file__).with_name('vulkan_assets')
RECEIPT = 'framerudiments.vulkan-transition-receipt.v1'
INVENTORY = 'framerudiments.vulkan-device-inventory.v1'
MAX_BUFFER_ALLOCATION = 16 * 1024**2
MAX_DEVICES = 32
MAX_MEMORY_HEAPS = 16
_MEMORY_REASONS = {'properties2_unavailable', 'extension_query_incomplete', 'extension_not_advertised'}


def _device_class(kind):
    return {1: 'hardware', 2: 'hardware', 4: 'software'}.get(kind)


def _device_info(name, vendor, device, kind, api, driver):
    if not 1 <= len(name) <= 255 or not name.isascii() or not name.isprintable():
        raise ValueError('Invalid Vulkan device name')
    if not all(0 <= x < 2**32 for x in (vendor, device, kind, api, driver)) or api < 1 << 22:
        raise ValueError('Invalid Vulkan device properties or API version')
    return {'vendor_id': vendor, 'device_id': device, 'name': name, 'device_type': kind,
            'api_version': f'{(api >> 22) & 127}.{(api >> 12) & 1023}.{api & 4095}',
            'driver_version_raw': driver}


def device_receipt(text, device_class, frame_bytes, *, buffer_count=3):
    lines = text.splitlines()
    positions = [n for n, line in enumerate(lines) if line.startswith('FR_VULKAN_DEVICE ')]
    if len(positions) != 1 or positions[0] + 1 >= len(lines):
        raise ValueError('Invalid Vulkan device receipt')
    row = positions[0]
    name = lines[row + 1]
    try:
        vendor, device, kind, api, driver, allocated = map(int, lines[row].split()[1:])
    except ValueError as exc:
        raise ValueError('Invalid Vulkan device receipt') from exc
    if (_device_class(kind) != device_class or
            not buffer_count * frame_bytes <= allocated <= buffer_count * MAX_BUFFER_ALLOCATION):
        raise ValueError('Vulkan device class or allocation does not match the plan')
    return {**_device_info(name, vendor, device, kind, api, driver), 'allocated_buffer_bytes': allocated}


def _wire_uints(tokens, length, bits, label):
    if len(tokens) != length or not all(
            1 <= len(token) <= (10 if bits == 32 else 20) and token.isascii() and token.isdecimal()
            for token in tokens):
        raise ValueError(f'Invalid Vulkan {label} fields')
    values = tuple(map(int, tokens))
    if any(value >= 1 << bits for value in values):
        raise ValueError(f'Invalid Vulkan {label} fields')
    return values


def _memory_budget_receipt(text):
    # Ignore other receipt fields and diagnostics, never unknown telemetry rows.
    lines = [line.split(' ') for line in text.splitlines() if line.startswith(('FR_VULKAN_MEMORY', 'FR_VULKAN_HEAP'))]
    if not lines or len(lines[0]) != 3 or lines[0][0] != 'FR_VULKAN_MEMORY':
        raise ValueError('Missing or invalid Vulkan memory budget receipt')
    _, status, value = lines[0]
    report = {'extension': 'VK_EXT_memory_budget', 'sample_point': 'after_batch_readback_before_cleanup', 'heaps': []}
    if status == 'unavailable' and value in _MEMORY_REASONS and len(lines) == 1:
        return {**report, 'status': 'unavailable', 'reason': value}
    if status != 'available':
        raise ValueError('Invalid Vulkan memory budget status')
    count, = _wire_uints([value], 1, 32, 'memory budget')
    if not 1 <= count <= MAX_MEMORY_HEAPS or len(lines) != count + 1:
        raise ValueError('Incomplete or oversized Vulkan memory heap receipt')
    for i, (prefix, *fields) in enumerate(lines[1:]):
        index, size, budget, usage, local = _wire_uints(fields, 5, 64, 'memory heap')
        if prefix != 'FR_VULKAN_HEAP' or index != i or not 0 < budget <= size or local not in (0, 1):
            raise ValueError('Invalid Vulkan memory heap receipt')
        report['heaps'].append({'heap_index': index, 'size_bytes': size, 'budget_bytes': budget,
                                'usage_bytes': usage, 'device_local': bool(local)})
    return {**report, 'status': 'available'}

def _checked_uuid(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{32}', value) or value == '0' * 32:
        raise ValueError('Vulkan device UUID must be 32 lowercase hex digits and not all zero')
    return value


def _uuid_row(line, index):
    fields = line.split(' ')
    if len(fields) != 3 or fields[:2] != ['FR_VULKAN_UUID', str(index)]:
        raise ValueError('Invalid Vulkan device UUID receipt')
    return None if fields[2] == 'unavailable' else _checked_uuid(fields[2])


def _inventory_rows(text, include_device_uuids=False):
    # The supervisor may append loader diagnostics; only the native protocol is data.
    lines = [line for line in text.splitlines() if line.startswith('FR_VULKAN_')]

    def numbers(line, prefix, length):
        kind, _, fields = line.partition(' ')
        if kind != prefix:
            raise ValueError('Invalid Vulkan inventory fields')
        return _wire_uints(fields.split(' '), length, 32, 'inventory')

    if not lines:
        raise ValueError('Missing Vulkan inventory')
    count, = numbers(lines[0], 'FR_VULKAN_INVENTORY', 1)
    row_size = 3 if include_device_uuids else 2
    if count > MAX_DEVICES or len(lines) != 1 + row_size * count:
        raise ValueError('Incomplete or oversized Vulkan inventory')
    devices = []
    for position in range(count):
        row = 1 + row_size * position
        index, vendor, device, kind, api, driver, compute = numbers(lines[row], 'FR_VULKAN_ADAPTER', 7)
        prefix, _, name = lines[row + 1].partition(' ')
        if index != position or compute not in (0, 1) or prefix != 'FR_VULKAN_NAME':
            raise ValueError('Invalid Vulkan inventory row')
        devices.append({'device_index': index, **_device_info(name, vendor, device, kind, api, driver),
                        'device_class': _device_class(kind), 'has_compute_queue': bool(compute)})
        if include_device_uuids:
            devices[-1]['device_uuid'] = _uuid_row(lines[row + 2], index)
    return devices


def _require_linux():
    if not sys.platform.startswith('linux') or sys.byteorder != 'little':
        raise ValueError('This native Vulkan adapter requires a little-endian Linux host')


def _compile_host(directory, cc, sdk_root):
    extra = []
    if sdk_root is not None:
        sdk_root = Path(sdk_root).resolve(strict=True)
        extra = ['-I', str(sdk_root / 'include'), '-L', str(sdk_root / 'lib')]
    host = ASSETS / 'transition.c'
    host_pin = sha256(host)
    exe = directory / 'vulkan-transition'
    _run([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', *extra, str(host), '-o', str(exe), '-lvulkan'],
         cwd=directory, timeout=30)
    return exe, {'host_source_sha256': host_pin, 'compiled_fixture_sha256': sha256(exe)}


def _check_host_source(pins):
    if sha256(ASSETS / 'transition.c') != pins['host_source_sha256']:
        raise RuntimeError('Vulkan host source changed during compilation')


def list_devices(work_dir, *, compiler=None, sdk_root=None, include_device_uuids=False):
    """Enumerate Vulkan physical devices without selecting one or dispatching a shader."""
    if type(include_device_uuids) is not bool:
        raise ValueError('Vulkan include_device_uuids must be a boolean')
    _require_linux()
    cc = _executable(compiler, 'cc')
    if cc is None:
        raise ValueError('Install the optional C compiler and Vulkan development headers/loader')
    parent = Path(work_dir).resolve(strict=True)
    _probe_capture_parent(parent)
    with TemporaryDirectory(prefix='.vk-list-', dir=parent) as work:
        directory = Path(work)
        exe, pins = _compile_host(directory, cc, sdk_root)
        _check_host_source(pins)
        command = [str(exe), '--list-devices']
        if include_device_uuids:
            command.append('--include-device-uuids')
        devices = _inventory_rows(_run(command, cwd=directory, timeout=15), include_device_uuids)
        if sha256(exe) != pins['compiled_fixture_sha256']:
            raise RuntimeError('Vulkan program changed during enumeration')
    return {'schema': INVENTORY, 'devices': devices, **pins}


def native_frames(parent, size, a, b, cases, *, device_index, device_class, compiler=None,
                  shader_compiler=None, sdk_root=None, memory_budget=False, device_uuid=None, matte=None):
    """Run the same bounded C/SPIR-V host for authored and qualification inputs."""
    if type(device_index) is not int or not 0 <= device_index < MAX_DEVICES or device_class not in ('software', 'hardware'):
        raise ValueError('Select an explicit Vulkan device index (0–31) and software or hardware class')
    if type(memory_budget) is not bool:
        raise ValueError('Vulkan memory_budget must be a boolean')
    if device_uuid is not None:
        _checked_uuid(device_uuid)
    _require_linux()
    width, height = size
    frame_bytes = width * height * 4
    count = len(cases)
    expected_bytes = frame_bytes * count
    if (not 1 <= width <= 1920 or not 1 <= height <= 1080 or len(a) != frame_bytes or len(b) != frame_bytes or
            not 1 <= count <= MAX_CASES or expected_bytes > MAX_OUTPUT):
        raise ValueError('Vulkan transition exceeds its image or readback limits')
    if (any(case.get('transition_style') == 'matte' for case in cases) != (matte is not None) or
            (matte is not None and len(matte) != frame_bytes)):
        raise ValueError('Vulkan matte buffer does not match the admitted transition cases')
    buffer_count = 3 + int(matte is not None)
    cc = _executable(compiler, 'cc')
    glslang = _executable(shader_compiler, 'glslangValidator')
    if cc is None or glslang is None:
        raise ValueError('Install the optional C compiler, Vulkan development headers/loader and glslangValidator')
    _probe_capture_parent(parent)
    shader = ASSETS / 'transition.comp'
    shader_pin = sha256(shader)
    params = b''.join(struct.pack(VULKAN_CASE_FORMAT, *wire_parameters(case)) for case in cases)
    with TemporaryDirectory(prefix='.vk-', dir=parent) as work:
        directory = Path(work)
        exe, pins = _compile_host(directory, cc, sdk_root)
        spirv = directory / 'transition.spv'
        defines = ['-DHAS_MATTE=1'] if matte is not None else []
        _run([glslang, '-V', '--target-env', 'vulkan1.0', *defines, '-o', str(spirv), str(shader)],
             cwd=directory, timeout=30)
        _check_host_source(pins)
        if sha256(shader) != shader_pin:
            raise RuntimeError('Vulkan shader source changed during compilation')
        pins.update(shader_source_sha256=shader_pin, spirv_sha256=sha256(spirv))
        staged = {'a.rgba': a, 'b.rgba': b, 'cases.bin': params}
        if matte is not None:
            staged['matte.rgba'] = matte
        for name, data in staged.items():
            (directory / name).write_bytes(data)
        start = monotonic()
        command = [str(exe), str(device_index), device_class, str(width), str(height)]
        if memory_budget:
            command.append('--memory-budget')
        if device_uuid is not None:
            command.extend(('--device-uuid', device_uuid))
        metadata = _run(command, cwd=directory, timeout=45)
        elapsed = monotonic() - start
        device = device_receipt(metadata, device_class, frame_bytes, buffer_count=buffer_count)
        if device_uuid is not None:
            rows = [line for line in metadata.splitlines() if line.startswith('FR_VULKAN_UUID')]
            if len(rows) != 1 or _uuid_row(rows[0], device_index) != device_uuid:
                raise ValueError('Vulkan device UUID receipt does not match the requested UUID')
            device['device_uuid'] = device_uuid
        telemetry = {'memory_budget': _memory_budget_receipt(metadata)} if memory_budget else {}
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
                        'logical_buffer_bytes': buffer_count * frame_bytes, 'fixture_wall_seconds': elapsed,
                        'compiler': compiler_version[0], 'shader_compiler': shader_version[0], **pins, **telemetry}


@asset_job("vulkan-transition")
def render_transition_batch(manifest, output, *, device_index, device_class, compiler=None,
                            shader_compiler=None, sdk_root=None, memory_budget=False, device_uuid=None):
    request = TransitionRequest.load(manifest)
    target = _target_directory(output)
    pixels, native = native_frames(target.parent, request.size, request.a, request.b, request.cases,
                                   device_index=device_index, device_class=device_class, compiler=compiler,
                                   shader_compiler=shader_compiler, sdk_root=sdk_root,
                                   memory_budget=memory_budget, device_uuid=device_uuid, matte=request.matte)
    size = len(request.a)
    with TemporaryDirectory(prefix='.vk-publish-', dir=target.parent) as name:
        staging = Path(name)
        frames = [request.save_frame(staging, n, pixels[n * size:(n + 1) * size]) for n in range(len(request.cases))]
        evidence = {'schema': RECEIPT, **request.evidence(), **native, 'frames': frames, 'cpu_fallback_used': False}
        write_json(staging / 'receipt.json', evidence)
        request.verify()
        _publish_directory(target, staging)
    return evidence


def _add_host_arguments(parser):
    parser.add_argument('--compiler')
    parser.add_argument('--sdk-root')


def add_device_arguments(parser):
    parser.add_argument('--device-index', required=True, type=int)
    parser.add_argument('--device-class', required=True, choices=('software', 'hardware'))
    parser.add_argument('--device-uuid', help='Require this driver-reported device UUID at the selected index')
    parser.add_argument('--shader-compiler')
    parser.add_argument('--memory-budget', action='store_true', help='Record an optional driver memory heap snapshot')
    _add_host_arguments(parser)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == '--list-devices':
        parser = argparse.ArgumentParser(usage='%(prog)s --list-devices --work-dir DIR [options]',
                                         description='List Vulkan devices without rendering.')
        parser.add_argument('--work-dir', required=True, help='Existing directory for disposable compiler files')
        parser.add_argument('--include-device-uuids', action='store_true', help='Include local device identifiers')
        _add_host_arguments(parser)
        action, options = list_devices, parser.parse_args(args[1:])
    else:
        parser = argparse.ArgumentParser(description=__doc__,
                                         epilog='To enumerate devices: %(prog)s --list-devices --work-dir DIR')
        parser.add_argument('manifest')
        parser.add_argument('--output', required=True)
        add_device_arguments(parser)
        action, options = render_transition_batch, parser.parse_args(args)
    try:
        print(json.dumps(action(**vars(options)), indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f'FrameRudiments Vulkan: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())