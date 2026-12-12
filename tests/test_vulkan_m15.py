"""Native Vulkan qualifier contracts without needing an installed SDK."""
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

from integration import qualify_vulkan_m15 as vk
from framerudiments import vulkan_transition_m15 as native
from framerudiments.gpu_dissolve_fixture import VULKAN_CASE_FORMAT, wire_parameters
from framerudiments.io import read_json, sha256


@pytest.mark.parametrize(('line', 'mode'), [
    ('FR_VULKAN_DEVICE 1 2 4 4194304 2 4096\nSoftware', 'hardware'),
    ('FR_VULKAN_DEVICE 1 2 2 4194304 2 4096\nHardware', 'software'),
    ('FR_VULKAN_DEVICE 1 2 4 4194304 2 44\nSoftware', 'software'),
    ('FR_VULKAN_DEVICE 1 2 4 -1 2 4096\nSoftware', 'software'),
    ('FR_VULKAN_DEVICE 1 2 4 4194304 2 4096\nSoftware\nFR_VULKAN_DEVICE 1 2 4 4194304 2 4096', 'software'),
])
def test_receipt_rejects_wrong_device_or_resources(line, mode):
    with pytest.raises(ValueError, match='Vulkan device'):
        native.device_receipt(line, mode, 836)


@pytest.mark.parametrize('bad', [None, 'short', 'pixel', 'changed'])
@pytest.mark.parametrize('profile', vk.PROFILES)
def test_publication_requires_all_native_frames_and_matching_identity(tmp_path, monkeypatch, bad, profile):
    monkeypatch.setattr(native, 'sys', SimpleNamespace(platform='linux', byteorder='little'))
    monkeypatch.setattr(native, '_executable', lambda _value, default: default)
    cases = vk.configs(profile)

    def run(command, *, cwd, timeout):
        if command[1:] == ['--version']:
            return 'tool version\n'
        if '-o' in command:
            Path(command[command.index('-o') + 1]).write_bytes(b'trusted fixture build')
            return ''
        assert command[1:] == ['0', 'software', '19', '11'] and timeout == 45
        a, b = vk.sources()
        assert (cwd / 'a.rgba').read_bytes() == a.tobytes()
        assert (cwd / 'b.rgba').read_bytes() == b.tobytes()
        params = list(struct.iter_unpack(VULKAN_CASE_FORMAT, (cwd / 'cases.bin').read_bytes()))
        assert len(params) == len(cases)
        for values, case in zip(params, cases, strict=True):
            assert values == pytest.approx(wire_parameters(case))
        pixels = bytearray(b''.join(vk.render_transition(a, b, case).tobytes() for case in cases))
        if bad == 'short':
            pixels.pop()
        if bad == 'pixel':
            pixels[0] ^= 0xff
        if bad == 'changed':
            Path(command[0]).write_bytes(b'changed native fixture')
        (cwd / 'result.rgba').write_bytes(pixels)
        return 'FR_VULKAN_DEVICE 1 2 4 4194304 2 4096\nSoftware reference\nLoader advisory on stderr\n'

    monkeypatch.setattr(native, '_run', run)
    target = tmp_path / 'proof'
    if bad:
        with pytest.raises(RuntimeError, match={'short': 'RGBA8 bytes', 'pixel': 'parity', 'changed': 'changed'}[bad]):
            vk.qualify(target, device_index=0, device_class='software', profile=profile)
        assert not list(tmp_path.iterdir())
    else:
        report = vk.qualify(target, device_index=0, device_class='software', profile=profile)
        assert report == read_json(target / 'qualification.json')
        assert report['device']['allocated_buffer_bytes'] == 4096 and report['logical_buffer_bytes'] == 2508
        assert len(list(target.iterdir())) == len(cases) + 1
        assert all(row['sha256'] == sha256(target / row['path']) for row in report['cases'])