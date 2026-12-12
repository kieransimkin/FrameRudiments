"""Local qualification bounds without requiring a browser or GPU device."""
from pathlib import Path

import pytest

from framerudiments import webgpu_m15 as webgpu
from framerudiments.gpu_dissolve_fixture import GPU_PARAMETER_BYTES, PROFILES, SIZE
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


def _reply(*, damage=None, profile='dissolve'):
    images = webgpu._sources()
    output = [list(webgpu.render_transition(*images, case).tobytes()) for case in webgpu.configs(profile)]
    if damage:
        damage(output)
    return {'adapter': {'isFallbackAdapter': True}, 'browser': 'fixture-browser', 'node': 'fixture-node',
            'outputs': output, 'logical_buffer_bytes': 4 * len(output[0]) + GPU_PARAMETER_BYTES,
            'dispatch_readback_ms': 1,
            'cleanup': dict.fromkeys(('browser_closed', 'page_closed', 'owned_profile_removed',
                                      'owned_process_closed'), True)}


@pytest.mark.parametrize('profile', PROFILES)
def test_receipt_pins_native_outputs_and_omits_local_paths(tmp_path, local, monkeypatch, profile):
    target = tmp_path / 'proof'
    cases = webgpu.configs(profile)

    def run(command, work):
        path = Path(command[-3])
        assert path.stat().st_size <= 16000
        fixture = read_json(path)
        assert len(fixture['a']) == len(fixture['b']) == SIZE[0] * SIZE[1] * 4
        assert fixture['cases'] == [list(webgpu.wire_parameters(case)) for case in cases]
        assert not target.exists() and work.parent == tmp_path
        return _reply(profile=profile)

    monkeypatch.setattr(webgpu, '_run_browser', run)
    report = webgpu.qualify_dissolve(target, **local, profile=profile)
    assert report['browser_sha256'] == sha256(local['browser'])
    assert report['worker_sha256'] == sha256(webgpu._ASSETS / 'webgpu-dissolve.mjs')
    assert report['opengl_reference'] is None and report['production_backend_supported'] is False
    assert all(row['sha256'] == sha256(target / row['path']) for row in report['cases'])
    assert read_json(target / 'qualification.json') == report
    assert str(tmp_path) not in (target / 'qualification.json').read_text()
    assert len(list(target.iterdir())) == len(cases) + 1
    if profile == 'wipe':
        assert {row['direction'] for row in report['cases']} == {'right', 'left', 'down', 'up'}
        assert {row['feather'] for row in report['cases'][1:-1]} == {0, .23}
    if profile == 'radial':
        assert {tuple(row['center']) for row in report['cases']} == {(.5, .5), (.27, .72), (0, 1), (1, 0)}
        assert report['schema'] == 'framerudiments.webgpu-radial-qualification.v1'


def test_wrong_wipe_direction_fails_instead_of_publishing(tmp_path, local, monkeypatch):
    reply = _reply(profile='wipe')
    reply['outputs'][1], reply['outputs'][2] = reply['outputs'][2], reply['outputs'][1]
    monkeypatch.setattr(webgpu, '_run_browser', lambda *_: reply)
    with pytest.raises(RuntimeError, match='parity failed'):
        webgpu.qualify_dissolve(tmp_path / 'proof', **local, profile='wipe')
    assert not (tmp_path / 'proof').exists()


def test_radial_rejects_a_plausible_but_wrong_center(tmp_path, local, monkeypatch):
    reply = _reply(profile='radial')
    case = webgpu.configs('radial')[4]
    a, b = webgpu._sources()
    reply['outputs'][4] = list(webgpu.render_transition(a, b, case | {'center': [.5, .5]}).tobytes())
    monkeypatch.setattr(webgpu, '_run_browser', lambda *_: reply)
    with pytest.raises(RuntimeError, match='radial parity failed'):
        webgpu.qualify_dissolve(tmp_path / 'proof', **local, profile='radial')
    assert not (tmp_path / 'proof').exists()


def test_wrong_zoom_sampling_cannot_pass_as_radial(tmp_path, local, monkeypatch):
    reply = _reply(profile='zoom')
    wrong = webgpu.configs('zoom')[2] | {'transition_style': 'radial'}
    reply['outputs'][2] = list(webgpu.render_transition(*webgpu._sources(), wrong).tobytes())
    monkeypatch.setattr(webgpu, '_run_browser', lambda *_: reply)
    with pytest.raises(RuntimeError, match='zoom parity failed'):
        webgpu.qualify_dissolve(tmp_path / 'proof', **local, profile='zoom')
    assert not (tmp_path / 'proof').exists()


def test_zoom_gl_reference_is_refused(tmp_path, local):
    with pytest.raises(ValueError, match='OpenGL qualifier does not support'):
        webgpu.qualify_dissolve(tmp_path / 'proof', **local, profile='zoom', gl_reference=True)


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


def test_process_failure_removes_only_the_owned_browser_profile(tmp_path, monkeypatch):
    work = tmp_path / 'work'
    work.mkdir()
    unrelated = tmp_path / 'unrelated'
    unrelated.mkdir()

    def fail(command, directory):
        assert directory == work
        profile = Path(command[-1])
        assert profile.parent == tmp_path and profile.name.startswith('.wp-')
        (profile / 'browser-state').write_bytes(b'owned')
        raise TimeoutError('fixture timeout')

    monkeypatch.setattr(webgpu, '_run_browser', fail)
    with pytest.raises(TimeoutError, match='fixture timeout'):
        webgpu._browser_result(['browser'], work / 'input.json', work)
    assert work.is_dir() and unrelated.is_dir() and not list(tmp_path.glob('.wp-*'))