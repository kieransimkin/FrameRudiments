"""Vulkan discovery is bounded and does not select or render on a device."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from framerudiments import vulkan_transition_m15 as adapter
from framerudiments.io import sha256


SOFTWARE_ROW = 'FR_VULKAN_ADAPTER 0 65541 0 4 4206592 1 1\nFR_VULKAN_NAME llvmpipe\n'
SOFTWARE_LIST = 'FR_VULKAN_INVENTORY 1\n' + SOFTWARE_ROW
UUID = '0123456789abcdeffedcba9876543210'


def test_inventory_keeps_ordinals_and_distinguishes_queue_from_class():
    data = 'FR_VULKAN_INVENTORY 4\n' + SOFTWARE_ROW + (
        'FR_VULKAN_ADAPTER 1 100 20 3 4206592 1 1\nFR_VULKAN_NAME Virtual\n'
        'FR_VULKAN_ADAPTER 2 100 30 1 4206592 1 0\nFR_VULKAN_NAME Integrated\n'
        'FR_VULKAN_ADAPTER 3 100 40 2 4206592 1 1\nFR_VULKAN_NAME Discrete\n'
        '\nLoader advisory\n'
    )
    devices = adapter._inventory_rows(data)
    assert [d['device_index'] for d in devices] == [0, 1, 2, 3]
    assert [d['device_class'] for d in devices] == ['software', None, 'hardware', 'hardware']
    assert [d['has_compute_queue'] for d in devices] == [True, True, False, True]
    assert devices[0]['api_version'] == '1.3.0'
    assert devices[3]['driver_version_raw'] == 1
    assert adapter._inventory_rows('FR_VULKAN_INVENTORY 0\n') == []


@pytest.mark.parametrize('text', [
    'Loader advisory',
    'FR_VULKAN_INVENTORY 33\n',
    SOFTWARE_LIST.replace('INVENTORY 1', 'INVENTORY 2'),
    SOFTWARE_LIST + SOFTWARE_ROW,
    SOFTWARE_LIST.replace('ADAPTER 0', 'ADAPTER 1'),
    SOFTWARE_LIST.replace('65541', '4294967296'),
    SOFTWARE_LIST.replace('4206592', '0'),
    SOFTWARE_LIST.replace('4206592 1 1', '4206592 1 2'),
    SOFTWARE_LIST.replace('llvmpipe', 'x' * 256),
    SOFTWARE_LIST.replace('llvmpipe', 'non-ascii-€'),
    SOFTWARE_LIST.replace('FR_VULKAN_NAME ', ''),
])
def test_inventory_rejects_invalid_or_partial_report(text):
    with pytest.raises(ValueError, match='Vulkan'):
        adapter._inventory_rows(text)


@pytest.mark.parametrize('value', [UUID, 'unavailable'])
def test_inventory_uuid_requires_opt_in_and_preserves_index(value):
    assert 'device_uuid' not in adapter._inventory_rows(SOFTWARE_LIST)[0]
    report = SOFTWARE_LIST + f'FR_VULKAN_UUID 0 {value}\n'
    with pytest.raises(ValueError, match='inventory'):
        adapter._inventory_rows(report)
    assert adapter._inventory_rows(report, True)[0]['device_uuid'] == (None if value == 'unavailable' else value)


@pytest.mark.parametrize('row', ['', f'FR_VULKAN_UUID 1 {UUID}\n', f'FR_VULKAN_UUID 0 {UUID.upper()}\n',
                                 'FR_VULKAN_UUID 0 ' + '0' * 32 + '\n'])
def test_inventory_rejects_invalid_uuid_rows(row):
    with pytest.raises(ValueError, match='Vulkan'):
        adapter._inventory_rows(SOFTWARE_LIST + row, True)


@pytest.mark.parametrize('failure', [None, 'changed', 'timeout'])
def test_cli_inventory_only_compiles_host_and_cleans_scratch(tmp_path, monkeypatch, capsys, failure):
    monkeypatch.setattr(adapter, 'sys', SimpleNamespace(platform='linux', byteorder='little', stderr=sys.stderr))
    sdk = tmp_path / 'sdk'
    sdk.mkdir()

    def executable(value, default):
        assert value == 'local-cc' and default == 'cc'
        return 'trusted-cc'

    def run(command, *, cwd, timeout):
        assert cwd.parent == tmp_path and cwd.name.startswith('.vk-list-')
        if command[0] == 'trusted-cc':
            assert timeout == 30 and str(sdk / 'include') in command
            assert str(adapter.ASSETS / 'transition.c') in command
            assert str(sdk / 'lib') in command and command[-1] == '-lvulkan'
            Path(command[-2]).write_bytes(b'native inventory host')
            return ''
        path = cwd / 'vulkan-transition'
        assert command == [str(path), '--list-devices'] and timeout == 15
        assert list(cwd.iterdir()) == [path]
        if failure == 'changed':
            path.write_bytes(b'changed')
        if failure == 'timeout':
            raise TimeoutError('test timeout')
        return SOFTWARE_LIST

    monkeypatch.setattr(adapter, '_executable', executable)
    monkeypatch.setattr(adapter, '_run', run)
    status = adapter.main(['--list-devices', '--work-dir', str(tmp_path), '--compiler', 'local-cc',
                           '--sdk-root', str(sdk)])
    result = capsys.readouterr()
    if failure:
        assert status == 2 and not result.out and failure in result.err
    else:
        report = json.loads(result.out)
        assert status == 0 and not result.err and report['schema'] == adapter.INVENTORY
        assert report['devices'][0]['name'] == 'llvmpipe'
        assert report['host_source_sha256'] == sha256(adapter.ASSETS / 'transition.c')
    assert list(tmp_path.iterdir()) == [sdk]


def test_failed_write_probe_stops_before_compilation(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, 'sys', SimpleNamespace(platform='linux', byteorder='little'))
    monkeypatch.setattr(adapter, '_executable', lambda *_: 'cc')

    def deny(_parent):
        raise PermissionError('rename denied')

    def unexpected(*_args, **_kwargs):
        pytest.fail('must not compile after a failed preflight')

    monkeypatch.setattr(adapter, '_probe_capture_parent', deny)
    monkeypatch.setattr(adapter, '_run', unexpected)
    with pytest.raises(PermissionError, match='rename denied'):
        adapter.list_devices(tmp_path)
    assert not list(tmp_path.iterdir())