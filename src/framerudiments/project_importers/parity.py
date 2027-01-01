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


SAMPLED_SCHEMA="framerudiments.sampled-frame-parity.v1"
MAX_SAMPLE_FRAMES=16


def _reference_rgb(path,frame,fps,time_base,size,ffmpeg):
    """Select the precise reference PTS, verify showinfo, and decode one RGB frame."""
    import re
    import subprocess
    target=Fraction(frame,fps)/time_base
    if target.denominator!=1:
        raise ValueError("Reference clock cannot represent the exact frame timestamp")
    # Seek a little before the requested PTS, retaining the original timestamps.
    # The filter still matches the exact integer PTS, not the seek approximation.
    seek=max(0,frame//fps-2)
    result=subprocess.run([str(ffmpeg),"-nostdin","-v","info","-protocol_whitelist","file,pipe",
        "-threads","1","-filter_threads","1","-copyts","-ss",str(seek),"-i",str(path),"-map","0:v:0",
        "-vf",f"select=eq(pts\\,{int(target)}),showinfo,format=rgb24","-frames:v","1","-fps_mode","passthrough",
        "-an","-sn","-dn","-c:v","rawvideo","-threads","1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],
        capture_output=True,timeout=120,check=False)
    log=result.stderr.decode("utf-8",errors="replace")
    pts=[int(q) for q in re.findall(r"Parsed_showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+)",log)]
    if result.returncode or pts!=[int(target)] or len(result.stdout)!=size[0]*size[1]*3:
        raise ValueError(f"Exact reference frame decode failed at ordinal {frame}; expected PTS {target}, got {pts}")
    return result.stdout,int(target)


def _rgb_metrics(reference,candidate):
    from PIL import ImageChops
    if reference.mode!="RGB" or candidate.mode!="RGB" or reference.size!=candidate.size:
        raise ValueError("Sampled comparison requires identical RGB canvas")
    pixels=reference.width*reference.height
    with ImageChops.difference(reference,candidate) as diff:
        h=diff.histogram()
        channels=[sum(i*h[offset+i] for i in range(256)) for offset in (0,256,512)]
        maximum=max(i%256 for i,value in enumerate(h) if value)
        with diff.getchannel("R") as r,diff.getchannel("G") as g,diff.getchannel("B") as b:
            with ImageChops.lighter(r,g) as rg,ImageChops.lighter(rg,b) as any_change:
                changed=pixels-any_change.histogram()[0]
    return {"changed_pixels":changed,"pixel_count":pixels,"mean_absolute_rgb_error":sum(channels)/(pixels*3),
            "max_absolute_channel_error":maximum,"exact_rgb_match":changed==0}


def compare_project_samples(project_path,reference_path,frames,*,ffmpeg="ffmpeg",ffprobe="ffprobe",before_frame=None):
    """Bounded native compositor comparison on an exact declared reference frame grid.

    This is diagnostic sampled visual evidence only, never full-output or audio parity.
    """
    from ..project import Project
    from ..compositor import Compositor
    from .reference import reference_metadata
    project_path=Path(project_path).resolve(strict=True)
    reference_path=Path(reference_path).resolve(strict=True)
    if (not isinstance(frames,(tuple,list)) or not 1<=len(frames)<=MAX_SAMPLE_FRAMES
            or any(type(i) is not int or i<0 for i in frames) or len(set(frames))!=len(frames)):
        raise ValueError("Sampled comparison requires 1..16 distinct nonnegative frame ordinals")
    project_digest=digest(project_path)
    reference_digest=digest(reference_path)
    project=Project.load(project_path)
    probe=reference_metadata(reference_path,ffprobe)
    rows=[r for r in probe["streams"] if r.get("codec_type")=="video"]
    if len(rows)!=1:
        raise ValueError("Sampled parity requires one video reference stream")
    row=rows[0]
    size=(project.width,project.height)
    fps=project.fps
    tb=Fraction(row["time_base"])
    if ((row.get("width"),row.get("height"))!=size or Fraction(row["avg_frame_rate"])!=fps
            or Fraction(row["r_frame_rate"])!=fps or int(row["start_pts"])!=0
            or int(row["nb_frames"])!=project.frame_count or tb<=0
            or tb*int(row["duration_ts"])!=Fraction(project.frame_count,fps)
            or max(frames)>=project.frame_count):
        raise ValueError("Sampled parity requires exact project/reference canvas, frame grid and requested ordinals")
    if before_frame is not None:
        before_frame()
    comp=Compositor(project,layer_cache=False)
    result=[]
    try:
        project.verify_inputs()
        for frame in frames:
            if before_frame is not None:
                before_frame()
            raw,pts=_reference_rgb(reference_path,frame,fps,tb,size,ffmpeg)
            ref_sha=hashlib.sha256(raw).hexdigest()
            with Image.frombytes("RGB",size,raw) as reference:
                del raw
                with comp.frame(frame)[0] as candidate:
                    if candidate.mode!="RGB" or candidate.size!=size:
                        raise ValueError("Unexpected native candidate RGB canvas")
                    metrics=_rgb_metrics(reference,candidate)
                    result.append({"frame":frame,"reference_pts":pts,"reference_rgb_sha256":ref_sha,
                        "candidate_rgb_sha256":hashlib.sha256(candidate.tobytes()).hexdigest(),**metrics})
        project.verify_inputs()
    finally:
        comp.close()
    if digest(project_path)!=project_digest or digest(reference_path)!=reference_digest:
        raise ValueError("Sampled parity source changed during comparison")
    return {"schema":SAMPLED_SCHEMA,"status":"sampled-exact" if all(q["exact_rgb_match"] for q in result) else "sampled-different",
        "project_sha256":project_digest,"reference_sha256":reference_digest,"fps":fps,"canvas":list(size),
        "reference_time_base":str(tb),"project_frame_count":project.frame_count,"reference_video_metadata":row,
        "frames":result,"full_output_parity":"unverified","audio_parity":"unverified"}
