"""Qualify an over-256-frame recording on one owned IPv4 loopback connection."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory

from framerudiments.gstreamer_ingest_m15 import _launcher, _probe_capture_parent, _publish_directory
from framerudiments.gstreamer_recording_m15 import record_rtp_tcp
from framerudiments.io import sha256, write_json
from qualify_rtp_tcp_m15 import CLOCK, HEIGHT, RATE, WIDTH, _make_fixture, _send_attempts


def qualify(output, *, gst_launch=None):
    target = Path(output).absolute()
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise ValueError('Recording qualification requires a new directory under an existing parent')
    launch = _launcher(gst_launch)
    version = subprocess.check_output([launch, '--version'], text=True, timeout=10).splitlines()[0]
    _probe_capture_parent(target.parent)
    with TemporaryDirectory(prefix='.fr-m15-record-fixture-', dir=target.parent) as directory:
        stage = Path(directory)
        count = 270
        wire, wire_sha = _make_fixture(launch, stage, pattern='ball', count=count + 16)
        short, _ = _make_fixture(launch, stage, pattern='red', count=3)
        capture = stage / 'recording'
        failed = stage / 'short'
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, ThreadPoolExecutor(1) as executor:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            listener.settimeout(15)
            port = listener.getsockname()[1]
            # Two independent invocations: the successful recording must not use the second connection.
            sender = executor.submit(_send_attempts, listener, (wire, short), min_frames=count)
            options = dict(rtp_host='127.0.0.1', rtp_port=port, allow_network=True,
                           width=WIDTH, height=HEIGHT, frames=count, timeout=25, gst_launch=launch)
            ledger = record_rtp_tcp(capture, **options)
            try:
                record_rtp_tcp(failed, **(options | {'timeout': 8}))
            except ValueError as exc:
                if 'ended before' not in str(exc):
                    raise
            else:
                raise RuntimeError('Incomplete recording was accepted')
            sender.result()

        if failed.exists() or list(stage.glob('.fr-m15-record-*')) or len(ledger['frames']) != count:
            raise RuntimeError('Recording failed its exact frame count or cleanup gate')
        pts = [frame['gst_pts_ns'] for frame in ledger['frames']]
        errors = []
        pins = set()
        for n, frame in enumerate(ledger['frames']):
            tick_delta = (wire[n][0] - wire[0][0]) % (1 << 32)
            errors.append(abs(Fraction(tick_delta * 1_000_000_000, CLOCK) - (pts[n] - pts[0])))
            pin = sha256(capture / frame['path'])
            if pin != frame['sha256']:
                raise RuntimeError('Recording frame pin differs')
            pins.add(pin)
        if max(errors) > 1 or len(pins) < 100 or ledger['connection_count'] != 1 or ledger['reconnections'] != 0:
            raise RuntimeError(f'Expected one receiver clock and moving frames: {max(errors)} ns')
        report = {'schema': 'framerudiments.rtp-recording-qualification.v1', 'gstreamer': version,
                  'wire_sha256': wire_sha, 'frames': count, 'distinct_pngs': len(pins), 'sender_fps': RATE,
                  'connections_for_recording': 1, 'max_rtp_delta_error_ns': str(max(errors)),
                  'short_capture_published': False, 'physical_lan_qualified': False,
                  'ledger_sha256': sha256(capture / 'index.json')}
        write_json(capture / 'qualification.json', report)
        _publish_directory(target, capture)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--gst-launch')
    args = parser.parse_args()
    print(json.dumps(qualify(args.output, gst_launch=args.gst_launch), indent=2))