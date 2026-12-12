"""Explicit GStreamer adapter CLI; no implicit compositor or network hooks."""
import argparse
import json
import subprocess
import sys

from .gstreamer_m15 import capabilities, encode_video
from .gstreamer_ingest_m15 import capture_live, ingest_video, ingest_capabilities
from .gstreamer_recording_m15 import record_rtp_tcp
from .gstreamer_session_m15 import capture_session, inspect_capture_session


def _capture_options(command, *, recording=False):
    command.add_argument("--rtp-host", help="Consented RFC 1918 IPv4 or 127.0.0.1 RTP/TCP source")
    command.add_argument("--rtp-port", type=int, help="Explicit TCP port for RTP/TCP")
    command.add_argument("--allow-network", action="store_true")
    command.add_argument("--width", type=int, default=128)
    command.add_argument("--height", type=int, default=72)
    command.add_argument("--timeout", type=int, default=120)
    if not recording:
        command.add_argument("--fps", default="30")
        command.add_argument("--retries", type=int, default=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Optional GStreamer video export, ingest and finite capture")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Inspect installed, trusted GStreamer elements")
    export = commands.add_parser("encode-video", help="Encode M11.4 pinned RGB frames as H.264/MP4")
    export.add_argument("manifest")
    export.add_argument("--output", required=True)
    export.add_argument("--ffmpeg")
    export.add_argument("--ffprobe")
    export.add_argument("--bitrate-kbps", type=int, default=4000)
    export.add_argument("--preset", default="fast")
    inspect_ingest = commands.add_parser("inspect-ingest", help="Inspect required GStreamer decode/capture plugins")
    ingest = commands.add_parser("ingest-video", help="Decode pinned video preserving actual VFR PTS")
    ingest.add_argument("source")
    ingest.add_argument("--sha256", required=True)
    ingest.add_argument("--output", required=True, help="New output directory, never overwritten")
    ingest.add_argument("--audio-source", help="Optional separately pinned audio reference")
    ingest.add_argument("--audio-sha256", help="Required with --audio-source")
    ingest.add_argument("--audio-rate", type=int, help="Caller-declared alternative sample rate")
    ingest.add_argument("--audio-origin", help="Exact rational audio origin seconds")
    ingest.add_argument("--ffmpeg")
    ingest.add_argument("--ffprobe")
    ingest.add_argument("--timeout", type=int, default=120)
    live = commands.add_parser("capture-live", help="Finite opt-in capture, no default device/network")
    live.add_argument("--source", choices=("test", "v4l2", "rtsp", "rtp-tcp"), required=True)
    live.add_argument("--output", required=True, help="New output directory")
    live.add_argument("--device", help="Explicit permitted /dev/videoN")
    live.add_argument("--rtsp-url", help="Explicit unauthenticated loopback RTSP source")
    live.add_argument("--frames", type=int, default=24)
    _capture_options(live)
    session = commands.add_parser("capture-session", help="Start or resume segmented RTP/TCP capture")
    session.add_argument("--output", required=True, help="New or previously created capture session directory")
    session.add_argument("--segments", type=int, required=True, help="Fixed total number of completed segments")
    session.add_argument("--frames-per-segment", type=int, default=24)
    session.add_argument("--max-new-segments", type=int, help="Stop after this many new segments this invocation")
    session.add_argument("--gst-launch")
    _capture_options(session)
    record = commands.add_parser("record-rtp", help="Record a bounded span on one RTP/TCP receiver clock")
    record.add_argument("--output", required=True, help="New output directory, never overwritten")
    record.add_argument("--frames", type=int, required=True, help="Number of decoded frames to retain")
    record.add_argument("--gst-launch")
    _capture_options(record, recording=True)
    inspect_session = commands.add_parser("inspect-session", help="Verify saved segments without connecting")
    inspect_session.add_argument("directory")
    for command in (inspect, inspect_ingest, export, ingest, live):
        command.add_argument("--gst-launch")
        command.add_argument("--gst-inspect")
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            result = capabilities(gst_launch=args.gst_launch, gst_inspect=args.gst_inspect)
        elif args.command == "inspect-ingest":
            result = ingest_capabilities(gst_launch=args.gst_launch, gst_inspect=args.gst_inspect)
        elif args.command == "encode-video":
            result = encode_video(args.manifest, args.output, gst_launch=args.gst_launch,
                                  gst_inspect=args.gst_inspect, ffmpeg=args.ffmpeg,
                                  ffprobe=args.ffprobe, bitrate_kbps=args.bitrate_kbps,
                                  preset=args.preset)
        elif args.command == "ingest-video":
            result = ingest_video(args.source, args.output, sha256=args.sha256,
                                  gst_launch=args.gst_launch, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe,
                                  audio_source=args.audio_source, audio_sha256=args.audio_sha256,
                                  audio_rate=args.audio_rate, audio_origin=args.audio_origin,
                                  timeout=args.timeout)
        elif args.command == "capture-live":
            result = capture_live(args.output, source=args.source, limit=args.frames,
                                  fps=args.fps, width=args.width, height=args.height,
                                  device=args.device, rtsp_url=args.rtsp_url,
                                  rtp_host=args.rtp_host, rtp_port=args.rtp_port,
                                  allow_network=args.allow_network, gst_launch=args.gst_launch,
                                  timeout=args.timeout, retries=args.retries)
        elif args.command == "capture-session":
            result = capture_session(args.output, rtp_host=args.rtp_host, rtp_port=args.rtp_port,
                                     allow_network=args.allow_network, width=args.width, height=args.height,
                                     fps=args.fps, frames_per_segment=args.frames_per_segment, segments=args.segments,
                                     max_new_segments=args.max_new_segments, gst_launch=args.gst_launch,
                                     timeout=args.timeout, retries=args.retries)
        elif args.command == "record-rtp":
            result = record_rtp_tcp(args.output, rtp_host=args.rtp_host, rtp_port=args.rtp_port,
                                    allow_network=args.allow_network, frames=args.frames, width=args.width,
                                    height=args.height, timeout=args.timeout, gst_launch=args.gst_launch)
        else:
            result = inspect_capture_session(args.directory)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0 if args.command not in ("inspect", "inspect-ingest") or result["available"] else 2
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print("FrameRudiments GStreamer: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
