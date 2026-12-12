"""Qualify H.264 RTP/TCP on one owned loopback socket, using generated pixels only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import time

from PIL import Image

from framerudiments.gstreamer_ingest_m15 import capture_live, ingest_capabilities, _launcher, _probe_capture_parent


WIDTH, HEIGHT, RATE, LIMIT = 160, 96, 30, 8
CLOCK = 90000


def _wire_frames(data):
    """Independently extract RTP marker-grouped access units and their clock ticks."""
    frames = []
    start = offset = 0
    while offset < len(data):
        size = int.from_bytes(data[offset:offset + 2], 'big')
        packet = data[offset + 2:offset + 2 + size]
        if len(packet) != size or size < 12 or packet[0] >> 6 != 2 or packet[1] & 0x7f != 96:
            raise ValueError('Incorrect RFC 4571 framing or RTP header in generated fixture')
        offset += size + 2
        if packet[1] & 0x80:
            frames.append((int.from_bytes(packet[4:8], 'big'), data[start:offset]))
            start = offset
    if start != len(data):
        raise ValueError('Generated RTP stream ends inside an access unit')
    return frames


def _make_fixture(launcher, stage, *, pattern, count):
    filename = f'{pattern}.rtp'
    subprocess.run([
        launcher, '-q', 'videotestsrc', f'num-buffers={count}', f'pattern={pattern}', '!',
        f'video/x-raw,format=I420,width={WIDTH},height={HEIGHT},framerate={RATE}/1', '!',
        'x264enc', 'tune=zerolatency', 'speed-preset=ultrafast', 'key-int-max=1', 'bframes=0', '!',
        'rtph264pay', 'pt=96', 'config-interval=-1', '!', 'rtpstreampay', '!',
        'filesink', f'location={filename}',
    ], cwd=stage, check=True, timeout=20)
    data = (stage / filename).read_bytes()
    frames = _wire_frames(data)
    ticks = [(stamp - frames[0][0]) % (1 << 32) for stamp, _ in frames] if frames else []
    if len(ticks) != count or any(abs(tick - n * (CLOCK // RATE)) > 1 for n, tick in enumerate(ticks)):
        raise RuntimeError('Generated RTP timestamps do not match the fixture cadence')
    return frames, sha256(data).hexdigest()


def _send_attempts(listener, short, full):
    for frames in (short, full):
        connection, _ = listener.accept()
        with connection:
            connection.settimeout(2)
            start = time.monotonic()
            for ordinal, (_, wire) in enumerate(frames):
                time.sleep(max(0, start + ordinal / RATE - time.monotonic()))
                try:
                    # Exercise TCP framing across write boundaries, not packet-per-read assumptions.
                    connection.sendall(wire[:1])
                    connection.sendall(wire[1:])
                except (BrokenPipeError, ConnectionResetError):
                    if frames is not full or ordinal < LIMIT:
                        raise
                    break


def qualify(output, *, gst_launch=None, gst_inspect=None):
    target = Path(output).absolute()
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise ValueError('RTP/TCP qualification requires a new directory under an existing parent')
    status = ingest_capabilities(gst_launch=gst_launch, gst_inspect=gst_inspect)
    if not status['rtp_tcp']['available']:
        raise RuntimeError('Native RTP/TCP elements missing: ' + json.dumps(status))
    launcher = _launcher(gst_launch)
    version = subprocess.check_output([launcher, '--version'], text=True, timeout=10).splitlines()[0]
    _probe_capture_parent(target.parent)
    with TemporaryDirectory(prefix='.fr-m15-rtp-fixture-', dir=target.parent) as work:
        stage = Path(work)
        short, _ = _make_fixture(launcher, stage, pattern='red', count=3)
        full, wire_sha = _make_fixture(launcher, stage, pattern='ball', count=20)
        capture = stage / 'capture'
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, ThreadPoolExecutor(1) as executor:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            listener.settimeout(15)
            sender = executor.submit(_send_attempts, listener, short, full)
            ledger = capture_live(capture, source='rtp-tcp', allow_network=True, rtp_host='127.0.0.1',
                                  rtp_port=listener.getsockname()[1], gst_launch=launcher, width=WIDTH,
                                  height=HEIGHT, fps='24', limit=LIMIT, retries=1, timeout=8)
            sender.result()

        if ledger['attempt'] != 2 or len(ledger['frames']) != LIMIT or ledger['nominal_fps'] != '24':
            raise RuntimeError('Partial RTP/TCP capture was not discarded before retry')
        pts = [frame['gst_pts_ns'] for frame in ledger['frames']]
        errors = []
        pixel_digests = set()
        for i, frame in enumerate(ledger['frames']):
            tick_delta = (full[i][0] - full[0][0]) % (1 << 32)
            errors.append(abs(Fraction(tick_delta * 1_000_000_000, CLOCK) - (pts[i] - pts[0])))
            path = capture / frame['path']
            if sha256(path.read_bytes()).hexdigest() != frame['sha256']:
                raise RuntimeError('Captured PNG does not match its ledger pin')
            with Image.open(path) as image:
                image.load()
                if image.mode != 'RGB' or image.size != (WIDTH, HEIGHT) or image.getpixel((0, 0))[0] > 25:
                    raise RuntimeError('Unexpected pixels (or partial red attempt leaked into final capture)')
                pixel_digests.add(sha256(image.tobytes()).hexdigest())
        if max(errors) > 1 or len(pixel_digests) < 2:
            raise RuntimeError(f'Expected moving pixels and RTP interval parity; error ns: {max(errors)}')
        result = {'schema': 'framerudiments.rtp-tcp-qualification.v1', 'gstreamer': version,
                  'sender': 'generated H.264/RTP over real IPv4 loopback', 'wire_sha256': wire_sha,
                  'frame_count': LIMIT, 'distinct_rgb_frames': len(pixel_digests),
                  'incomplete_attempt_frames_sent': len(short), 'completed_attempt': ledger['attempt'],
                  'sender_fps': RATE, 'declared_receiver_nominal_fps': ledger['nominal_fps'],
                  'max_rtp_delta_error_ns': str(max(errors)), 'physical_lan_qualified': False,
                  'ledger_sha256': sha256((capture / 'index.json').read_bytes()).hexdigest()}
        (capture / 'qualification.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        if target.exists() or target.is_symlink():
            raise ValueError('RTP/TCP qualification output appeared during capture')
        capture.rename(target)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--gst-launch')
    parser.add_argument('--gst-inspect')
    args = parser.parse_args()
    print(json.dumps(qualify(args.output, gst_launch=args.gst_launch, gst_inspect=args.gst_inspect), indent=2))