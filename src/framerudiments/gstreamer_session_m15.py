"""Bounded restartable RTP/TCP capture, with one native clock per segment."""
from hashlib import sha256
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory

from .gstreamer_ingest_m15 import (
    LIVE_SCHEMA, MAX_RETRIES, TIMEOUT_SECONDS, _admit_live_source, _frame_evidence,
    _launcher, _positive_int, _probe_capture_parent, _publish_directory, capture_live,
)
from .io import parse_json, write_json
from .work_cache import _Lease


SCHEMA = 'framerudiments.gstreamer-capture-session.v1'
MAX_SEGMENTS = 64
MAX_SESSION_BYTES = 1024 ** 3
_METADATA_LIMIT = 256 * 1024
_DESCRIPTOR = 'session.json'
_LOCK = 'session.lock'
_COMMIT = 'commit.json'
_PIN = re.compile(r'[0-9a-f]{64}')


def _plain_stat(path, kind):
    info = path.lstat()
    if (not kind(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f'Capture session requires ordinary local files and directories: {path.name}')
    return info


def _read_document(path):
    if _plain_stat(path, stat.S_ISREG).st_size > _METADATA_LIMIT:
        raise ValueError('Capture session metadata exceeds its byte limit')
    with path.open('rb') as stream:
        data = stream.read(_METADATA_LIMIT + 1)
    if len(data) > _METADATA_LIMIT:
        raise ValueError('Capture session metadata exceeds its byte limit')
    return parse_json(data.decode('utf-8')), sha256(data).hexdigest()


def _validate_settings(width, height, fps, frames, segments):
    _positive_int(segments, 'capture session segments', MAX_SEGMENTS)
    # Use the same live-capture admission on restart and on read-only inspection.
    _, rate = _admit_live_source('test', limit=frames, fps=fps, width=width, height=height)
    if frames * width * height * 3 * segments > MAX_SESSION_BYTES:
        raise ValueError('Capture session exceeds its 1 GiB planned RGB budget')
    return str(rate)


def _read_descriptor(root):
    data, digest = _read_document(root / _DESCRIPTOR)
    if (not isinstance(data, dict) or set(data) != {
            'schema', 'source', 'endpoint_sha256', 'nominal_fps', 'width', 'height',
            'frames_per_segment', 'target_segments',
    } or data['schema'] != SCHEMA or data['source'] != 'rtp-tcp' or
            not isinstance(data['endpoint_sha256'], str) or not _PIN.fullmatch(data['endpoint_sha256'])):
        raise ValueError('Invalid RTP/TCP capture session descriptor')
    nominal = _validate_settings(data['width'], data['height'], data['nominal_fps'],
                                 data['frames_per_segment'], data['target_segments'])
    if data['nominal_fps'] != nominal:
        raise ValueError('Capture session nominal FPS must be canonical')
    return data, digest


def _segment_name(index):
    return f'segment-{index:04d}'


def _segment_report(directory, settings, session_pin, index, *, new=False):
    _plain_stat(directory, stat.S_ISDIR)
    ledger, pin = _read_document(directory / 'index.json')
    commit = {'session_sha256': session_pin, 'segment': index, 'ledger_sha256': pin}
    if not new and _read_document(directory / _COMMIT)[0] != commit:
        raise ValueError(f'Ledger pin does not match the commit in {_segment_name(index)}')
    width, height = settings['width'], settings['height']
    count = settings['frames_per_segment']
    if (not isinstance(ledger, dict) or ledger.get('schema') != LIVE_SCHEMA or
            ledger.get('source') != 'rtp-tcp' or ledger.get('dimensions') != [width, height] or
            ledger.get('nominal_fps') != settings['nominal_fps'] or ledger.get('audio_muxed') is not False or
            not isinstance(ledger.get('frames'), list) or len(ledger['frames']) != count):
        raise ValueError(f'Unexpected capture ledger in {_segment_name(index)}')
    rows = []
    png_bytes = 0
    expected_files = {'index.json'} if new else {'index.json', _COMMIT}
    for ordinal, frame in enumerate(ledger['frames']):
        expected = f'frame-{ordinal:06d}.png'
        if (not isinstance(frame, dict) or type(frame.get('index')) is not int or
                frame['index'] != ordinal or frame.get('path') != expected or
                type(frame.get('gst_pts_ns')) is not int or not 0 <= frame['gst_pts_ns'] < (1 << 63) or
                (rows and frame['gst_pts_ns'] <= rows[-1][1])):
            raise ValueError(f'Invalid frame address or receiver PTS in {_segment_name(index)}')
        png_bytes += _plain_stat(directory / expected, stat.S_ISREG).st_size
        expected_files.add(expected)
        rows.append((ordinal, frame['gst_pts_ns']))
    if {path.name for path in directory.iterdir()} != expected_files:
        raise ValueError(f'Unexpected segment files in {_segment_name(index)}')
    if _frame_evidence(directory, rows, width=width, height=height) != ledger['frames']:
        raise ValueError(f'Frame pins do not match the ledger in {_segment_name(index)}')
    if new:
        write_json(directory / _COMMIT, commit)
    return {'segment': index, 'ledger': f'{_segment_name(index)}/index.json', 'ledger_sha256': pin,
            'first_capture_ordinal': index * count, 'frame_count': count, 'png_bytes': png_bytes,
            'first_gst_pts_ns': rows[0][1], 'last_gst_pts_ns': rows[-1][1]}


def _reports(root, settings, session_pin):
    names = sorted(path.name for path in root.iterdir() if path.name not in {_LOCK, _DESCRIPTOR})
    if len(names) > settings['target_segments'] or names != [_segment_name(n) for n in range(len(names))]:
        raise ValueError('Unexpected files or a gap in capture session segments; no automatic recovery attempted')
    reports = []
    for index, name in enumerate(names):
        reports.append(_segment_report(root / name, settings, session_pin, index))
        if sum(report['png_bytes'] for report in reports) > MAX_SESSION_BYTES:
            raise ValueError('Verified session PNGs exceed their 1 GiB budget')
    return reports


def _summary(settings, session_pin, reports):
    return {'schema': SCHEMA, 'source': 'rtp-tcp', 'target_segments': settings['target_segments'],
            'frames_per_segment': settings['frames_per_segment'], 'nominal_fps': settings['nominal_fps'],
            'dimensions': [settings['width'], settings['height']], 'completed_segments': len(reports),
            'session_sha256': session_pin,
            'complete': len(reports) == settings['target_segments'], 'segments': reports,
            'clock': 'independent receiver PTS per segment; capture ordinals are not timestamps', 'audio_muxed': False}


def _lease(root):
    _plain_stat(root, stat.S_ISDIR)
    if _plain_stat(root / _LOCK, stat.S_ISREG).st_size != 1:
        raise ValueError('Invalid capture session lock file')
    lease = _Lease(root / _LOCK, label='Capture session')
    lease.acquire()
    return lease


def inspect_capture_session(directory):
    """Verify a session's completed PNG/PTS ledgers without network or GStreamer."""
    root = Path(directory).absolute()
    lease = _lease(root)
    try:
        settings, session_pin = _read_descriptor(root)
        return _summary(settings, session_pin, _reports(root, settings, session_pin))
    finally:
        lease.close()


def capture_session(directory, *, rtp_host, rtp_port, allow_network=False, width=128, height=72,
                    fps='30', frames_per_segment=24, segments, max_new_segments=None,
                    gst_launch=None, timeout=TIMEOUT_SECONDS, retries=0):
    """Start or resume one trusted session, publishing independently timed segments."""
    nominal = _validate_settings(width, height, fps, frames_per_segment, segments)
    _admit_live_source('rtp-tcp', rtp_host=rtp_host, rtp_port=rtp_port, allow_network=allow_network,
                       limit=frames_per_segment, fps=nominal, width=width, height=height)
    _positive_int(timeout, 'capture session timeout', TIMEOUT_SECONDS)
    if type(retries) is not int or not 0 <= retries <= MAX_RETRIES:
        raise ValueError(f'Capture session retries must be 0..{MAX_RETRIES} per segment')
    if max_new_segments is not None:
        _positive_int(max_new_segments, 'new capture segments per invocation', segments)
    expected = {'schema': SCHEMA, 'source': 'rtp-tcp', 'nominal_fps': nominal, 'width': width, 'height': height,
                'frames_per_segment': frames_per_segment, 'target_segments': segments,
                'endpoint_sha256': sha256(f'{rtp_host}:{rtp_port}'.encode('ascii')).hexdigest()}
    root = Path(directory).absolute()
    parent_probed = False
    if not root.exists() and not root.is_symlink():
        _launcher(gst_launch)
        _probe_capture_parent(root.parent)
        parent_probed = True
        with TemporaryDirectory(prefix='.fr-m15-session-init-', dir=root.parent) as stage:
            write_json(Path(stage) / _DESCRIPTOR, expected)
            (Path(stage) / _LOCK).write_bytes(b'0')
            _publish_directory(root, Path(stage))
    lease = _lease(root)
    try:
        settings, session_pin = _read_descriptor(root)
        if settings != expected:
            raise ValueError('Resume requires the same RTP/TCP endpoint and capture settings')
        reports = _reports(root, settings, session_pin)
        stop = min(segments, len(reports) + (max_new_segments or segments))
        if len(reports) < stop:
            if not parent_probed:
                _probe_capture_parent(root.parent)
            _probe_capture_parent(root)
        png_bytes = sum(report['png_bytes'] for report in reports)
        for index in range(len(reports), stop):
            # A killed process may leave staging beside the session, never in the committed sequence.
            with TemporaryDirectory(prefix='.fr-m15-session-stage-', dir=root.parent) as stage:
                segment = Path(stage) / 'capture'
                capture_live(segment, source='rtp-tcp', limit=frames_per_segment, fps=nominal, width=width,
                             height=height, gst_launch=gst_launch, allow_network=allow_network,
                             rtp_host=rtp_host, rtp_port=rtp_port, timeout=timeout, retries=retries)
                report = _segment_report(segment, settings, session_pin, index, new=True)
                png_bytes += report['png_bytes']
                if png_bytes > MAX_SESSION_BYTES:
                    raise ValueError('Capture session would exceed its 1 GiB stored PNG budget')
                _publish_directory(root / _segment_name(index), segment)
                reports.append(report)
        return _summary(settings, session_pin, reports)
    finally:
        lease.close()