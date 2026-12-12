"""Exercise optional driver telemetry without a Vulkan SDK or device."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import vulkan_transition_m15 as adapter
from framerudiments.io import sha256, write_json
from framerudiments.rgba_transition_m15 import SCHEMA


AVAILABLE = (
    'FR_VULKAN_MEMORY available 2\n'
    'FR_VULKAN_HEAP 0 8589934592 4294967296 6442450944 1\n'
    'FR_VULKAN_HEAP 1 17179869184 8589934592 0 0\n'
)
UUID = '0123456789abcdeffedcba9876543210'


def test_driver_estimate_can_exceed_budget_without_changing_its_value():
    report = adapter._memory_budget_receipt(AVAILABLE + 'Loader advisory\n')
    assert report == {'status': 'available', 'extension': 'VK_EXT_memory_budget',
                      'sample_point': 'after_batch_readback_before_cleanup', 'heaps': [
                          {'heap_index': 0, 'size_bytes': 8589934592, 'budget_bytes': 4294967296,
                           'usage_bytes': 6442450944, 'device_local': True},
                          {'heap_index': 1, 'size_bytes': 17179869184, 'budget_bytes': 8589934592,
                           'usage_bytes': 0, 'device_local': False},
                      ]}


@pytest.mark.parametrize('reason', sorted(adapter._MEMORY_REASONS))
def test_unsupported_driver_telemetry_never_invents_numbers(reason):
    report = adapter._memory_budget_receipt(f'FR_VULKAN_MEMORY unavailable {reason}\n')
    assert report['status'] == 'unavailable' and report['reason'] == reason and report['heaps'] == []


@pytest.mark.parametrize('data', [
    '', 'FR_VULKAN_MEMORY available 0', 'FR_VULKAN_MEMORY available 17',
    'FR_VULKAN_MEMORY unavailable made_up',
    'FR_VULKAN_MEMORY unavailable extension_not_advertised\nFR_VULKAN_HEAP 0 1 1 0 1',
    AVAILABLE + AVAILABLE,
    AVAILABLE.replace('available 2', 'available 3'),
    AVAILABLE.replace('HEAP 1', 'HEAP 0'),
    AVAILABLE.replace('8589934592 4294967296', '8589934592 0'),
    AVAILABLE.replace('8589934592 4294967296', '8589934592 9589934592'),
    AVAILABLE.replace('6442450944', '18446744073709551616'),
    AVAILABLE.replace('6442450944 1', '6442450944 2'),
])
def test_malformed_telemetry_fails_closed(data):
    with pytest.raises(ValueError, match='Vulkan memory'):
        adapter._memory_budget_receipt(data)


@pytest.mark.parametrize('mode', ['off', 'available', 'unavailable', 'incomplete'])
@pytest.mark.parametrize('identity', ['off', 'match', 'mismatch', 'missing', 'duplicate', 'malformed'])
def test_opt_in_reports_preserve_native_render_and_receipt_contract(tmp_path, monkeypatch, capsys, mode, identity):
    monkeypatch.setattr(adapter, 'sys', SimpleNamespace(platform='linux', byteorder='little', stderr=sys.stderr))
    monkeypatch.setattr(adapter, '_executable', lambda _value, default: default)
    target = tmp_path / 'render'
    manifest = {'schema': SCHEMA, 'frames': [{'transition_style': 'dissolve', 'progress': p} for p in (0, 1)]}
    for side, rgba in [('from', (11, 22, 33, 0)), ('to', (44, 55, 66, 255))]:
        png = tmp_path / f'{side}.png'
        Image.new('RGBA', (7, 5), rgba).save(png)
        manifest[side] = {'path': png.name, 'sha256': sha256(png)}
    path = tmp_path / 'input.json'
    write_json(path, manifest)
    native_modes = {'off': '', 'available': AVAILABLE,
                    'unavailable': 'FR_VULKAN_MEMORY unavailable extension_not_advertised\n',
                    'incomplete': 'FR_VULKAN_MEMORY available 2\nFR_VULKAN_HEAP 0 100 90 30 1\n'}
    row = f'FR_VULKAN_UUID 0 {UUID}\n'
    identity_rows = {'off': '', 'match': row, 'mismatch': f'FR_VULKAN_UUID 0 {"1" * 32}\n',
                     'missing': '', 'duplicate': row * 2, 'malformed': ''}
    pin_args = [] if identity == 'off' else ['--device-uuid', UUID if identity != 'malformed' else '0' * 32]
    budget_args = [] if mode == 'off' else ['--memory-budget']

    def run(command, *, cwd, timeout):
        assert identity != 'malformed', 'malformed pin must fail before running tools'
        if command[1:] == ['--version']:
            return 'tool version\n'
        if '-o' in command:
            Path(command[command.index('-o') + 1]).write_bytes(b'fixture')
            return ''
        assert timeout == 45
        assert command[1:] == ['0', 'software', '7', '5'] + budget_args + pin_args
        (cwd / 'result.rgba').write_bytes((cwd / 'a.rgba').read_bytes() + (cwd / 'b.rgba').read_bytes())
        return 'FR_VULKAN_DEVICE 1 2 4 4206592 7 1024\nMock Vulkan\n' + identity_rows[identity] + native_modes[mode]

    monkeypatch.setattr(adapter, '_run', run)
    options = [str(path), '--output', str(target), '--device-index', '0', '--device-class', 'software']
    status = adapter.main(options + budget_args + pin_args)
    result = capsys.readouterr()
    assert not list(tmp_path.glob('.vk-*'))
    if identity not in ('off', 'match') or mode == 'incomplete':
        assert status == 2 and not target.exists() and not result.out
        assert ('Vulkan device UUID' if identity not in ('off', 'match') else 'Vulkan memory heap') in result.err
        return
    assert status == 0 and not result.err
    receipt = json.loads((target / 'receipt.json').read_bytes())
    assert receipt == json.loads(result.out)
    assert receipt['logical_buffer_bytes'] == 420 and receipt['device']['allocated_buffer_bytes'] == 1024
    assert receipt['device'].get('device_uuid') == (UUID if identity == 'match' else None)
    assert all(sha256(target / row['path']) == row['sha256'] for row in receipt['frames'])
    if mode == 'off':
        assert 'memory_budget' not in receipt
    else:
        assert receipt['memory_budget']['status'] == mode