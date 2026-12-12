"""Native Vulkan qualifier contracts without needing an installed SDK."""
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

from integration import qualify_vulkan_m15 as vk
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
        vk._device_receipt(line, mode)


@pytest.mark.parametrize('bad', [None, 'short', 'pixel', 'changed'])
@pytest.mark.parametrize('profile', ['dissolve', 'wipe'])
def test_publication_requires_all_native_frames_and_matching_identity(tmp_path, monkeypatch, bad, profile):
    monkeypatch.setattr(vk, 'sys', SimpleNamespace(platform='linux', byteorder='little'))
    monkeypatch.setattr(vk, '_executable', lambda _value, default: default)
    monkeypatch.setattr(vk.subprocess, 'check_output', lambda *_a, **_k: 'tool version\n')
    cases = vk.configs(profile)

    def run(command, *, cwd, timeout):
        if '-o' in command:
            Path(command[command.index('-o') + 1]).write_bytes(b'trusted fixture build')
            return ''
        assert command[1:] == ['0', 'software'] and timeout == 20
        a, b = vk.sources()
        assert (cwd / 'sources.rgba').read_bytes() == a.tobytes() + b.tobytes()
        params = list(struct.iter_unpack('<fIf', (cwd / 'cases.bin').read_bytes()))
        assert len(params) == len(cases)
        for (p, d, f), case in zip(params, cases, strict=True):
            assert (p, d, f) == pytest.approx(vk.wire_parameters(case))
        pixels = bytearray(b''.join(vk.render_transition(a, b, case).tobytes() for case in cases))
        if bad == 'short':
            pixels.pop()
        if bad == 'pixel':
            pixels[0] ^= 0xff
        if bad == 'changed':
            Path(command[0]).write_bytes(b'changed native fixture')
        (cwd / 'result.rgba').write_bytes(pixels)
        return 'FR_VULKAN_DEVICE 1 2 4 4194304 2 4096\nSoftware reference\nLoader advisory on stderr\n'

    monkeypatch.setattr(vk, '_run', run)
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