"""Presentation edits retain compressed media and the 60 fps sample clock."""

import shutil
import struct
import subprocess

import pytest

from framerudiments.canvas_duration import align_canvas_duration


def box(kind, payload):
    return struct.pack(">I4s", len(payload) + 8, kind) + payload


def fixture(version=0, *, edits=1, media_time=2, audio_duration=1020):
    width = 8 if version else 4
    mv = bytearray(32 if version else 24)
    mv[0] = version
    scale_pos, duration_pos = (20, 24) if version else (12, 16)
    mv[scale_pos:scale_pos + 4] = (1000).to_bytes(4, "big")
    mv[duration_pos:duration_pos + width] = (1034).to_bytes(width, "big")

    def track(handler, duration):
        tk = bytearray(36 if version else 28)
        tk[0] = version
        pos = 28 if version else 20
        tk[pos:pos + width] = duration.to_bytes(width, "big")
        hd = bytes(8) + handler
        el = bytes([version, 0, 0, 0]) + edits.to_bytes(4, "big")
        el += duration.to_bytes(width, "big") + media_time.to_bytes(width, "big", signed=True)
        el += b"\x00\x01\x00\x00"
        return box(b"trak", box(b"tkhd", tk) + box(b"mdia", box(b"hdlr", hd))
                   + box(b"edts", box(b"elst", el)))

    return (box(b"ftyp", b"isom") + box(b"mdat", bytes(range(256)) * 4)
            + box(b"moov", box(b"mvhd", mv) + track(b"vide", 1034) + track(b"soun", audio_duration)))


@pytest.mark.parametrize("version", [0, 1])
def test_aligns_video_edit_only_and_is_idempotent(tmp_path, version):
    path = tmp_path / "candidate.mp4"
    original = fixture(version)
    path.write_bytes(original)
    result = align_canvas_duration(path, 1.02)
    actual = path.read_bytes()
    assert len(actual) == len(original)
    assert result["video_presentation_seconds"] == 1.02
    assert result["quantisation_seconds"] == 0
    assert result["media_samples_unchanged"]
    assert len(result["edits"]) == 3
    allowed = set()
    for edit in result["edits"]:
        allowed.update(range(edit["offset"], edit["offset"] + edit["bytes"]))
    assert all(a == b or index in allowed for index, (a, b) in enumerate(zip(original, actual)))
    align_canvas_duration(path, 1.02)
    assert path.read_bytes() == actual


@pytest.mark.parametrize("kwargs,seconds", [({"edits": 2}, 1.02), ({"media_time": -1}, 1.02),
                                          ({}, 1.1), ({}, float("nan"))])
def test_refuses_unsupported_edits_without_writing(tmp_path, kwargs, seconds):
    path = tmp_path / "candidate.mp4"
    original = fixture(**kwargs)
    path.write_bytes(original)
    with pytest.raises(ValueError):
        align_canvas_duration(path, seconds)
    assert path.read_bytes() == original


def test_preserves_longer_audio_presentation(tmp_path):
    path = tmp_path / "candidate.mp4"
    path.write_bytes(fixture(audio_duration=1030))
    result = align_canvas_duration(path, 1.02)
    assert result["movie_presentation_seconds"] == 1.03


def test_real_ffmpeg_packets_and_frame_clock_are_unchanged(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("FFmpeg/ffprobe integration requires both executables")
    path = tmp_path / "candidate.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=64x64:rate=60:duration=1.033333333333",
                    "-f", "lavfi", "-i", "sine=sample_rate=44100:duration=1.02",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-movflags", "+faststart", str(path)], check=True)

    def packets(stream):
        return subprocess.check_output([ffmpeg, "-v", "error", "-i", str(path), "-map", stream,
                                        "-c", "copy", "-f", "hash", "-hash", "sha256", "-"])

    before = [packets("0:v:0"), packets("0:a:0")]
    align_canvas_duration(path, 1.02)
    assert [packets("0:v:0"), packets("0:a:0")] == before
    info = subprocess.check_output([ffprobe, "-v", "error", "-select_streams", "v:0",
                                    "-count_frames", "-show_entries", "stream=avg_frame_rate,nb_read_frames",
                                    "-show_entries", "format=duration", "-of", "json", str(path)], text=True)
    import json
    probe = json.loads(info)
    assert probe["streams"][0]["avg_frame_rate"] == "60/1"
    assert probe["streams"][0]["nb_read_frames"] == "62"
    assert float(probe["format"]["duration"]) == 1.02
