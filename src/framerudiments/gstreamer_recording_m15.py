"""Bounded single-connection recording, with no synthesized or stitched PTS."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .gstreamer_ingest_m15 import (
    MAX_LOG_BYTES, RTP_TCP_LATENCY_MS, _admit_live_source, _frame_evidence, _launcher, _live_pipeline,
    _messages, _positive_int, _probe_capture_parent, _publish_directory, _run, _target_directory,
)
from .io import write_json


SCHEMA = 'framerudiments.gstreamer-rtp-recording.v1'
MAX_FRAMES = 2048
MAX_SECONDS = 600


def record_rtp_tcp(output, *, rtp_host, rtp_port, allow_network=False, frames, width=128, height=72,
                   timeout=120, gst_launch=None):
    """Publish all requested RGB frames from one connection or publish nothing."""
    _positive_int(timeout, 'recording timeout', MAX_SECONDS)
    source, _ = _admit_live_source('rtp-tcp', rtp_host=rtp_host, rtp_port=rtp_port,
                                   allow_network=allow_network, limit=frames, width=width, height=height,
                                   max_frames=MAX_FRAMES)
    target = _target_directory(output)
    launcher = _launcher(gst_launch)
    _probe_capture_parent(target.parent)
    with TemporaryDirectory(prefix='.fr-m15-record-', dir=target.parent) as work:
        staging = Path(work)
        pipeline = _live_pipeline(source, frames, max_frames=MAX_FRAMES)
        output_log = _run([launcher, '-m', '-e', *pipeline], cwd=staging, timeout=timeout,
                          max_timeout=MAX_SECONDS, log_budget=8 * MAX_LOG_BYTES)
        stamps = _messages(output_log, max_frames=frames)
        if len(stamps) != frames:
            raise ValueError('RTP/TCP recording ended before the requested frame count')
        rows = _frame_evidence(staging, stamps, width=width, height=height)
        ledger = {'schema': SCHEMA, 'source': 'rtp-tcp', 'dimensions': [width, height], 'frames': rows,
                  'connection_count': 1, 'reconnections': 0, 'dropped_frames_possible': True,
                  'first_gst_pts_ns': stamps[0][1], 'last_gst_pts_ns': stamps[-1][1],
                  'jitter_latency_ms': RTP_TCP_LATENCY_MS, 'rtp_clock_hz': 90000,
                  'clock': 'one GStreamer receiver PTS clock in nanoseconds', 'audio_muxed': False}
        write_json(staging / 'index.json', ledger)
        _publish_directory(target, staging)
    return ledger