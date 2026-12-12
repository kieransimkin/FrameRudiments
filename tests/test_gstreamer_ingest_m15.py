"""M15.2 contract regression tests; no native GStreamer installation required."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import gstreamer_ingest_m15 as ingest
from framerudiments.gstreamer_m15_cli import main


def _line(n, pts):
    return (f'Got message #100 from element "multifilesink0" (element): GstMultiFileSink, '
            f'filename=(string)frame-{n:06d}.png, index=(int){n}, '
            f'timestamp=(guint64){pts}, stream-time=(guint64){pts};')


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_gstreamer_message_parser_preserves_actual_variable_pts():
    values = ingest._messages('\n'.join(_line(i, v) for i, v in enumerate([0, 40_000_000, 117_000_000])))
    assert values == [(0, 0), (1, 40_000_000), (2, 117_000_000)]


@pytest.mark.parametrize("invalid", [
    "", "GstMultiFileSink, fake", _line(1, 0), _line(0, 0) + "\n" + _line(0, 1),
    _line(0, 2) + "\n" + _line(1, 1), _line(0, (1 << 64) - 1),
    _line(0, 1 << 63), _line(0, 0).replace('frame-000000', 'frame-000010'),
])
def test_gstreamer_messages_fail_closed(invalid):
    with pytest.raises(ValueError):
        ingest._messages(invalid)


def test_pts_comparison_uses_exact_video_presentation_not_nominal_fps():
    fake = SimpleNamespace(frame_count=3, timestamps=(Fraction(0), Fraction(1, 30), Fraction(1, 10)))
    assert ingest._verify_pts([(0, 0), (1, 33_333_333), (2, 100_000_000)], fake) is None
    with pytest.raises(ValueError, match="PTS"):
        ingest._verify_pts([(0, 0), (1, 33_333_340), (2, 100_000_000)], fake)
    with pytest.raises(ValueError, match="count"):
        ingest._verify_pts([(0, 0)], fake)


def test_rational_audio_clock_never_resamples_or_uses_floating_seconds():
    value = ingest.reconcile_audio_clock(['0', '1001/30000', '1/15'], sample_rate=48000)
    assert value['samples'][0]['nearest_audio_sample'] == 0
    assert value['samples'][1]['nearest_audio_sample'] == 1602
    assert value['samples'][1]['quantisation_error_samples'] == '2/5'
    assert value['audio_resampled'] is False
    assert value['clock_alignment_only'] is True
    assert ingest.reconcile_audio_clock(['0', '1/2'], sample_rate=10)['samples'][1]['nearest_audio_sample'] == 5


def test_audio_clock_negative_offset_and_bounds():
    result = ingest.reconcile_audio_clock(['-1/60', '0'], sample_rate=48000, audio_origin='-1/30')
    assert [r['nearest_audio_sample'] for r in result['samples']] == [800, 1600]
    with pytest.raises(ValueError, match="quantisation"):
        ingest.reconcile_audio_clock(['1001/30000'], sample_rate=48000,
                                     max_error_samples='1/10')
    with pytest.raises(ValueError):
        ingest.reconcile_audio_clock(['0'], sample_rate=0)
    with pytest.raises(ValueError):
        ingest.reconcile_audio_clock([0], sample_rate=48000)
    with pytest.raises(ValueError):
        ingest.reconcile_audio_clock([], sample_rate=48000)


@pytest.mark.parametrize("opts", [
    {"source": "rtsp", "rtsp_url": "rtsp://127.0.0.1/live"},
    {"source": "rtsp", "rtsp_url": "rtsp://example.org/live", "allow_network": True},
    {"source": "rtsp", "rtsp_url": "rtsp://127.0.0.1/a!x", "allow_network": True},
    {"source": "rtsp", "rtsp_url": "rtsp://127.0.0.1:abc/live", "allow_network": True},
    {"source": "rtsp", "rtsp_url": "rtsp://user:pass@127.0.0.1/live", "allow_network": True},
    {"source": "test", "allow_network": True},
    {"source": "test", "device": "/dev/video0"},
    {"source": "v4l2", "device": "/dev/video999"},
    {"source": "invalid"},
])
def test_live_source_requires_explicit_trusted_capabilities(opts):
    with pytest.raises(ValueError):
        ingest._admit_live_source(opts["source"], **{k: v for k, v in opts.items() if k != "source"})


def test_rational_live_test_and_explicit_loopback_rtsp():
    src, fps = ingest._admit_live_source('test', limit=10, fps='30000/1001', width=80, height=64)
    assert src[0] == 'videotestsrc' and 'is-live=true' in src
    assert fps == Fraction(30000, 1001)
    src, _ = ingest._admit_live_source('rtsp', rtsp_url='rtsp://127.0.0.1:8554/live',
                                      allow_network=True)
    assert src[:2] == ['rtspsrc', 'location=rtsp://127.0.0.1:8554/live']
    assert 'protocols=tcp' in src


@pytest.mark.parametrize('host', ['127.0.0.1', '10.2.3.4', '172.31.0.5', '192.168.4.5'])
def test_rtp_tcp_admits_only_the_fixed_h264_pipeline(host):
    source, nominal = ingest._admit_live_source(
        'rtp-tcp', rtp_host=host, rtp_port=5600, allow_network=True, width=80, height=64, fps='30000/1001')
    assert source[:4] == ['tcpclientsrc', f'host={host}', 'port=5600', 'do-timestamp=true']
    assert 'application/x-rtp-stream,media=video,clock-rate=90000,encoding-name=H264,payload=96' in source
    assert 'mode=none' in source and 'drop-on-latency=true' in source
    assert 'video/x-h264,width=80,height=64,alignment=au' in source
    assert nominal == Fraction(30000, 1001)


@pytest.mark.parametrize('overrides', [
    {'allow_network': False}, {'allow_network': 'true'}, {'rtsp_url': 'rtsp://127.0.0.1/live'},
    {'device': '/dev/video0'}, {'rtp_host': None}, {'rtp_host': 'localhost'}, {'rtp_host': '::1'},
    {'rtp_host': '169.254.1.2'}, {'rtp_host': '100.64.1.2'}, {'rtp_host': '192.0.2.1'},
    {'rtp_host': '172.32.1.2'}, {'rtp_host': '8.8.8.8'}, {'rtp_host': '224.0.0.1'},
    {'rtp_host': '127.0.0.1 ! fakesink'}, {'rtp_host': 'rtp://127.0.0.1'},
    {'rtp_port': None}, {'rtp_port': 0}, {'rtp_port': True}, {'rtp_port': 65536},
    {'source': 'test'}, {'source': 'rtsp'}, {'source': 'v4l2'}, {'timeout': 121},
])
def test_rtp_tcp_rejects_unsafe_or_mixed_endpoints_before_launch(overrides, tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, '_launcher', lambda *_: pytest.fail('GST must not start'))
    options = {'source': 'rtp-tcp', 'rtp_host': '127.0.0.1', 'rtp_port': 5600, 'allow_network': True}
    with pytest.raises(ValueError):
        ingest.capture_live(tmp_path / 'capture', **(options | overrides))
    assert not list(tmp_path.iterdir())


def test_rtp_tcp_plugin_probe_is_optional_and_never_connects(monkeypatch):
    monkeypatch.setattr(ingest, '_executable', lambda _value, fallback: fallback)
    commands = []

    def inspect(command):
        commands.append(command)
        name = command[-1]
        stdout = b'gst-launch-1.0 version' if name == '--version' else b'Factory Details'
        return SimpleNamespace(returncode=int(name == 'rtpstreamdepay'), stdout=stdout)

    monkeypatch.setattr(ingest, '_bounded_command', inspect)
    report = ingest.ingest_capabilities()
    assert report['available'] and report['live_synthetic'] and not report['network_opened']
    assert not report['rtp_tcp']['available'] and not report['rtp_tcp']['native_qualified']
    assert report['rtp_tcp']['elements']['rtpstreamdepay'] is False
    assert commands[0] == ['gst-launch-1.0', '--version']
    assert all(command[0] == 'gst-inspect-1.0' and len(command) == 2 for command in commands[1:])


def test_rtp_tcp_cli_publishes_native_pts_but_not_the_endpoint(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ingest, '_launcher', lambda *_: 'gst')

    def run(command, *, cwd, timeout):
        assert 'host=192.168.4.5' in command and 'port=5600' in command
        for i in range(2):
            Image.new('RGB', (32, 24), (i, 20, 30)).save(cwd / f'frame-{i:06d}.png')
        return '\n'.join((_line(0, 823), _line(1, 40_000_823)))

    monkeypatch.setattr(ingest, '_run', run)
    target = tmp_path / 'capture'
    assert main(['capture-live', '--source', 'rtp-tcp', '--rtp-host', '192.168.4.5', '--rtp-port', '5600',
                 '--allow-network', '--output', str(target), '--width', '32', '--height', '24', '--frames', '2']) == 0
    text = (target / 'index.json').read_text(encoding='utf-8')
    report = json.loads(capsys.readouterr().out)
    assert report == json.loads(text)
    assert [frame['gst_pts_ns'] for frame in report['frames']] == [823, 40_000_823]
    assert report['nominal_fps'] == '30' and report['transport']['rtp_clock_hz'] == 90000
    assert '192.168.4.5' not in text and not report['network_bound']
    assert not list(tmp_path.glob('.fr-m15-*'))


def test_live_capture_stops_on_failed_temp_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, '_launcher', lambda *_: 'gst')
    monkeypatch.setattr(ingest, '_run', lambda *_a, **_k: pytest.fail('GST must not start'))

    def denied(*_args):
        raise PermissionError('test atomic rename denied')

    monkeypatch.setattr(Path, 'rename', denied)
    with pytest.raises(PermissionError, match='test atomic rename denied'):
        ingest.capture_live(tmp_path / 'failed', retries=2)
    assert not list(tmp_path.iterdir())


def test_raw_image_resource_gates(tmp_path):
    with pytest.raises(ValueError):
        ingest._bounded_dimensions(3840, 2160, 256)
    with pytest.raises(ValueError):
        ingest._bounded_dimensions(128, 64, 257)
    with pytest.raises(ValueError):
        ingest._target_directory(tmp_path)
    with pytest.raises(ValueError):
        ingest._target_directory(tmp_path / 'missing-parent' / 'entry')


def test_pinned_frame_readback_and_manifest(tmp_path):
    for n in range(3):
        Image.new('RGB', (32, 24), (n, 20, 30)).save(tmp_path / f'frame-{n:06d}.png')
    rows = ingest._frame_evidence(tmp_path, [(i, i * 10) for i in range(3)], width=32, height=24)
    assert len(rows) == 3 and rows[0]['sha256'] == _hash(tmp_path / 'frame-000000.png')
    (tmp_path / 'extra.png').write_bytes(b'tampered')
    with pytest.raises(ValueError, match='unexpected'):
        ingest._frame_evidence(tmp_path, [(i, i * 10) for i in range(3)], width=32, height=24)


def test_live_reconnect_discards_incomplete_attempt_and_publishes_only_full(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, '_launcher', lambda *_: 'gst')
    calls = []

    def fake_run(command, *, cwd, timeout):
        calls.append((command, cwd))
        count = 2 if len(calls) == 1 else 3
        for index in range(count):
            Image.new('RGB', (32, 32), (index * 50, 10, 50)).save(cwd / f'frame-{index:06d}.png')
        return '\n'.join(_line(i, i * 33_333_333) for i in range(count))

    monkeypatch.setattr(ingest, '_run', fake_run)
    target = tmp_path / 'capture'
    proof = ingest.capture_live(target, source='test', limit=3, width=32, height=32, retries=1)
    assert len(calls) == 2 and proof['reconnections'] == 1
    assert len(proof['frames']) == 3 and (target / 'index.json').is_file()
    assert not list(tmp_path.glob('.fr-m15-live-*'))
    assert json.loads((target / 'index.json').read_text())['source'] == 'test'
    with pytest.raises(ValueError):
        ingest.capture_live(target, source='test', limit=3)


def test_live_failed_reconnect_never_publishes_partial_output(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, '_launcher', lambda *_: 'gst')
    monkeypatch.setattr(ingest, '_run', lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError('late')))
    with pytest.raises(TimeoutError):
        ingest.capture_live(tmp_path / 'failed', source='test', limit=3, retries=2)
    assert not (tmp_path / 'failed').exists()
    assert not list(tmp_path.glob('.fr-m15-live-*'))


def test_offline_rejects_modified_and_unpinned_files_before_gstreamer(tmp_path, monkeypatch):
    video = tmp_path / 'source.mp4'
    video.write_bytes(b'mock')
    monkeypatch.setattr(ingest, '_launcher', lambda *_: pytest.fail('GST must not start'))
    with pytest.raises(ValueError, match='SHA-256'):
        ingest.ingest_video(video, tmp_path / 'decoded', sha256='0' * 64)
    with pytest.raises(ValueError, match='both'):
        ingest.ingest_video(video, tmp_path / 'decoded', sha256=_hash(video),
                            audio_source=video, audio_sha256=None)


def test_ingest_probe_never_opens_device_or_network_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, '_executable', lambda value, fallback: None)
    receipt = ingest.ingest_capabilities()
    assert receipt['available'] is False and receipt['device_opened'] is False
    assert receipt['network_opened'] is False


def test_native_capture_timeout_stops_owned_child(tmp_path):
    import sys
    with pytest.raises(TimeoutError, match='deadline'):
        ingest._run([sys.executable, '-c', 'import time;time.sleep(8)'], cwd=tmp_path, timeout=1)


def test_live_eos_counts_published_frames_not_terminal_trigger():
    # identity's eos-after=N triggers before forwarding buffer N.
    stages = ingest._video_pipeline(live=True, limit=6)
    assert 'eos-after=7' in stages
    assert 'post-messages=true' in stages
