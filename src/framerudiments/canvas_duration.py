"""Trim MP4 Canvas presentation metadata without changing encoded samples.

The last coded 60 fps frame can extend beyond a sample-exact audio loop. A
single video edit presents only the requested interval; media timing and AAC
priming edits remain intact. Only ordinary, unfragmented native MP4s qualify.
"""

import math
from pathlib import Path
import struct


def _boxes(data, start, end):
    while start < end:
        if start + 8 > end:
            raise ValueError("Truncated MP4 box header")
        size, kind = struct.unpack_from(">I4s", data, start)
        header = 8
        if size == 1:
            if start + 16 > end:
                raise ValueError("Truncated extended MP4 box")
            size = struct.unpack_from(">Q", data, start + 8)[0]
            header = 16
        elif size == 0:
            size = end - start
        if size < header or start + size > end:
            raise ValueError("Invalid MP4 box extent")
        yield kind, start + header, start + size
        start += size


def _child(data, start, end, kind):
    found = [(p, e) for k, p, e in _boxes(data, start, end) if k == kind]
    if len(found) != 1:
        raise ValueError(f"Expected one {kind!r} box")
    return found[0]


def _field(data, start, end, offsets):
    if start >= end or data[start] not in (0, 1):
        raise ValueError("Unsupported MP4 metadata version")
    relative, size = offsets[data[start]]
    pos = start + relative
    if pos + size > end:
        raise ValueError("Truncated MP4 duration field")
    return pos, size, int.from_bytes(data[pos:pos + size], "big")


def align_canvas_duration(path, seconds):
    """Shorten the native video edit to audio duration, then write one moov.

    Validate every edit before writing. Box lengths, sample tables, media
    timescales, compressed packets and audio tracks are never modified.
    Movie-timescale quantisation is reported, rather than hidden.
    """
    seconds = float(seconds)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Canvas duration must be finite and positive")
    path = Path(path)
    with path.open("r+b") as stream:
        length = stream.seek(0, 2)
        cursor, movies = 0, []
        while cursor < length:
            stream.seek(cursor)
            head = stream.read(16)
            if len(head) < 8:
                raise ValueError("Truncated MP4 header")
            size, kind = struct.unpack_from(">I4s", head)
            header = 8
            if size == 1:
                if len(head) < 16:
                    raise ValueError("Truncated extended MP4 header")
                size, header = struct.unpack_from(">Q", head, 8)[0], 16
            elif size == 0:
                size = length - cursor
            if size < header or cursor + size > length:
                raise ValueError("Invalid MP4 top-level extent")
            if kind == b"moof":
                raise ValueError("Fragmented MP4 is not a native Canvas candidate")
            if kind == b"moov":
                movies.append((cursor, size, header))
            cursor += size
        if len(movies) != 1 or movies[0][1] > 64 * 1024 * 1024:
            raise ValueError("Expected one bounded MP4 movie box")
        location, size, header = movies[0]
        stream.seek(location)
        original = stream.read(size)
        data = bytearray(original)
        mh, me = _child(data, header, size, b"mvhd")
        _, _, scale = _field(data, mh, me, ((12, 4), (20, 4)))
        mp, ms, movie_duration = _field(data, mh, me, ((16, 4), (24, 8)))
        if not scale:
            raise ValueError("Invalid movie timescale")
        target = round(seconds * scale)
        if target <= 0:
            raise ValueError("Canvas duration is below movie precision")
        edits, retained, videos = [], [], 0
        for kind, start, end in _boxes(data, header, size):
            if kind != b"trak":
                continue
            th, te = _child(data, start, end, b"tkhd")
            tp, ts, duration = _field(data, th, te, ((20, 4), (28, 8)))
            md, mde = _child(data, start, end, b"mdia")
            hd, he = _child(data, md, mde, b"hdlr")
            if hd + 12 > he:
                raise ValueError("Truncated media handler")
            if data[hd + 8:hd + 12] != b"vide":
                retained.append(duration)
                continue
            videos += 1
            ed, ede = _child(data, start, end, b"edts")
            el, ele = _child(data, ed, ede, b"elst")
            ep, es, segment = _field(data, el, ele, ((8, 4), (8, 8)))
            if el + 8 > ele or int.from_bytes(data[el + 4:el + 8], "big") != 1:
                raise ValueError("Canvas video requires one media edit")
            if ele != ep + 2 * es + 4:
                raise ValueError("Invalid video edit extent")
            media_time = int.from_bytes(data[ep + es:ep + 2 * es], "big", signed=True)
            rate = data[ep + 2 * es:ele]
            if media_time < 0 or rate != b"\x00\x01\x00\x00":
                raise ValueError("Canvas video requires an ordinary forward media edit")
            if target > duration or target > segment:
                raise ValueError("Canvas presentation cannot extend coded video")
            edits.extend([(tp, ts, duration, target), (ep, es, segment, target)])
        if videos != 1:
            raise ValueError("Canvas candidate requires one video track")
        new_movie = max([target, *retained])
        if new_movie > movie_duration:
            raise ValueError("Canvas presentation cannot extend the movie")
        edits.append((mp, ms, movie_duration, new_movie))
        for pos, width, before, after in edits:
            data[pos:pos + width] = after.to_bytes(width, "big")
        if bytes(data) != original:
            stream.seek(location)
            stream.write(data)
            stream.flush()
    return {
        "requested_seconds": seconds, "movie_timescale": scale,
        "video_presentation_seconds": target / scale,
        "quantisation_seconds": target / scale - seconds,
        "movie_presentation_seconds": new_movie / scale,
        "media_samples_unchanged": True,
        "edits": [{"offset": location + p, "bytes": w, "before": b, "after": a}
                  for p, w, b, a in edits],
    }
