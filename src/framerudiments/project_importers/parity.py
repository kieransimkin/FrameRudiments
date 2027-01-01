"""Exact decoded comparison of explicitly prepared RGB PNG and PCM WAV evidence."""
from fractions import Fraction
import hashlib
from pathlib import Path
import wave

from PIL import Image

from . import digest


def _frames(folder):
    folder = Path(folder)
    paths = sorted(folder.glob("*.png"))
    if not paths or len(paths) > 240000:
        raise ValueError("Expected 1..240000 sequential PNG frames")
    if [p.name for p in paths] != [f"{i:08d}.png" for i in range(len(paths))]:
        raise ValueError("Frames must use contiguous zero-based eight-digit names")
    return paths


def _pixels(path):
    with Image.open(path) as image:
        if image.format != "PNG" or image.mode != "RGB" or image.n_frames != 1:
            raise ValueError("Parity evidence requires RGB8 single-frame PNGs")
        if image.width * image.height > 7680 * 7680:
            raise ValueError("Parity image exceeds pixel limit")
        return image.size, image.tobytes()


def _audio(path):
    h = hashlib.sha256()
    with wave.open(str(path), "rb") as stream:
        format_info = [stream.getframerate(), stream.getnchannels(),
                       stream.getsampwidth(), stream.getnframes()]
        length = 0
        while block := stream.readframes(65536):
            h.update(block)
            length += len(block)
        if length != format_info[1] * format_info[2] * format_info[3]:
            raise ValueError("Truncated WAV evidence")
    return {"format": format_info, "samples_sha256": h.hexdigest(), "file_sha256": digest(path)}


def compare(reference_frames, candidate_frames, reference_audio, candidate_audio,
            *, reference_fps, candidate_fps):
    """Compare every decoded frame and sample, without alignment or tolerance."""
    rates = [Fraction(reference_fps), Fraction(candidate_fps)]
    if any(not 0 < rate <= 120 for rate in rates):
        raise ValueError("Invalid frame rate")
    ref, cand = _frames(reference_frames), _frames(candidate_frames)
    first_difference = None
    mismatched = 0
    hashes = [hashlib.sha256(), hashlib.sha256()]
    for i in range(max(len(ref), len(cand))):
        values = []
        for paths, h in zip((ref, cand), hashes):
            value = _pixels(paths[i]) if i < len(paths) else None
            if value is not None:
                size, pixels = value
                h.update(f"{i}:{size[0]}:{size[1]}:".encode())
                h.update(hashlib.sha256(pixels).digest())
            values.append(value)
        if values[0] != values[1]:
            mismatched += 1
            if first_difference is None:
                first_difference = i
    audio = [_audio(p) for p in (reference_audio, candidate_audio)]
    audio_equal = all(audio[0][k] == audio[1][k] for k in ("format", "samples_sha256"))
    return {"schema": "framerudiments.decoded-parity.v1",
            "status": "exact-decoded-match" if not mismatched and rates[0] == rates[1] and audio_equal
            else "different", "fps": [str(rate) for rate in rates], "frame_counts": [len(ref), len(cand)],
            "mismatched_frames": mismatched, "first_difference": first_difference,
            "decoded_frame_sha256": [h.hexdigest() for h in hashes],
            "audio_equal": audio_equal, "audio": audio,
            "scope": "Prepared RGB8 frames on caller-declared CFR grids and PCM samples only; "
                     "container timestamps, colour metadata, and source provenance require separate evidence"}
