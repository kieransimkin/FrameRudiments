"""Shared matte admission, staging and rollback without native dependencies."""
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import vulkan_transition_m15 as vk, webgpu_transition_m15 as wg
from framerudiments.gpu_dissolve_fixture import wire_parameters
from framerudiments.io import read_json, sha256, write_json
from framerudiments.rgba_transition_m15 import LEGACY_SCHEMA, SCHEMA, TransitionRequest


@pytest.fixture
def batch(tmp_path):
    doc = {'schema': SCHEMA, 'frames': [dict(transition_style='matte', progress=p) for p in (0, .5, 1)]}
    pixels = ((100, 20, 30, 0), (1, 20, 60, 255), (5, 20, 50, 128))
    for side, pixel in zip(('from', 'to', 'matte'), pixels, strict=True):
        png = tmp_path / f'{side}.png'
        Image.new('RGBA', (7, 5), pixel).save(png)
        doc[side] = {'path': png.name, 'sha256': sha256(png)}
    path = tmp_path / 'batch.json'
    write_json(path, doc)
    return path


@pytest.mark.parametrize('schema', [SCHEMA, LEGACY_SCHEMA])
def test_matte_options_and_wire_cutoff(batch, schema):
    doc = read_json(batch)
    doc['schema'] = schema
    doc['frames'][1].update(matte_channel='luminance', invert=True, threshold=.2, progress=.9, feather=.1,
                            mask_gamma=2.5)
    write_json(batch, doc)
    request = TransitionRequest.load(batch)
    assert request.matte == bytes((5, 20, 50, 128)) * 35
    assert 'mask_gamma' not in request.cases[0]
    assert wire_parameters(request.cases[0]) == (0, 8, 0, 1, 1, 0)
    assert wire_parameters(request.cases[1]) == pytest.approx((.9, 11, .1, -.2, 2.5, 0))
    assert request.evidence()['source_sha256']['matte'] == doc['matte']['sha256']


@pytest.mark.parametrize('damage', ['missing', 'unused', 'pin', 'size', 'traversal', 'chroma', 'gamma', 'invert', 'cutoff'])
def test_invalid_matte_admission(batch, damage):
    doc = read_json(batch)
    if damage == 'missing':
        del doc['matte']
    elif damage == 'unused':
        doc['frames'] = [dict(transition_style='dissolve', progress=.5)]
    elif damage == 'pin':
        doc['matte']['sha256'] = '0' * 64
    elif damage == 'size':
        png = batch.with_name('matte.png')
        Image.new('RGBA', (1, 2)).save(png)
        doc['matte']['sha256'] = sha256(png)
    elif damage == 'traversal':
        doc['matte']['path'] = '../matte.png'
    else:
        doc['frames'][1].update({'chroma': {'matte_channel': 'chroma'}, 'gamma': {'mask_gamma': .09},
                                 'invert': {'invert': 1}, 'cutoff': {'threshold': 1.1}}[damage])
    write_json(batch, doc)
    with pytest.raises(ValueError):
        TransitionRequest.load(batch)


@pytest.mark.parametrize('gamma', [True, None, '1', .0999, 8.0001, -1])
def test_gamma_guardrails(batch, gamma):
    doc = read_json(batch)
    doc['frames'][1]['mask_gamma'] = gamma
    write_json(batch, doc)
    with pytest.raises(ValueError, match='mask_gamma'):
        TransitionRequest.load(batch)


def test_gamma_is_not_accepted_by_other_transition_styles(batch):
    doc = read_json(batch)
    doc['frames'][1] = dict(transition_style='zoom', progress=.5, mask_gamma=2)
    write_json(batch, doc)
    with pytest.raises(ValueError, match='mask_gamma'):
        TransitionRequest.load(batch)


@pytest.mark.parametrize('backend', ['vulkan', 'webgpu'])
@pytest.mark.parametrize('damage', [None, 'original', 'staged', 'allocation'])
def test_matte_stage_and_pin_are_transactional(batch, tmp_path, monkeypatch, backend, damage):
    frame_bytes = 140
    mask = bytes((5, 20, 50, 128)) * 35

    def readback(staging):
        assert (staging / 'matte.rgba').read_bytes() == mask
        if damage == 'original':
            batch.with_name('matte.png').write_bytes(b'replaced')
        if damage == 'staged':
            (staging / 'matte.rgba').write_bytes(b'?' * frame_bytes)
        return (staging / 'a.rgba').read_bytes(), bytes(frame_bytes), (staging / 'b.rgba').read_bytes()

    if backend == 'vulkan':
        monkeypatch.setattr(vk, 'sys', SimpleNamespace(platform='linux', byteorder='little'))
        monkeypatch.setattr(vk, '_executable', lambda _given, default: default)

        def run(command, *, cwd, timeout):
            if command[1:] == ['--version']:
                return 'test tool'
            if '-o' in command:
                if command[0] == 'glslangValidator':
                    assert '-DHAS_MATTE=1' in command
                Path(command[command.index('-o') + 1]).write_bytes(b'fixture')
                return ''
            (cwd / 'result.rgba').write_bytes(b''.join(readback(cwd)))
            return f'FR_VULKAN_DEVICE 1 2 4 4206592 1 {420 if damage == "allocation" else 560}\nmock Vulkan'

        monkeypatch.setattr(vk, '_run', run)
        render = vk.render_transition_batch
        options = {'device_index': 0, 'device_class': 'software'}
        logical = 560
    else:
        browser, worker, lock = [tmp_path / name for name in ('browser', 'worker', 'package-lock.json')]
        pins = dict.fromkeys((browser, worker, lock), 'a' * 64)
        monkeypatch.setattr(wg, '_browser_runtime', lambda *_: (
            ['node', str(worker), str(tmp_path), str(browser), 'swiftshader'], pins))
        monkeypatch.setattr(wg, '_check_browser_runtime', lambda _: None)

        def run(_command, fixture, staging):
            assert read_json(fixture)['matte'] is True
            for i, payload in enumerate(readback(staging)):
                (staging / f'frame-{i}.rgba').write_bytes(payload)
            return {'adapter': {'isFallbackAdapter': True}, 'browser': 'test', 'node': 'test', 'frame_count': 3,
                    'logical_buffer_bytes': (4 if damage == 'allocation' else 5) * frame_bytes + 32,
                    'cleanup': dict.fromkeys(('browser_closed', 'page_closed', 'owned_profile_removed',
                                              'owned_process_closed'), True)}

        monkeypatch.setattr(wg, '_browser_result', run)
        render = wg.render_transition_batch
        options = {'browser': browser, 'runtime': tmp_path, 'mode': 'swiftshader'}
        logical = 732
    target = tmp_path / 'render'
    if damage:
        with pytest.raises((ValueError, RuntimeError), match='inputs changed|allocation|resource payload'):
            render(batch, target, **options)
        assert not target.exists()
    else:
        receipt = render(batch, target, **options)
        assert receipt == read_json(target / 'receipt.json')
        assert receipt['logical_buffer_bytes'] == logical
        assert receipt['source_sha256']['matte'] == sha256(batch.with_name('matte.png'))
        assert sorted(p.name for p in target.iterdir()) == ['frame-0000.png', 'frame-0001.png', 'frame-0002.png',
                                                           'receipt.json']
    assert not list(tmp_path.glob('.vk-*')) and not list(tmp_path.glob('.wg-*'))