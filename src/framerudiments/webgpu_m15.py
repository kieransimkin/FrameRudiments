"""Opt-in WebGPU qualification, not a production compositor backend."""
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
from time import monotonic, sleep

from PIL import Image

from .effect_graph_transitions import render_transition
from .gpu_dissolve_fixture import GPU_PARAMETER_BYTES, SIZE as _SIZE, configs, wire_parameters
from .gpu_dissolve_fixture import max_difference as _max_difference, sources as _sources
from .gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _target_directory
from .gstreamer_m15 import _executable
from .io import sha256, write_json
from .preview_process_scope import ParentProcessScope, child_enter_scope


SCHEMA = 'framerudiments.webgpu-dissolve-qualification.v1'
_ASSETS = Path(__file__).with_name('visualiser_assets')


def _local_browser(browser):
    path = Path(browser).resolve(strict=True)
    if not path.is_file():
        raise ValueError('An explicit local Chromium binary is required')
    return str(path)


def _worker(channel, command, directory):
    try:
        channel.send((os.getpid(), child_enter_scope()))
        if not channel.poll(10) or channel.recv() is not True:
            return
        # The outer owner contains Node and its non-detached browser descendants.
        process = subprocess.run(command, cwd=directory, capture_output=True, stdin=subprocess.DEVNULL,
                                 text=True, encoding='utf-8', errors='replace')
        if process.returncode:
            channel.send((False, process.stderr[-3000:]))
        elif len(process.stdout) > 80_000:
            channel.send((False, 'WebGPU reply exceeds its byte limit'))
        else:
            channel.send((True, json.loads(process.stdout)))
    except (OSError, RuntimeError, ValueError) as exc:
        channel.send((False, str(exc)))
    finally:
        try:
            # Keep the owned PID until the parent has terminated the whole scope.
            channel.poll(60) and channel.recv()
        except (OSError, EOFError):
            pass
        channel.close()


def _run_browser(command, directory):
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=_worker, args=(child, command, str(directory)))
    scope = None
    try:
        process.start()
        child.close()
        if not parent.poll(10):
            raise TimeoutError('WebGPU worker did not enter an owned scope')
        pid, mode = parent.recv()
        if pid != process.pid:
            raise RuntimeError('Invalid WebGPU worker handshake')
        scope = ParentProcessScope(process, mode=mode)
        parent.send(True)
        if not parent.poll(65):
            raise TimeoutError('WebGPU qualification exceeded its deadline')
        ok, result = parent.recv()
        if not ok:
            raise RuntimeError('WebGPU qualification failed: ' + result)
        return result
    except EOFError as exc:
        raise RuntimeError('WebGPU worker exited before its receipt') from exc
    finally:
        try:
            if scope is not None:
                scope.terminate(timeout_seconds=5)
            elif process.pid is not None:
                process.terminate()  # No browser was admitted without scope ownership.
                process.join(5)
                if process.is_alive():
                    raise RuntimeError('Unauthorised WebGPU worker did not terminate')
        finally:
            parent.close()
            child.close()
            process.close()


def _clean_browser_profile(profile):
    # After scope termination Windows may release Chromium's file locks a
    # little later. Only retry the exact profile owned by this invocation.
    deadline = monotonic() + 8
    while profile.exists():
        try:
            shutil.rmtree(profile)
        except PermissionError:
            if monotonic() >= deadline:
                raise
            sleep(.2)


def _browser_result(command, fixture, work):
    profile = Path(mkdtemp(prefix='.wp-', dir=work.parent))
    try:
        return _run_browser([*command, str(fixture), str(work), str(profile)], work)
    finally:
        _clean_browser_profile(profile)


def _validate_runtime_receipt(result, *, mode, expected_bytes, has_matte=False):
    if not isinstance(result, dict) or not isinstance(result.get('adapter'), dict) or (
            result['adapter'].get('isFallbackAdapter') is not (mode == 'swiftshader')):
        raise ValueError('WebGPU receipt does not identify the requested adapter policy')
    if result.get('cleanup') != {'browser_closed': True, 'page_closed': True,
                                 'owned_profile_removed': True, 'owned_process_closed': True}:
        raise ValueError('WebGPU receipt does not verify browser cleanup')
    if result.get('logical_buffer_bytes') != (4 + int(has_matte)) * expected_bytes + GPU_PARAMETER_BYTES:
        raise ValueError('WebGPU receipt has an invalid resource payload')


def _pixels(result, *, mode, expected_bytes, case_count):
    _validate_runtime_receipt(result, mode=mode, expected_bytes=expected_bytes)
    outputs = result.get('outputs')
    if (not isinstance(outputs, list) or len(outputs) != case_count or
            any(not isinstance(row, list) or len(row) != expected_bytes or
                any(type(v) is not int or not 0 <= v <= 255 for v in row) for row in outputs)):
        raise ValueError('WebGPU receipt has an invalid pixel or resource payload')
    return [bytes(row) for row in outputs]


def _browser_runtime(browser, runtime, mode, node):
    if mode not in {'default', 'swiftshader'}:
        raise ValueError('Explicit WebGPU mode must be default or swiftshader')
    browser = _local_browser(browser)
    node = _executable(node, 'node')
    if not browser or not node:
        raise ValueError('An explicit local Chromium binary and installed Node.js are required')
    runtime = Path(runtime).resolve()
    lock = runtime / 'package-lock.json'
    lock_pin = sha256(_ASSETS / 'package-lock.json')
    if not lock.is_file() or sha256(lock) != lock_pin:
        raise ValueError('Use the existing pinned Butterchurn dependency setup for Puppeteer')
    worker = _ASSETS / 'webgpu-dissolve.mjs'
    pins = {Path(browser): sha256(browser), lock: lock_pin, worker: sha256(worker)}
    return [node, str(worker), str(runtime), browser, mode], pins


def _check_browser_runtime(pins):
    if any(sha256(path) != digest for path, digest in pins.items()):
        raise ValueError('Selected WebGPU runtime changed during execution')


def qualify_dissolve(output, *, browser, runtime, mode, node=None, gl_reference=False, profile='dissolve'):
    """Run a fixed WGSL fixture and compare complete RGBA8 readback with references."""
    if gl_reference and profile == 'zoom':
        raise ValueError('The OpenGL qualifier does not support the geometric zoom profile; use the CPU reference')
    cases = configs(profile)
    command, pins = _browser_runtime(browser, runtime, mode, node)
    target = _target_directory(output)
    _probe_capture_parent(target.parent)
    a, b = _sources()
    cpu = [render_transition(a, b, config).tobytes() for config in cases]
    gl = renderer = None
    if gl_reference:
        from .effect_graph_gpu import GLMatteBackend
        backend = GLMatteBackend(backend='egl')
        try:
            renderer = backend.capabilities.renderer
            gl = [backend.render_transition(a, b, config).tobytes() for config in cases]
        finally:
            backend.close()
    with TemporaryDirectory(prefix='.fr-m15-webgpu-', dir=target.parent) as work:
        directory = Path(work)
        fixture = directory / 'inputs.json'
        fixture.write_text(json.dumps({'a': list(a.tobytes()), 'b': list(b.tobytes()),
                                       'cases': [wire_parameters(case) for case in cases]},
                                      separators=(',', ':'), allow_nan=False), encoding='utf-8')
        result = _browser_result(command, fixture, directory)
        outputs = _pixels(result, mode=mode, expected_bytes=len(cpu[0]), case_count=len(cases))
        _check_browser_runtime(pins)
        reports = []
        for index, (case, actual, reference) in enumerate(zip(cases, outputs, cpu, strict=True)):
            progress = case['progress']
            tolerance = 0 if progress in (0, 1) else 1
            error = _max_difference(actual, reference)
            gl_error = _max_difference(actual, gl[index]) if gl is not None else None
            if error > tolerance or (gl_error is not None and gl_error > tolerance):
                raise RuntimeError(f'WebGPU {profile} parity failed at {progress}: CPU {error}, OpenGL {gl_error}')
            name = f'{profile}-{index}.png'
            Image.frombytes('RGBA', _SIZE, actual).save(directory / name)
            reports.append({**({} if profile == 'dissolve' else case),
                            'progress': progress, 'path': name, 'sha256': sha256(directory / name),
                            'max_cpu_error': error, 'max_opengl_error': gl_error})
        fixture.unlink()
        report = {'schema': SCHEMA, 'mode': mode, 'dimensions': list(_SIZE), 'cases': reports,
                  'adapter': result['adapter'], 'browser': result['browser'], 'browser_sha256': pins[Path(command[3])],
                  'node': result['node'], 'worker_sha256': pins[Path(command[1])],
                  'package_lock_sha256': pins[Path(command[2]) / 'package-lock.json'],
                  'opengl_reference': renderer, 'logical_buffer_bytes': result['logical_buffer_bytes'],
                  'dispatch_readback_ms': result['dispatch_readback_ms'], 'cleanup': result['cleanup'],
                  'production_backend_supported': False, 'physical_gpu_qualified': False}
        if profile != 'dissolve':
            report['schema'] = f'framerudiments.webgpu-{profile}-qualification.v1'
        write_json(directory / 'qualification.json', report)
        _publish_directory(target, directory)
    return report