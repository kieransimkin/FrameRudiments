"""Local qualification bounds without requiring a browser or GPU device."""
from pathlib import Path

import pytest

from framerudiments import webgpu_m15 as webgpu
from framerudiments.io import read_json, sha256


@pytest.fixture
def local(tmp_path):
    browser = tmp_path / 'browser'
    node = tmp_path / 'node'
    runtime = tmp_path / 'runtime'
    runtime.mkdir()
    browser.write_bytes(b'test browser binary')
    node.write_bytes(b'test node binary')
    (runtime / 'package-lock.json').write_bytes((webgpu._ASSETS / 'package-lock.json').read_bytes())
    return {'browser': browser, 'node': node, 'runtime': runtime, 'mode': 'swiftshader'}


def _reply(*, damage=None):
    images = webgpu._sources()
    output = [list(webgpu.render_transition(*images, {'progress': p}).tobytes()) for p in webgpu._PROGRESS]
    if damage:
        damage(output)
    return {'adapter': {'isFallbackAdapter': True}, 'browser': 'fixture-browser', 'node': 'fixture-node',
            'outputs': output, 'logical_buffer_bytes': 3360, 'dispatch_readback_ms': 1,
            'cleanup': dict.fromkeys(('browser_closed', 'page_closed', 'owned_profile_removed',
                                      'owned_process_closed'), True)}


def test_receipt_pins_native_outputs_and_omits_local_paths(tmp_path, local, monkeypatch):
    target = tmp_path / 'proof'

    def run(command, work):
        fixture = read_json(Path(command[-2]))
        assert len(fixture['a']) == len(fixture['b']) == 836 and fixture['progress'] == [0, .25, .5, .75, 1]
        assert not target.exists() and work.parent == tmp_path
        return _reply()

    monkeypatch.setattr(webgpu, '_run_browser', run)
    report = webgpu.qualify_dissolve(target, **local)
    assert report['browser_sha256'] == sha256(local['browser'])
    assert report['worker_sha256'] == sha256(webgpu._ASSETS / 'webgpu-dissolve.mjs')
    assert report['opengl_reference'] is None and report['production_backend_supported'] is False
    assert all(row['sha256'] == sha256(target / row['path']) for row in report['cases'])
    assert read_json(target / 'qualification.json') == report
    assert str(tmp_path) not in (target / 'qualification.json').read_text()
    assert len(list(target.iterdir())) == 6


@pytest.mark.parametrize('damage,diagnostic', [
    ('fallback', 'adapter policy'), ('cleanup', 'browser cleanup'), ('short', 'resource payload'),
    ('resource', 'resource payload'), ('byte', 'resource payload'), ('endpoint', 'parity failed at 0'),
    ('midpoint', 'parity failed at 0.5'),
])
def test_bad_device_or_pixel_result_is_not_published(tmp_path, local, monkeypatch, damage, diagnostic):
    reply = _reply()
    if damage == 'fallback':
        reply['adapter']['isFallbackAdapter'] = False
    elif damage == 'cleanup':
        reply['cleanup']['owned_process_closed'] = False
    elif damage == 'short':
        reply['outputs'].pop()
    elif damage == 'resource':
        reply['logical_buffer_bytes'] += 1
    elif damage == 'byte':
        reply['outputs'][0][0] = False
    elif damage == 'endpoint':
        reply['outputs'][0][0] = 1
    else:
        reply['outputs'][2][0] = 255
    monkeypatch.setattr(webgpu, '_run_browser', lambda *_: reply)
    with pytest.raises((ValueError, RuntimeError), match=diagnostic):
        webgpu.qualify_dissolve(tmp_path / 'proof', **local)
    assert not (tmp_path / 'proof').exists() and not list(tmp_path.glob('.fr-m15-*'))


def test_runtime_pin_precedes_browser_launch(tmp_path, local, monkeypatch):
    (local['runtime'] / 'package-lock.json').write_text('{}')
    monkeypatch.setattr(webgpu, '_run_browser', lambda *_: pytest.fail('must not start the browser'))
    with pytest.raises(ValueError, match='pinned Butterchurn'):
        webgpu.qualify_dissolve(tmp_path / 'proof', **local)