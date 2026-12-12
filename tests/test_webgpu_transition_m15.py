import json

import pytest
from PIL import Image

from framerudiments import webgpu_transition_m15 as adapter
from framerudiments.gpu_dissolve_fixture import GPU_PARAMETER_BYTES, wire_parameters
from framerudiments.io import read_json, sha256, write_json
from framerudiments.rgba_transition_m15 import SCHEMA, TransitionRequest


@pytest.fixture
def manifest(tmp_path):
    source = {}
    for side, color in [('from', (255, 0, 32, 0)), ('to', (11, 220, 90, 70))]:
        path = tmp_path / f'{side}.png'
        Image.new('RGBA', (23, 15), color).save(path)
        source[side] = {'path': path.name, 'sha256': sha256(path)}
    path = tmp_path / 'transition.json'
    write_json(path, {'schema': adapter.SCHEMA, **source, 'frames': [
        {'transition_style': 'dissolve', 'progress': 0},
        {'transition_style': 'wipe', 'direction': 'up', 'progress': .6, 'feather': .15},
        {'transition_style': 'radial', 'center': [.2, .7], 'progress': 1},
    ]})
    return path


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    browser, worker, lock = [tmp_path / name for name in ('browser', 'worker', 'package-lock.json')]
    pins = dict.fromkeys((browser, worker, lock), 'a' * 64)
    monkeypatch.setattr(adapter, '_browser_runtime', lambda *_: (
        ['node', str(worker), str(tmp_path), str(browser), 'swiftshader'], pins))
    monkeypatch.setattr(adapter, '_check_browser_runtime', lambda _: None)
    return {'browser': 'explicit', 'runtime': 'pinned', 'mode': 'swiftshader'}


def reply(staging, *, damage=None):
    request = read_json(staging / 'inputs.json')
    assert request['input'] == 'rgba-files-v1'
    assert (request['width'], request['height']) == (23, 15)
    a, b = ((staging / f'{side}.rgba').read_bytes() for side in ('a', 'b'))
    for i, payload in enumerate((a, bytes(len(a)), b)):
        if damage == 'endpoint' and i == 0:
            payload = bytes(len(a))
        if damage == 'short' and i == 1:
            payload = payload[:-1]
        if damage != 'missing' or i != 1:
            (staging / f'frame-{i}.rgba').write_bytes(payload)
    return {'adapter': {'isFallbackAdapter': damage != 'wrong-adapter'},
            'browser': 'fixture-browser', 'node': 'fixture-node', 'frame_count': 3,
            'logical_buffer_bytes': 4 * len(a) + GPU_PARAMETER_BYTES, 'cleanup': dict.fromkeys(
                ('browser_closed', 'page_closed', 'owned_profile_removed', 'owned_process_closed'), True)}


def test_render_publishes_rgba_and_pin_receipt_not_scratch(manifest, runtime, tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, '_browser_result', lambda _command, _fixture, staging: reply(staging))
    target = tmp_path / 'result'
    receipt = adapter.render_transition_batch(manifest, target, **runtime)
    assert read_json(target / 'receipt.json') == receipt
    assert receipt['manifest_sha256'] == sha256(manifest) and receipt['cpu_fallback_used'] is False
    assert len(list(target.iterdir())) == 4
    assert all(sha256(target / row['path']) == row['sha256'] for row in receipt['frames'])
    with Image.open(target / 'frame-0000.png') as actual:
        assert actual.mode == 'RGBA' and actual.getpixel((0, 0)) == (255, 0, 32, 0)
    assert str(tmp_path) not in json.dumps(receipt)
    with pytest.raises(ValueError, match='new directory'):
        adapter.render_transition_batch(manifest, target, **runtime)


@pytest.mark.parametrize(('damage', 'problem'), [
    ('endpoint', 'exact endpoint'), ('short', 'invalid RGBA8'), ('missing', 'incomplete'),
    ('wrong-adapter', 'adapter policy'), ('source', 'inputs changed'),
])
def test_failed_readback_leaves_no_partial_output(manifest, runtime, tmp_path, monkeypatch, damage, problem):
    def run(_command, _fixture, staging):
        if damage == 'source':
            (tmp_path / 'from.png').write_bytes(b'different source')
        return reply(staging, damage=damage)

    monkeypatch.setattr(adapter, '_browser_result', run)
    target = tmp_path / 'result'
    with pytest.raises(ValueError, match=problem):
        adapter.render_transition_batch(manifest, target, **runtime)
    assert not target.exists() and not list(tmp_path.glob('.wg-*'))


@pytest.mark.parametrize('damage', ['pin', 'traversal', 'style', 'bool', 'many', 'extra', 'dimensions'])
def test_invalid_request_never_launches_browser(manifest, runtime, tmp_path, monkeypatch, damage):
    data = read_json(manifest)
    if damage == 'pin':
        data['from']['sha256'] = '0' * 64
    elif damage == 'traversal':
        data['from']['path'] = '../outside.png'
    elif damage == 'style':
        data['frames'][0]['transition_style'] = 'spectral'
    elif damage == 'bool':
        data['frames'][0]['progress'] = True
    elif damage == 'many':
        data['frames'] *= 6
    elif damage == 'extra':
        data['frames'][0]['shader'] = 'third-party.wgsl'
    else:
        source = tmp_path / 'from.png'
        Image.new('RGBA', (24, 16)).save(source)
        data['from']['sha256'] = sha256(source)
    write_json(manifest, data)
    def unexpected(*_):
        pytest.fail('WebGPU browser launched before manifest admission')
    monkeypatch.setattr(adapter, '_browser_result', unexpected)
    with pytest.raises(ValueError):
        adapter.render_transition_batch(manifest, tmp_path / 'result', **runtime)


@pytest.mark.parametrize('schema', [SCHEMA, adapter.SCHEMA])
def test_shared_zoom_parameters_have_bounded_defaults(manifest, schema):
    raw = read_json(manifest)
    raw['schema'] = schema
    raw['frames'] = [{'transition_style': 'zoom', 'progress': .5},
                     {'transition_style': 'zoom', 'progress': .37, 'center': [0, 1],
                      'direction': 'up', 'feather': .4, 'strength': 1, 'zoom': 4}]
    write_json(manifest, raw)
    a, b = TransitionRequest.load(manifest).cases
    assert a['strength'] == .75 and a['zoom'] == 1.0
    assert wire_parameters(a) == (.5, 6, 0, .5, .5, .75, 0, 0) + (0,) * 8
    assert wire_parameters(b) == (.37, 7, .4, 0, 1, 4, 0, 0) + (0,) * 8


@pytest.mark.parametrize('extra', [{'strength': -1}, {'strength': True}, {'zoom': 4.1},
                                  {'center': [2, 0]}, {'direction': 'in'}, {'amplitude': 1}])
def test_out_of_contract_zoom_never_launches_browser(manifest, tmp_path, runtime, monkeypatch, extra):
    raw = read_json(manifest)
    raw['frames'] = [{'transition_style': 'zoom', 'progress': .4, **extra}]
    write_json(manifest, raw)
    monkeypatch.setattr(adapter, '_browser_result', lambda *_: pytest.fail('Browser launched before zoom admission'))
    with pytest.raises(ValueError):
        adapter.render_transition_batch(manifest, tmp_path / 'result', **runtime)