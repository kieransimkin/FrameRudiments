"""Single-connection recording admission, PTS and publication checks."""
import hashlib
import json

from PIL import Image
import pytest

from framerudiments import gstreamer_recording_m15 as recording
from framerudiments.gstreamer_m15_cli import main


OPTIONS = {'rtp_host': '127.0.0.1', 'rtp_port': 5600, 'allow_network': True, 'width': 32, 'height': 24}


@pytest.fixture
def launcher(monkeypatch):
    monkeypatch.setattr(recording, '_launcher', lambda _: 'gst')


def _write_frames(directory, count, *, repeated_pts=False):
    lines = []
    for n in range(count):
        path = directory / f'frame-{n:06d}.png'
        Image.new('RGB', (32, 24), (n % 256, 12, 20)).save(path)
        pts = 40 if repeated_pts else 40 + n * n * 80
        lines.append(f'GstMultiFileSink, filename=(string){path.name}, index=(int){n}, timestamp=(guint64){pts};')
    return '\n'.join(lines)


def test_record_more_than_finite_capture_limit_with_one_pipeline(launcher, tmp_path, monkeypatch):
    target = tmp_path / 'capture'
    calls = []

    def run(command, *, cwd, timeout, max_timeout, log_budget):
        calls.append(command)
        assert command.count('tcpclientsrc') == 1 and 'eos-after=271' in command
        assert timeout == 130 and max_timeout == 600 and log_budget > 512 * 1024
        assert not target.exists()
        return _write_frames(cwd, 270)

    monkeypatch.setattr(recording, '_run', run)
    result = recording.record_rtp_tcp(target, frames=270, timeout=130, **OPTIONS)
    assert len(calls) == 1 and result['connection_count'] == 1 and result['reconnections'] == 0
    assert [f['gst_pts_ns'] for f in result['frames']] == [40 + n * n * 80 for n in range(270)]
    assert result['first_gst_pts_ns'] == 40 and result['last_gst_pts_ns'] == result['frames'][-1]['gst_pts_ns']
    assert result['schema'] == recording.SCHEMA and not result['audio_muxed']
    assert 'nominal_fps' not in result
    text = (target / 'index.json').read_text(encoding='utf-8')
    assert '127.0.0.1' not in text and json.loads(text) == result
    for frame in result['frames']:
        assert hashlib.sha256((target / frame['path']).read_bytes()).hexdigest() == frame['sha256']
    assert sorted(tmp_path.iterdir()) == [target]
    with pytest.raises(ValueError, match='new directory'):
        recording.record_rtp_tcp(target, frames=270, **OPTIONS)
    assert len(calls) == 1


@pytest.mark.parametrize('status,error', [('short', 'ended before'), ('extra', 'timestamp'), ('stale', 'timestamp')])
def test_incomplete_or_invalid_recording_is_never_published(launcher, tmp_path, monkeypatch, status, error):
    count = {'short': 2, 'extra': 4, 'stale': 3}[status]

    def run(_command, *, cwd, **_kwargs):
        return _write_frames(cwd, count, repeated_pts=status == 'stale')

    monkeypatch.setattr(recording, '_run', run)
    with pytest.raises(ValueError, match=error):
        recording.record_rtp_tcp(tmp_path / 'capture', frames=3, **OPTIONS)
    assert not list(tmp_path.iterdir())


def test_deadline_never_reconnects_or_publishes(launcher, tmp_path, monkeypatch):
    calls = []

    def run(command, *, cwd, **_kwargs):
        calls.append(command)
        _write_frames(cwd, 1)
        raise TimeoutError('GStreamer capture deadline exceeded')

    monkeypatch.setattr(recording, '_run', run)
    with pytest.raises(TimeoutError, match='deadline'):
        recording.record_rtp_tcp(tmp_path / 'capture', frames=3, **OPTIONS)
    assert len(calls) == 1 and not list(tmp_path.iterdir())


@pytest.mark.parametrize('invalid', [
    {'allow_network': False}, {'rtp_host': 'test.example'}, {'rtp_port': 0}, {'frames': 2049},
    {'frames': True}, {'timeout': 601}, {'frames': 2048, 'width': 1920, 'height': 1080},
])
def test_recording_admission_refuses_before_native_launch(tmp_path, monkeypatch, invalid):
    monkeypatch.setattr(recording, '_launcher', lambda _: pytest.fail('must not start GStreamer'))
    with pytest.raises(ValueError):
        recording.record_rtp_tcp(tmp_path / 'capture', **(OPTIONS | {'frames': 3} | invalid))
    assert not list(tmp_path.iterdir())


def test_cli_record_uses_separate_profile(launcher, tmp_path, monkeypatch, capsys):
    def run(_command, *, cwd, **_kwargs):
        return _write_frames(cwd, 2)

    monkeypatch.setattr(recording, '_run', run)
    assert main(['record-rtp', '--allow-network', '--rtp-host', '127.0.0.1', '--rtp-port', '5600',
                 '--width', '32', '--height', '24', '--frames', '2', '--output', str(tmp_path / 'capture')]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['connection_count'] == 1 and len(result['frames']) == 2