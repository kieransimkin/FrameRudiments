"""Explicit offline WebGPU adapter for pinned RGBA8 transitions."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .asset_ipc import asset_job
from .gpu_dissolve_fixture import wire_parameters
from .gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _target_directory
from .io import write_json
from .rgba_transition_m15 import LEGACY_SCHEMA, TransitionRequest, bounded_read, exact_file
from .webgpu_m15 import _browser_result, _browser_runtime, _check_browser_runtime, _validate_runtime_receipt


SCHEMA = LEGACY_SCHEMA
RECEIPT = 'framerudiments.webgpu-transition-receipt.v1'


@asset_job("webgpu-transition")
def render_transition_batch(manifest, output, *, browser, runtime, mode, node=None):
    """Render a finite, pinned transition batch. No implicit CPU or GL fallback."""
    request = TransitionRequest.load(manifest)
    size, cases, a, b = request.size, request.cases, request.a, request.b
    command, pins = _browser_runtime(browser, runtime, mode, node)
    target = _target_directory(output)
    _probe_capture_parent(target.parent)
    with TemporaryDirectory(prefix='.wg-', dir=target.parent) as name:
        staging = Path(name)
        staged = {'a.rgba': a, 'b.rgba': b}
        has_matte = request.matte is not None
        if has_matte:
            staged['matte.rgba'] = request.matte
        for name, data in staged.items():
            (staging / name).write_bytes(data)
        fixture = staging / 'inputs.json'
        write_json(fixture, {'input': 'rgba-files-v1', 'width': size[0], 'height': size[1],
                             'cases': [wire_parameters(case) for case in cases],
                             **({'matte': True} if has_matte else {})})
        result = _browser_result(command, fixture, staging)
        _validate_runtime_receipt(result, mode=mode, expected_bytes=len(a), has_matte=has_matte)
        _check_browser_runtime(pins)
        if not all(exact_file(staging / name, data) for name, data in staged.items()):
            raise ValueError('WebGPU inputs changed during execution')
        expected = {f'frame-{i}.rgba' for i in range(len(cases))}
        if (type(result.get('frame_count')) is not int or result['frame_count'] != len(cases) or
                set(path.name for path in staging.iterdir()) != expected | {'inputs.json', *staged}):
            raise ValueError('WebGPU returned an incomplete or unexpected frame batch')
        rendered = []
        for i in range(len(cases)):
            readback = staging / f'frame-{i}.rgba'
            if readback.is_symlink() or not readback.is_file() or readback.stat().st_size != len(a):
                raise ValueError('WebGPU returned an invalid RGBA8 frame')
            rendered.append(request.save_frame(staging, i, bounded_read(readback, len(a))))
            readback.unlink()
        for name in ('inputs.json', *staged):
            (staging / name).unlink()
        report = {'schema': RECEIPT, **request.evidence(), 'frames': rendered,
                  'adapter': result['adapter'], 'browser': result['browser'], 'node': result['node'], 'mode': mode,
                  'browser_sha256': pins[Path(command[3])], 'worker_sha256': pins[Path(command[1])],
                  'package_lock_sha256': pins[Path(command[2]) / 'package-lock.json'],
                  'logical_buffer_bytes': result['logical_buffer_bytes'], 'cpu_fallback_used': False}
        write_json(staging / 'receipt.json', report)
        request.verify()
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