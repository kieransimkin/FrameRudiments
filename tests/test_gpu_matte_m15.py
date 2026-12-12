"""Shared matte admission, staging and rollback without native dependencies."""
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import vulkan_transition_m15 as vk, webgpu_transition_m15 as wg
from framerudiments.gpu_dissolve_fixture import GPU_PARAMETER_BYTES, wire_parameters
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
    assert wire_parameters(request.cases[0]) == (0, 8, 0, 1, 1, 0, 0, 0) + (0,) * 8
    assert wire_parameters(request.cases[1]) == pytest.approx((.9, 11, .1, -.2, 2.5, 0, 0, 0) + (0,) * 8)
    assert request.evidence()['source_sha256']['matte'] == doc['matte']['sha256']


@pytest.mark.parametrize('damage', ['missing', 'unused', 'pin', 'size', 'traversal', 'channel', 'gamma', 'invert', 'cutoff'])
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
        doc['frames'][1].update({'channel': {'matte_channel': 'red'}, 'gamma': {'mask_gamma': .09},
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


@pytest.mark.parametrize('schema', [SCHEMA, LEGACY_SCHEMA])
@pytest.mark.parametrize(('space', 'code'), [('rgb', 13), ('oklab', 15)])
def test_chroma_fields_are_pinned_and_encoded_per_frame(batch, schema, space, code):
    doc = read_json(batch)
    doc['schema'] = schema
    doc['frames'][0].update(matte_channel='chroma')
    doc['frames'][1].update(matte_channel='chroma', invert=True, key_color='#A1b2C3', key_space=space,
                            tolerance=.2, softness=0)
    doc['frames'][2].update(matte_channel='chroma', key_space='oklab', key_color='#060904', tolerance=0, softness=0)
    write_json(batch, doc)
    request = TransitionRequest.load(batch)
    assert request.cases[0]['key_space'] == 'rgb'
    assert request.cases[1]['key_color'] == '#a1b2c3'
    assert request.cases[1]['key_space'] == space
    assert wire_parameters(request.cases[0]) == (0, 12, 0, 1, 1, .1, 1, .1, 0x00ff00) + (0,) * 7
    assert wire_parameters(request.cases[1]) == (.5, code, 0, .5, 1, .2, 1, 0, 0xa1b2c3) + (0,) * 7
    assert wire_parameters(request.cases[2]) == (1, 14, 0, 0, 1, 0, 1, 0, 0x060904) + (0,) * 7


@pytest.mark.parametrize('fields', [
    {'key_color': 'green'}, {'key_color': '#00ff0080'}, {'key_color': [0, 255, 0]},
    {'key_space': 'hsl'}, {'key_space': []}, {'key_color': '#0f0'}, {'tolerance': -1}, {'softness': True},
    {'softness': 1.01}, {'matte_channel': 'alpha', 'key_color': '#00ff00'},
    {'key_colors': []}, {'key_colors': None}, {'key_colors': '#00ff00'}, {'key_colors': ['green']},
    {'key_colors': ['#00ff00'] * 9}, {'key_color': '#ff00ff', 'key_colors': ['#00ff00'] * 8},
    {'matte_channel': 'luminance', 'key_colors': ['#00ff00']},
])
def test_invalid_chroma_fields_cannot_enter_a_batch(batch, fields):
    doc = read_json(batch)
    doc['frames'][1].update({'matte_channel': 'chroma', **fields})
    write_json(batch, doc)
    with pytest.raises(ValueError):
        TransitionRequest.load(batch)


@pytest.mark.parametrize('prefix', [False, True])
def test_eight_keys_use_both_groups_without_an_implicit_default(batch, prefix):
    colours = ['#AABBCC', '#112233', '#334455', '#556677', '#778899', '#99AABB', '#CCDDEE', '#000000']
    fields = {'key_colors': colours[1:] if prefix else colours}
    if prefix:
        fields['key_color'] = colours[0]
    doc = read_json(batch)
    doc['frames'][1].update(matte_channel='chroma', **fields)
    write_json(batch, doc)
    request = TransitionRequest.load(batch)
    row = request.cases[1]
    assert ('key_color' in row) is prefix
    assert row['key_colors'] == [colour.lower() for colour in fields['key_colors']]
    wire = wire_parameters(row)
    assert wire[6] == 8 and wire[8:] == tuple(int(colour[1:], 16) for colour in colours)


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
                    'logical_buffer_bytes': (4 if damage == 'allocation' else 5) * frame_bytes + GPU_PARAMETER_BYTES,
                    'cleanup': dict.fromkeys(('browser_closed', 'page_closed', 'owned_profile_removed',
                                              'owned_process_closed'), True)}

        monkeypatch.setattr(wg, '_browser_result', run)
        render = wg.render_transition_batch
        options = {'browser': browser, 'runtime': tmp_path, 'mode': 'swiftshader'}
        logical = 5 * frame_bytes + GPU_PARAMETER_BYTES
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