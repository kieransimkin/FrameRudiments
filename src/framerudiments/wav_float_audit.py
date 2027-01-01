"""Bounded raw RIFF float-WAV inspection for source audits, not conversion."""
from dataclasses import dataclass
from pathlib import Path
import struct


@dataclass(frozen=True)
class FloatWav:
    path: Path
    rate: int
    channels: int
    width: int
    frames: int
    data_start: int

    @classmethod
    def open(cls, path):
        path = Path(path)
        with path.open("rb") as file:
            head = file.read(12)
            if len(head) != 12 or head[:4] != b"RIFF" or head[8:] != b"WAVE":
                raise ValueError("Expected bounded little-endian RIFF float WAV")
            end = 8 + struct.unpack_from("<I", head, 4)[0]
            if end > path.stat().st_size or end < 12:
                raise ValueError("Invalid RIFF extent")
            fmt = data = None
            for _ in range(4096):
                if file.tell() == end:
                    break
                raw = file.read(8)
                if len(raw) != 8:
                    raise ValueError("Truncated RIFF chunk")
                tag, size = struct.unpack("<4sI", raw)
                start = file.tell()
                stop = start + size + (size & 1)
                if stop > end:
                    raise ValueError("RIFF chunk exceeds declared extent")
                if tag == b"fmt ":
                    if fmt is not None or not 16 <= size <= 4096:
                        raise ValueError("Invalid or duplicate RIFF format chunk")
                    raw_fmt = file.read(size)
                    fmt = struct.unpack_from("<HHIIHH",raw_fmt)
                    if fmt[0]==0xfffe:
                        # WAVE_FORMAT_EXTENSIBLE with the IEEE_FLOAT subformat,
                        # standard mono/stereo or unspecified channel mask only.
                        if (size<40 or struct.unpack_from("<H",raw_fmt,16)[0]<22
                                or raw_fmt[24:40]!=bytes.fromhex("0300000000001000800000aa00389b71")
                                or struct.unpack_from("<H",raw_fmt,18)[0]!=fmt[5]
                                or struct.unpack_from("<I",raw_fmt,20)[0] not in (0,4 if fmt[1]==1 else 3 if fmt[1]==2 else -1)):
                            raise ValueError("Unsupported extensible float WAV layout")
                        fmt=(3,*fmt[1:])
                elif tag == b"data":
                    if data is not None:
                        raise ValueError("Duplicate RIFF audio data chunk")
                    data = start, size
                file.seek(stop)
            else:
                raise ValueError("Too many RIFF chunks")
            if fmt is None or data is None:
                raise ValueError("Missing RIFF format or data chunk")
            code, channels, rate, bytes_per_sec, align, bits = fmt
            if code != 3 or bits not in (32, 64) or not 1 <= channels <= 8 or not 1 <= rate <= 768000:
                raise ValueError("Unsupported float WAV header; explicit conversion needed")
            width = bits // 8
            if align != width * channels or bytes_per_sec != align * rate or data[1] % align:
                raise ValueError("Float WAV sample alignment differs from header")
            return cls(path, rate, channels, width, data[1] // align, data[0])

    def read_block(self, start, count):
        if not 0 <= start <= start + count <= self.frames:
            raise ValueError("Float WAV block outside actual source extent")
        with self.path.open("rb") as file:
            file.seek(self.data_start + start * self.width * self.channels)
            return file.read(count * self.width * self.channels)
