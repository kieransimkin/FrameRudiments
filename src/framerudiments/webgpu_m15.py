"""Opt-in WebGPU qualification, not a production compositor backend."""
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image

from .effect_graph_transitions import render_transition
from .gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _target_directory
from .gstreamer_m15 import _executable
from .io import sha256, write_json
from .preview_process_scope import ParentProcessScope, child_enter_scope


SCHEMA = 'framerudiments.webgpu-dissolve-qualification.v1'
_SIZE = (19, 11)
_PROGRESS = (0, .25, .5, .75, 1)
_ASSETS = Path(__file__).with_name('visualiser_assets')


def _local_browser(browser):
    path = Path(browser).resolve(strict=True)
    if not path.is_file():
        raise ValueError('An explicit local Chromium binary is required')
    return str(path)


def _sources():
    width, height = _SIZE
    pixels = [[], []]
    for y in range(height):
        for x in range(width):
            pixels[0].append(((x * 41 + y * 3) % 256, (y * 43 + x) % 256, 239, [0, 64, 192, 255][x % 4]))
            pixels[1].append((18, (x * 29 + y) % 256, (y * 31 + x * 2) % 256, [0, 255, 128, 255][y % 4]))
    images = tuple(Image.new('RGBA', _SIZE) for _ in pixels)
    for image, values in zip(images, pixels, strict=True):
        image.putdata(values)
    return images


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
        if not parent.poll(45):
            raise TimeoutError('WebGPU qualification exceeded its deadline')
        ok, result = parent.recv()
        if not ok:
            raise RuntimeError('WebGPU qualification failed: ' + result)
        return result
    except EOFError as exc:
        raise RuntimeError('WebGPU worker exited before its receipt') from exc
    finally:
        if scope is not None:
            scope.terminate(timeout_seconds=5)
        elif process.pid is not None:
            process.terminate()  # No browser was admitted without scope ownership.
            process.join(5)
            if process.is_alive():
                raise RuntimeError('Unauthorised WebGPU worker did not terminate')
        parent.close()
        child.close()
        process.close()


def _pixels(result, *, mode, expected_bytes):
    if not isinstance(result, dict) or not isinstance(result.get('adapter'), dict) or (
            result['adapter'].get('isFallbackAdapter') is not (mode == 'swiftshader')):
        raise ValueError('WebGPU receipt does not identify the requested adapter policy')
    if result.get('cleanup') != {'browser_closed': True, 'page_closed': True,
                                 'owned_profile_removed': True, 'owned_process_closed': True}:
        raise ValueError('WebGPU receipt does not verify browser cleanup')
    outputs = result.get('outputs')
    if (not isinstance(outputs, list) or len(outputs) != len(_PROGRESS) or
            any(not isinstance(row, list) or len(row) != expected_bytes or
                any(type(v) is not int or not 0 <= v <= 255 for v in row) for row in outputs) or
            result.get('logical_buffer_bytes') != 4 * expected_bytes + 16):
        raise ValueError('WebGPU receipt has an invalid pixel or resource payload')
    return [bytes(row) for row in outputs]


def _max_difference(a, b):
    return max(abs(x - y) for x, y in zip(a, b, strict=True))


def qualify_dissolve(output, *, browser, runtime, mode, node=None, gl_reference=False):
    """Run a fixed WGSL fixture and compare complete RGBA8 readback with references."""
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
    target = _target_directory(output)
    _probe_capture_parent(target.parent)
    a, b = _sources()
    configs = [{'transition_style': 'dissolve', 'progress': p} for p in _PROGRESS]
    cpu = [render_transition(a, b, config).tobytes() for config in configs]
    gl = renderer = None
    if gl_reference:
        from .effect_graph_gpu import GLMatteBackend
        backend = GLMatteBackend(backend='egl')
        try:
            renderer = backend.capabilities.renderer
            gl = [backend.render_transition(a, b, config).tobytes() for config in configs]
        finally:
            backend.close()
    worker = _ASSETS / 'webgpu-dissolve.mjs'
    browser_pin = sha256(browser)
    worker_pin = sha256(worker)
    with TemporaryDirectory(prefix='.fr-m15-webgpu-', dir=target.parent) as work:
        directory = Path(work)
        fixture = directory / 'inputs.json'
        write_json(fixture, {'a': list(a.tobytes()), 'b': list(b.tobytes()), 'progress': list(_PROGRESS)})
        result = _run_browser([node, str(worker), str(runtime), browser, mode, str(fixture), work], directory)
        outputs = _pixels(result, mode=mode, expected_bytes=len(cpu[0]))
        if sha256(browser) != browser_pin or sha256(lock) != lock_pin or sha256(worker) != worker_pin:
            raise ValueError('Selected WebGPU runtime changed during qualification')
        reports = []
        for index, (progress, actual, reference) in enumerate(zip(_PROGRESS, outputs, cpu, strict=True)):
            tolerance = 0 if progress in (0, 1) else 1
            error = _max_difference(actual, reference)
            gl_error = _max_difference(actual, gl[index]) if gl is not None else None
            if error > tolerance or (gl_error is not None and gl_error > tolerance):
                raise RuntimeError(f'WebGPU RGBA8 parity failed at {progress}: CPU {error}, OpenGL {gl_error}')
            name = f'dissolve-{index}.png'
            Image.frombytes('RGBA', _SIZE, actual).save(directory / name)
            reports.append({'progress': progress, 'path': name, 'sha256': sha256(directory / name),
                            'max_cpu_error': error, 'max_opengl_error': gl_error})
        fixture.unlink()
        report = {'schema': SCHEMA, 'mode': mode, 'dimensions': list(_SIZE), 'cases': reports,
                  'adapter': result['adapter'], 'browser': result['browser'], 'browser_sha256': browser_pin,
                  'node': result['node'], 'worker_sha256': worker_pin, 'package_lock_sha256': lock_pin,
                  'opengl_reference': renderer, 'logical_buffer_bytes': result['logical_buffer_bytes'],
                  'dispatch_readback_ms': result['dispatch_readback_ms'], 'cleanup': result['cleanup'],
                  'production_backend_supported': False, 'physical_gpu_qualified': False}
        write_json(directory / 'qualification.json', report)
        _publish_directory(target, directory)
    return report