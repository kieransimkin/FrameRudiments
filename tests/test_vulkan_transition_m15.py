from pathlib import Path

from PIL import Image
import pytest

from framerudiments import vulkan_transition_m15 as adapter
from framerudiments.io import read_json, sha256, write_json
from framerudiments.rgba_transition_m15 import LEGACY_SCHEMA, SCHEMA


@pytest.fixture(params=[SCHEMA, LEGACY_SCHEMA], ids=['shared-manifest', 'webgpu-manifest'])
def request_file(tmp_path, request):
    contents = {'schema': request.param, 'frames': [
        {'transition_style': 'dissolve', 'progress': 0},
        {'transition_style': 'radial', 'progress': .42, 'center': [.2, .7]},
        {'transition_style': 'wipe', 'progress': 1},
    ]}
    for side, color in [('from', (255, 30, 40, 0)), ('to', (200, 10, 15, 255))]:
        image = tmp_path / f'{side}.png'
        Image.new('RGBA', (71, 19), color).save(image)
        contents[side] = {'path': image.name, 'sha256': sha256(image)}
    path = tmp_path / 'request.json'
    write_json(path, contents)
    return path


def test_same_manifest_renders_ordered_rgba_pngs(request_file, tmp_path, monkeypatch):
    def native(parent, size, a, b, cases, **options):
        assert parent == tmp_path and size == (71, 19)
        assert options['device_index'] == 3 and options['device_class'] == 'hardware'
        assert [c['transition_style'] for c in cases] == ['dissolve', 'radial', 'wipe']
        assert cases[1]['center'] == [.2, .7] and cases[2]['direction'] == 'right'
        return a + bytes(len(a)) + b, {'device_index': 3, 'device': {'name': 'native test'}}

    monkeypatch.setattr(adapter, 'native_frames', native)
    output = tmp_path / 'render'
    report = adapter.render_transition_batch(request_file, output, device_index=3, device_class='hardware')
    assert read_json(output / 'receipt.json') == report
    assert report['manifest_sha256'] == sha256(request_file) and not report['cpu_fallback_used']
    assert report['source_sha256']['from'] == sha256(tmp_path / 'from.png')
    assert [row['index'] for row in report['frames']] == [0, 1, 2]
    assert len(list(output.iterdir())) == 4
    assert all(sha256(output / row['path']) == row['sha256'] for row in report['frames'])
    with Image.open(output / 'frame-0000.png') as first:
        assert first.getpixel((0, 0)) == (255, 30, 40, 0)
    with pytest.raises(ValueError, match='new directory'):
        adapter.render_transition_batch(request_file, output, device_index=3, device_class='hardware')


@pytest.mark.parametrize(('damage', 'diagnostic'), [('endpoint', 'exact endpoint'), ('source', 'inputs changed')])
def test_changed_inputs_and_endpoints_never_publish(request_file, tmp_path, monkeypatch, damage, diagnostic):
    def native(_parent, _size, a, b, _cases, **_options):
        if damage == 'source':
            (tmp_path / 'from.png').write_bytes(b'different')
        return (b if damage == 'endpoint' else a) + a + b, {}

    monkeypatch.setattr(adapter, 'native_frames', native)
    output = tmp_path / 'render'
    with pytest.raises(ValueError, match=diagnostic):
        adapter.render_transition_batch(request_file, output, device_index=0, device_class='software')
    assert not output.exists() and not list(tmp_path.glob('.vk-*'))


def test_cli_requires_device_and_reports_bad_pin(request_file, tmp_path, monkeypatch, capsys):
    doc = read_json(request_file)
    doc['to']['sha256'] = '0' * 64
    write_json(request_file, doc)

    def unexpected(*_a, **_kw):
        pytest.fail('native renderer must not run without admitted inputs')

    monkeypatch.setattr(adapter, 'native_frames', unexpected)
    args = [str(request_file), '--output', str(tmp_path / 'render'), '--device-index', '0']
    with pytest.raises(SystemExit) as missing:
        adapter.main(args)
    assert missing.value.code == 2
    assert adapter.main([*args, '--device-class', 'software']) == 2
    assert 'source SHA-256 differs' in capsys.readouterr().err
    assert not (tmp_path / 'render').exists()


def test_device_and_readback_bounds_precede_compiler(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter, 'sys', type('Linux', (), {'platform': 'linux', 'byteorder': 'little'}))

    def unexpected(*_a, **_kw):
        pytest.fail('must not discover the compiler for an out-of-budget job')

    monkeypatch.setattr(adapter, '_executable', unexpected)
    for device in (True, -1, 32):
        with pytest.raises(ValueError, match='explicit Vulkan device'):
            adapter.native_frames(Path(tmp_path), (1, 1), b'', b'', (), device_index=device, device_class='software')
    with pytest.raises(ValueError, match='readback limits'):
        adapter.native_frames(tmp_path, (1920, 1080), bytes(1920*1080*4), bytes(1920*1080*4), [{}] * 5,
                              device_index=0, device_class='software')