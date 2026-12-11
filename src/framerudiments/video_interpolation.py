"""Prepare motion-compensated footage on an exact output clock."""

from contextlib import ExitStack
from fractions import Fraction
import math
import os
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4

from .encoding import binaries, probe
from .preview_stream_profile import temporary_preflight
from .sonic_club_footage import MAX_FRAMES, MAX_PIXELS, write_footage_manifest
from .video_adapters import VideoInput, _pinned, _rate


def interpolate_video(source, output, *, sha256, fps, ffmpeg=None, ffprobe=None):
    """Write a reusable pinned RGB frame sequence at the requested higher rate."""
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new directory for interpolated footage")
    rate = _rate(fps)
    ffmpeg, ffprobe = binaries(ffmpeg, ffprobe)
    video = VideoInput.open(source, sha256=sha256, ffprobe=ffprobe)
    if min(video.width, video.height) < 32 or video.width * video.height > MAX_PIXELS:
        raise ValueError("Interpolation requires dimensions of at least 32 within the footage pixel budget")
    stream = next(s for s in probe(video.path, ffprobe)["streams"] if s["index"] == video.stream_index)
    if "duration_ts" in stream:
        duration = int(stream["duration_ts"]) * video.time_base
    elif len(video.pts) >= 2:
        duration = (2 * video.pts[-1] - video.pts[-2] - video.pts[0]) * video.time_base
    else:
        raise ValueError("Cannot determine the duration of the final picture")
    if duration <= (video.pts[-1] - video.pts[0]) * video.time_base:
        raise ValueError("Video duration ends before the last picture finishes")
    if rate <= Fraction(video.frame_count, 1) / duration:
        raise ValueError("Choose a target fps above the source average frame rate")
    count = math.ceil(duration * rate)
    if count > MAX_FRAMES:
        raise ValueError("Requested interpolation exceeds the prepared footage frame budget")
    temporary_preflight(output.parent)
    # Supply lookahead through EOF. Stop on the exact output grid, including
    # the final source picture's display interval, independently of filter delay.
    filters = (f"setpts=PTS-STARTPTS,tpad=stop=-1:stop_mode=clone,"
               f"minterpolate=fps={rate}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:scd=fdiff")
    # On Windows tempfile directories can impose an owner-only ACL on PNGs
    # even after moving them. Stage with the destination parent's inherited ACL.
    stage = output.parent / f".fr-interpolation-{uuid4().hex}"
    with ExitStack() as cleanup:
        stage.mkdir()
        cleanup.callback(shutil.rmtree, stage)
        frames = stage / "frames"
        frames.mkdir()
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-noautorotate", "-i", str(video.path),
               "-map", f"0:{video.stream_index}", "-vf", filters, "-frames:v", str(count),
               "-fps_mode", "passthrough", "-pix_fmt", "rgb24", str(frames / "%08d.png")]
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode:
            raise ValueError(f"FFmpeg motion interpolation failed: {os.fsdecode(result.stderr)[-1000:]}")
        if not (frames / f"{count:08d}.png").is_file():
            raise ValueError("Interpolation ended before the final requested frame")
        ref = write_footage_manifest(frames, str(rate))
        _pinned(video.path, sha256)
        # Claim the destination exclusively, including concurrent callers.
        output.mkdir()
        try:
            frames.rename(output / "footage")
        except OSError:
            output.rmdir()
            raise
    return dict(path=str(output / "footage" / "frames.json"), sha256=ref["sha256"],
                frames=count, fps=str(rate), source_sha256=video.sha256)
