"""RTP/TCP session contracts without requiring a native transport installation."""
import json
from pathlib import Path

from PIL import Image
import pytest

from framerudiments import gstreamer_session_m15 as session
from framerudiments.gstreamer_ingest_m15 import LIVE_SCHEMA
from framerudiments.gstreamer_m15_cli import main
from framerudiments.io import sha256, write_json


OPTIONS = dict(rtp_host='127.0.0.1', rtp_port=5600, allow_network=True, width=32,
               height=24, fps='30000/1001', frames_per_segment=2, segments=3)


@pytest.fixture
def receiver(monkeypatch):
    calls = []

    def capture(directory, **options):
        calls.append(options)
        directory.mkdir()
        frames = []
        for i, pts in enumerate((17, 32_000_017)):
            frame = directory / f'frame-{i:06d}.png'
            Image.new('RGB', (options['width'], options['height']), (i, len(calls), 5)).save(frame)
            frames.append({'index': i, 'path': frame.name, 'sha256': sha256(frame), 'gst_pts_ns': pts})
        write_json(directory / 'index.json', {'schema': LIVE_SCHEMA, 'source': options['source'],
                   'dimensions': [options['width'], options['height']], 'audio_muxed': False,
                   'nominal_fps': options['fps'], 'frames': frames})

    monkeypatch.setattr(session, '_launcher', lambda _: 'not-a-native-launcher')
    monkeypatch.setattr(session, 'capture_live', capture)
    return calls


def test_pause_resume_pins_prefix_and_preserves_each_native_clock(tmp_path, receiver, monkeypatch):
    root = tmp_path / 'session'
    first = session.capture_session(root, **OPTIONS, max_new_segments=1)
    assert first['completed_segments'] == 1 and not first['complete']
    assert '127.0.0.1' not in (root / 'session.json').read_text()
    resumed = session.capture_session(root, **OPTIONS, retries=2, timeout=10)
    assert resumed['complete'] and len(receiver) == 3 and receiver[-1]['timeout'] == 10
    assert resumed['segments'][0] == first['segments'][0]
    assert [x['first_capture_ordinal'] for x in resumed['segments']] == [0, 2, 4]
    assert [x['first_gst_pts_ns'] for x in resumed['segments']] == [17, 17, 17]
    assert [x['last_gst_pts_ns'] for x in resumed['segments']] == [32_000_017] * 3
    assert all(sha256(root / row['ledger']) == row['ledger_sha256'] for row in resumed['segments'])
    monkeypatch.setattr(session, '_launcher', lambda *_: pytest.fail('Complete session must not start GST'))
    assert session.capture_session(root, **OPTIONS) == session.inspect_capture_session(root) == resumed
    assert len(receiver) == 3 and not list(tmp_path.glob('.fr-m15-*'))


def test_failed_segment_keeps_prefix_and_resumes_at_next_ordinal(tmp_path, receiver, monkeypatch):
    root = tmp_path / 'session'
    original = session.capture_live

    def capture(directory, **options):
        original(directory, **options)
        if len(receiver) == 2:
            raise TimeoutError('simulated disconnect before publishing')

    monkeypatch.setattr(session, 'capture_live', capture)
    with pytest.raises(TimeoutError, match='simulated disconnect'):
        session.capture_session(root, **OPTIONS)
    first = session.inspect_capture_session(root)
    assert first['completed_segments'] == 1 and not (root / 'segment-0001').exists()
    assert not list(tmp_path.glob('.fr-m15-*'))
    # A hard-killed owner might leave a sibling staging tree; it is not read or deleted.
    orphan = tmp_path / '.fr-m15-session-stage-abandoned'
    orphan.mkdir()
    final = session.capture_session(root, **OPTIONS)
    assert final['segments'][:1] == first['segments'] and final['complete']
    assert len(receiver) == 4 and orphan.is_dir()


@pytest.mark.parametrize('tamper, diagnostic', [
    ('png', 'Frame pins'), ('ledger', 'Ledger pin'), ('session', 'Ledger pin'),
    ('gap', 'gap'), ('extra', 'Unexpected segment files'),
])
def test_resume_fails_before_network_on_damaged_prefix(tmp_path, receiver, tamper, diagnostic):
    root = tmp_path / 'session'
    session.capture_session(root, **OPTIONS, max_new_segments=1)
    segment = root / 'segment-0000'
    if tamper == 'png':
        Image.new('RGB', (32, 24), 'red').save(segment / 'frame-000000.png')
    elif tamper in ('ledger', 'session'):
        document = segment / 'index.json' if tamper == 'ledger' else root / 'session.json'
        with document.open('a', encoding='utf-8') as stream:
            stream.write('\n')
    elif tamper == 'gap':
        segment.rename(root / 'segment-0001')
    else:
        (segment / 'stray.bin').write_bytes(b'stray')
    with pytest.raises(ValueError, match=diagnostic):
        session.capture_session(root, **OPTIONS)
    assert len(receiver) == 1


@pytest.mark.parametrize('change', [{'rtp_port': 5601}, {'width': 40}, {'segments': 4}, {'fps': '30'}])
def test_resume_requires_same_endpoint_and_shape(tmp_path, receiver, change):
    root = tmp_path / 'session'
    session.capture_session(root, **OPTIONS, max_new_segments=1)
    with pytest.raises(ValueError, match='same RTP/TCP endpoint and capture settings'):
        session.capture_session(root, **(OPTIONS | change))
    assert len(receiver) == 1


@pytest.mark.parametrize('change', [
    {'allow_network': False}, {'segments': 65}, {'max_new_segments': 4}, {'timeout': True},
    {'width': 1920, 'height': 1080, 'segments': 64, 'frames_per_segment': 24},
])
def test_limits_and_consent_fail_before_staging(tmp_path, receiver, change):
    with pytest.raises(ValueError):
        session.capture_session(tmp_path / 'session', **(OPTIONS | change))
    assert not list(tmp_path.iterdir()) and not receiver


def test_session_stored_byte_limit_keeps_verified_segments(tmp_path, receiver, monkeypatch):
    root = tmp_path / 'session'
    original = session._segment_report
    monkeypatch.setattr(session, 'MAX_SESSION_BYTES', 60_000)

    def measured(*args, **kwargs):
        return original(*args, **kwargs) | {'png_bytes': 31_000}

    monkeypatch.setattr(session, '_segment_report', measured)
    with pytest.raises(ValueError, match='stored PNG budget'):
        session.capture_session(root, **OPTIONS)
    assert len(receiver) == 2 and session.inspect_capture_session(root)['completed_segments'] == 1
    assert not list(tmp_path.glob('.fr-m15-*'))


def test_second_writer_and_inspector_cannot_race_session_owner(tmp_path, receiver):
    root = tmp_path / 'session'
    session.capture_session(root, **OPTIONS, max_new_segments=1)
    lease = session._lease(root)
    try:
        with pytest.raises(RuntimeError, match='Capture session is already active'):
            session.capture_session(root, **OPTIONS)
        with pytest.raises(RuntimeError, match='Capture session is already active'):
            session.inspect_capture_session(root)
    finally:
        lease.close()
    assert len(receiver) == 1 and session.inspect_capture_session(root)['completed_segments'] == 1


def test_capture_session_cli_and_network_free_inspection(tmp_path, receiver, capsys):
    root = tmp_path / 'session'
    args = ['capture-session', '--output', str(root), '--rtp-host', '127.0.0.1', '--rtp-port', '5600',
            '--segments', '2', '--frames-per-segment', '2', '--max-new-segments', '1']
    assert main(args) == 2 and not root.exists()
    assert '--allow-network' in capsys.readouterr().err
    assert main([*args, '--allow-network']) == 0
    result = json.loads(capsys.readouterr().out)
    assert main(['inspect-session', str(root)]) == 0
    assert json.loads(capsys.readouterr().out) == result and len(receiver) == 1


def test_capture_session_stops_on_staging_preflight_failure(tmp_path, receiver, monkeypatch):
    root = tmp_path / 'session'
    session.capture_session(root, **OPTIONS, max_new_segments=1)

    def denied(self, *_args):
        assert isinstance(self, Path)
        raise PermissionError('test rename denial')

    monkeypatch.setattr(Path, 'rename', denied)
    with pytest.raises(PermissionError, match='test rename denial'):
        session.capture_session(root, **OPTIONS)
    assert len(receiver) == 1 and not list(tmp_path.glob('.fr-m15-*'))