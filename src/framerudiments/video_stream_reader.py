"""Bounded, exact-ordinal sequential decoder for an existing VideoInput index.

One owned FFmpeg subprocess, one cached decoded RGB frame, and no frame files.
Forward reads reuse a decoder; backwards/large-gap seeks restart with an exact
ordinal select from the beginning, never an approximate keyframe seek.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as ReadTimeout
import subprocess

from PIL import Image

from .encoding import binaries
from .video_adapters import DECODE_TIMEOUT, MAX_RGB_BYTES, _pinned


class SequentialVideoReader:
    def __init__(self, video, *, ffmpeg=None, read_timeout=DECODE_TIMEOUT, max_forward_gap=120):
        if not 0 < read_timeout <= DECODE_TIMEOUT:
            raise ValueError("Sequential video read timeout is outside the bounded range")
        if type(max_forward_gap) is not int or not 1 <= max_forward_gap <= 10000:
            raise ValueError("Sequential video gap limit is outside the bounded range")
        self.video, self.timeout, self.max_forward_gap = video, read_timeout, max_forward_gap
        self.ffmpeg, _ = binaries(ffmpeg=ffmpeg)
        self.frame_bytes = video.width * video.height * 3
        if not 0 < self.frame_bytes <= MAX_RGB_BYTES or video.frame_count < 1:
            raise ValueError("Video frame extent exceeds sequential decoder limits")
        self._process = self._executor = self._signature = self._last = self._last_index = None
        self._next = None
        self.closed = self.failed = False
        self._stats = dict(launches=0, frames_read=0, repeat_hits=0, backward_restarts=0,
                           gap_restarts=0, completed_streams=0)

    @property
    def stats(self):
        return dict(self._stats, active=self._process is not None)

    def _stat(self):
        s = self.video.path.stat()
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns

    def check_unchanged(self):
        if self.closed or self.failed:
            raise ValueError("Sequential video reader is closed or failed")
        try:
            if self._signature is not None and self._stat() != self._signature:
                raise ValueError("Video source changed during sequential decode")
        except (OSError, ValueError):
            self._abort()
            raise

    def _stop(self, *, verify, completed=False):
        process, executor = self._process, self._executor
        self._process = self._executor = None
        self._next = None
        try:
            if process is not None:
                try:
                    if not completed and process.poll() is None:
                        process.kill()
                    code = process.wait(timeout=10)
                    if completed and code:
                        raise ValueError("Sequential FFmpeg decoder exited unsuccessfully")
                finally:
                    # A killed/exited process releases its pipe and the single
                    # read worker. Do not wait forever for a failed decoder.
                    if process.poll() is not None and process.stdout is not None:
                        process.stdout.close()
                    if executor is not None:
                        executor.shutdown(wait=process.poll() is not None, cancel_futures=True)
            if verify and self._signature is not None:
                if self._stat() != self._signature:
                    raise ValueError("Video source changed during sequential decode")
                _pinned(self.video.path, self.video.sha256)
                if self._stat() != self._signature:
                    raise ValueError("Video source changed during final verification")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self.failed = True
            self._last = self._last_index = self._signature = None
            raise

    def _abort(self):
        self.failed = True
        try:
            self._stop(verify=False)
        finally:
            self._last = self._last_index = self._signature = None

    def reset(self):
        """Release the active process and verify source identity; allow reuse."""
        try:
            self._stop(verify=not self.failed)
        finally:
            self._last = self._last_index = self._signature = None

    def close(self):
        if not self.closed:
            try:
                self.reset()
            finally:
                self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        if exc_type is None:
            self.close()
        else:
            try:
                self._abort()
            finally:
                self.closed = True

    def _start(self, ordinal):
        self.reset()
        before = self._stat()
        _pinned(self.video.path, self.video.sha256)
        if self._stat() != before:
            raise ValueError("Video source changed during decoder admission")
        self._signature = before
        # select operates on the same decoded ordinal as VideoInput.read.
        # Starting at ordinal N avoids piping frames 0..N-1 into Python.
        command = [self.ffmpeg, "-v", "error", "-nostdin", "-noautorotate", "-threads", "2",
                   "-i", str(self.video.path), "-map", f"0:{self.video.stream_index}",
                   "-an", "-sn", "-dn", "-vf", f"select=gte(n\\,{ordinal})",
                   "-fps_mode", "passthrough", "-threads", "2", "-c:v", "rawvideo",
                   "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
        try:
            self._process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="video-clip-read")
        except BaseException:
            self._abort()
            raise
        self._next = ordinal
        self._stats["launches"] += 1

    def _read_bytes(self, size):
        future = self._executor.submit(self._process.stdout.read, size)
        try:
            return future.result(timeout=self.timeout)
        except ReadTimeout as exc:
            self._abort()
            raise ValueError("Sequential video frame read exceeded its timeout") from exc
        except BaseException:
            self._abort()
            raise

    def read(self, ordinal):
        if self.closed or self.failed:
            raise ValueError("Sequential video reader is closed or failed")
        if type(ordinal) is not int or not 0 <= ordinal < self.video.frame_count:
            raise ValueError("Video frame index outside decoded source")
        self.check_unchanged()
        if ordinal == self._last_index:
            self._stats["repeat_hits"] += 1
            return Image.frombytes("RGB", (self.video.width, self.video.height), self._last)
        if self._last_index is not None and ordinal < self._last_index:
            self._stats["backward_restarts"] += 1
            self._start(ordinal)
        elif self._process is None or self._next is None:
            self._start(ordinal)
        elif ordinal - self._next > self.max_forward_gap:
            self._stats["gap_restarts"] += 1
            self._start(ordinal)
        try:
            while self._next <= ordinal:
                raw = self._read_bytes(self.frame_bytes)
                if len(raw) != self.frame_bytes:
                    raise ValueError("Sequential video ended before verified presentation index")
                self._stats["frames_read"] += 1
                self._last, self._last_index = raw, self._next
                self._next += 1
                self.check_unchanged()
            if ordinal == self.video.frame_count - 1:
                if self._read_bytes(1):
                    raise ValueError("Sequential video emitted more frames than verified presentation index")
                self._stop(verify=True, completed=True)
                self._stats["completed_streams"] += 1
            return Image.frombytes("RGB", (self.video.width, self.video.height), self._last)
        except BaseException:
            if not self.failed:
                self._abort()
            raise
