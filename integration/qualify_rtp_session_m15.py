"""Exercise real RTP/TCP capture across independent CLI processes and a disconnect."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

from framerudiments.gstreamer_ingest_m15 import _launcher, _probe_capture_parent, _publish_directory
from framerudiments.gstreamer_session_m15 import inspect_capture_session
from framerudiments.io import read_json, sha256, write_json
from qualify_rtp_tcp_m15 import CLOCK, HEIGHT, LIMIT, RATE, WIDTH, _make_fixture, _send_attempts


def qualify(output, *, gst_launch=None):
    target = Path(output).absolute()
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise ValueError('Session qualification requires a new directory under an existing parent')
    launcher = _launcher(gst_launch)
    version = subprocess.check_output([launcher, '--version'], text=True, timeout=10).splitlines()[0]
    _probe_capture_parent(target.parent)
    with TemporaryDirectory(prefix='.fr-m15-session-fixture-', dir=target.parent) as work:
        stage = Path(work)
        first, first_sha = _make_fixture(launcher, stage, pattern='ball', count=20)
        incomplete, _ = _make_fixture(launcher, stage, pattern='red', count=3)
        last, last_sha = _make_fixture(launcher, stage, pattern='snow', count=20)
        session = stage / 'session'
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, ThreadPoolExecutor(1) as executor:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            listener.settimeout(15)
            sender = executor.submit(_send_attempts, listener, (first, incomplete, last))
            args = [sys.executable, '-m', 'framerudiments.gstreamer_m15_cli', 'capture-session',
                    '--output', str(session), '--allow-network', '--rtp-host', '127.0.0.1',
                    '--rtp-port', str(listener.getsockname()[1]), '--gst-launch', launcher,
                    '--width', str(WIDTH), '--height', str(HEIGHT), '--frames-per-segment', str(LIMIT),
                    '--segments', '2', '--fps', '24', '--timeout', '8']
            failed = subprocess.run(args, capture_output=True, text=True, timeout=20)
            if failed.returncode != 2 or 'stopped before' not in failed.stderr:
                raise RuntimeError(f'Expected incomplete second segment; got {failed.returncode}: {failed.stderr}')
            prefix = inspect_capture_session(session)
            if prefix['completed_segments'] != 1 or (session / 'segment-0001').exists():
                raise RuntimeError('First segment was not independently committed')
            second = subprocess.run(args, capture_output=True, text=True, timeout=20)
            if second.returncode:
                raise RuntimeError(f'Came back on a new process but resume failed: {second.stderr}')
            sender.result()

        final = json.loads(second.stdout)
        if not final['complete'] or final['segments'][:1] != prefix['segments']:
            raise RuntimeError('Resume lost or repainted the verified prefix')
        if inspect_capture_session(session) != final:
            raise RuntimeError('Network-free inspection disagrees with resumed session')
        errors = []
        all_pins = set()
        for n, (row, wire) in enumerate(zip(final['segments'], (first, last), strict=True)):
            if row['first_capture_ordinal'] != n * LIMIT:
                raise RuntimeError('Session capture ordinal is not contiguous')
            ledger_path = session / row['ledger']
            if sha256(ledger_path) != row['ledger_sha256']:
                raise RuntimeError('Segment ledger hash differs')
            ledger = read_json(ledger_path)
            initial = ledger['frames'][0]['gst_pts_ns']
            for i, frame in enumerate(ledger['frames']):
                tick_delta = (wire[i][0] - wire[0][0]) % (1 << 32)
                errors.append(abs(Fraction(tick_delta * 1_000_000_000, CLOCK) - (frame['gst_pts_ns'] - initial)))
                if sha256(ledger_path.parent / frame['path']) != frame['sha256']:
                    raise RuntimeError('Segment frame hash differs')
                all_pins.add(frame['sha256'])
        if max(errors) > 1 or len(all_pins) != 2 * LIMIT:
            raise RuntimeError(f'Expected distinct frames and per-segment RTP interval parity: {max(errors)} ns')
        result = {'schema': 'framerudiments.rtp-session-qualification.v1', 'gstreamer': version,
                  'sender_fps': RATE, 'independent_cli_invocations': 2,
                  'incomplete_attempt_frames_sent': len(incomplete), 'segment_wire_sha256': [first_sha, last_sha],
                  'distinct_rgb_pngs': len(all_pins), 'max_rtp_delta_error_ns': str(max(errors)),
                  'physical_lan_qualified': False, 'verified_session': final}
        output_stage = stage / 'proof'
        output_stage.mkdir()
        session.rename(output_stage / 'capture')
        write_json(output_stage / 'qualification.json', result)
        _publish_directory(target, output_stage)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--gst-launch')
    args = parser.parse_args()
    print(json.dumps(qualify(args.output, gst_launch=args.gst_launch), indent=2))