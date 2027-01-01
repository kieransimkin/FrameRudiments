"""Exact-clock, full-canvas local video clips for the native compositor.

This first neutral layer deliberately does not infer scaling, color grading,
alpha, rotation, speed curves or audio. It uses the native VideoInput decoded
PTS index and one owned RGB frame rather than preparing PNG frame directories.
"""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil

from .io import fields
from .video_adapters import VideoInput, _rate
from .encoding import binaries, probe


@dataclass(frozen=True)
class ClipClock:
    ticks_per_second: int
    timeline_start: int
    timeline_end: int
    source_in: int
    source_out: int

    def __post_init__(self):
        values = (self.timeline_start, self.timeline_end, self.source_in, self.source_out)
        if type(self.ticks_per_second) is not int or not 1 <= self.ticks_per_second <= 1_000_000_000:
            raise ValueError("Clip clock needs a bounded positive integer ticks-per-second")
        if any(type(v) is not int or not 0 <= v <= self.ticks_per_second * 86400 for v in values):
            raise ValueError("Clip times must be bounded nonnegative integer ticks")
        if self.timeline_start >= self.timeline_end or self.source_in >= self.source_out:
            raise ValueError("Clip intervals must be nonempty")
        if self.timeline_end - self.timeline_start != self.source_out - self.source_in:
            raise ValueError("Native neutral clip requires exact 1x source duration")

    @property
    def begin(self):
        return Fraction(self.timeline_start, self.ticks_per_second)

    @property
    def end(self):
        return Fraction(self.timeline_end, self.ticks_per_second)

    @property
    def source_begin(self):
        return Fraction(self.source_in, self.ticks_per_second)

    @property
    def source_end(self):
        return Fraction(self.source_out, self.ticks_per_second)

    def frame_interval(self, fps):
        """Output sample instants in [start,end); preserve off-grid boundaries."""
        rate = _rate(fps)
        return ceil(self.begin * rate), ceil(self.end * rate)

    def source_time(self, frame, fps):
        if type(frame) is not int or frame < 0:
            raise ValueError("Output frame must be a nonnegative integer")
        t = Fraction(frame, 1) / _rate(fps)
        if not self.begin <= t < self.end:
            return None
        return self.source_begin + (t - self.begin)


def display_end(video, streams):
    """Use the selected video's exact container duration and start PTS.

    An absent duration proves no presentation beyond the last decoded PTS.
    Never extrapolate a last-frame interval from an average rate.
    """
    rows = [s for s in streams if s.get("index") == video.stream_index and s.get("codec_type") == "video"]
    if len(rows) != 1:
        raise ValueError("Cannot identify selected video stream extent")
    row = rows[0]
    if row.get("duration_ts") in (None, "N/A") or row.get("start_pts") in (None, "N/A"):
        return video.timestamps[-1], False
    if Fraction(row["time_base"]) != video.time_base:
        raise ValueError("Stream time base differs from decoded presentation index")
    end = (int(row["start_pts"]) + int(row["duration_ts"]) - video.pts[0]) * video.time_base
    if end <= video.timestamps[-1]:
        raise ValueError("Container duration does not cover decoded presentation index")
    return end, True


def source_frame(video, time, end, *, end_exclusive):
    """Floor PTS selection only over independently bounded source presentation."""
    if time is None:
        return None
    if time < 0 or time > end or (end_exclusive and time == end):
        raise ValueError("Requested clip sample lies outside the verified video extent")
    # The existing adapter's clamp is used only after the exact stream extent
    # check above, so the final decoded image may cover its actual display tail.
    return video.frame_at(time, policy="floor", boundary="clamp")


class VideoClipLayer:
    def __init__(self, project, cfg):
        fields(cfg, {"id", "type", "asset", "ticks_per_second", "timeline_start", "timeline_end",
                     "source_in", "source_out", "stream"}, "native video clip")
        self.project, self.cfg, self.id, self.motion = project, cfg, cfg["id"], None
        self.clock = ClipClock(*(cfg[k] for k in ("ticks_per_second", "timeline_start", "timeline_end",
                                                 "source_in", "source_out")))
        self.asset = project.ref(cfg["asset"])
        ffmpeg, ffprobe = binaries()
        self.ffmpeg = ffmpeg
        self.video = VideoInput.open(self.asset["path"], sha256=self.asset["sha256"],
                                     ffprobe=ffprobe, stream=cfg.get("stream", 0))
        if (self.video.width, self.video.height) != (project.width, project.height):
            raise ValueError("Neutral video clip needs exact full-canvas coded dimensions")
        streams = probe(self.video.path, ffprobe, timeout=30)["streams"]
        row = next(s for s in streams if s["index"] == self.video.stream_index)
        if any(float(side.get("rotation", 0)) != 0 for side in row.get("side_data_list", [])):
            raise ValueError("Neutral video clip does not map display rotation")
        self.end, self.exclusive = display_end(self.video, streams)
        first, stop = self.clock.frame_interval(project.fps)
        if first >= stop or stop > project.frame_count:
            raise ValueError("Video clip must cover output frames within the native programme")
        if self.clock.source_end > self.end and self.exclusive:
            raise ValueError("Video source trim exceeds the verified display extent")
        for n in (first, stop - 1):
            source_frame(self.video, self.clock.source_time(n, project.fps), self.end,
                         end_exclusive=self.exclusive)
        self.bounds = (0, 0, project.width, project.height)
        self.reader = self.video.sequential_reader(ffmpeg=self.ffmpeg)
        self._last_index = None
        self._image = None
        self.frame_report = None
        self.evidence = {"source": self.video.document(), "selection": "floor-presentation",
                         "clock": {k: cfg[k] for k in ("ticks_per_second", "timeline_start", "timeline_end",
                                                        "source_in", "source_out")},
                         "output_frame_interval": [first, stop], "display_end": str(self.end),
                         "display_end_exclusive": self.exclusive}

    def before_draw(self, frame):
        """Release inactive decoders even if native layer pixels are cache hits."""
        if self.clock.source_time(frame, self.project.fps) is None:
            if self._last_index is not None:
                try:
                    self.reader.reset()
                finally:
                    self._image.close()
                    self._image = None
                    self._last_index = None
            self.frame_report = None
        else:
            self.reader.check_unchanged()

    def draw(self, image, ctx):
        self.before_draw(ctx.frame)
        time = self.clock.source_time(ctx.frame, self.project.fps)
        index = source_frame(self.video, time, self.end, end_exclusive=self.exclusive)
        if index is None:
            return None
        if index != self._last_index:
            with self.reader.read(index) as raw:
                converted = raw.convert("RGBA")
            if self._image is not None:
                self._image.close()
            self._image, self._last_index = converted, index
        else:
            self.reader.check_unchanged()
        image.alpha_composite(self._image, (0, 0))
        self.frame_report = {"source_time": str(time), "source_frame": index,
                             "source_pts": self.video.pts[index]}
        return self.bounds

    def close(self):
        try:
            self.reader.close()
        finally:
            if self._image is not None:
                self._image.close()
                self._image = None
            self._last_index = None
