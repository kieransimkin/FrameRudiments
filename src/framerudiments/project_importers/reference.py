"""Read-only container metadata audit; never a decoded parity claim."""
from fractions import Fraction
from hashlib import sha256
from math import ceil, floor
import json
from pathlib import Path
import subprocess


_ENTRIES = ("stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,"
            "time_base,start_pts,duration_ts,nb_frames,sample_rate,channels,pix_fmt,color_space,"
            "color_range,color_primaries,color_transfer:format=duration,size")


def _ratio(value):
    try:
        return Fraction(value)
    except (ValueError, TypeError, ZeroDivisionError):
        return None


def _integer(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def reference_metadata(path, ffprobe="ffprobe"):
    """Read nominated existing reference only; no decoding or media temp files."""
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm"}:
        raise ValueError("Expected an existing MP4, MOV, MKV or WebM reference file")
    result = subprocess.run([str(ffprobe), "-v", "error", "-protocol_whitelist", "file,pipe",
                             "-show_entries", _ENTRIES, "-of", "json", str(path)],
                            capture_output=True, timeout=30, check=False)
    if result.returncode or len(result.stdout) > 1_000_000:
        raise ValueError("FFprobe could not inspect the nominated reference")
    return json.loads(result.stdout)


def audit_reference(inventory, probe):
    streams = probe.get("streams", [])
    vf = [s for s in streams if s.get("codec_type") == "video"]
    af = [s for s in streams if s.get("codec_type") == "audio"]
    fps = Fraction(*inventory["fps"])
    expected = Fraction(inventory["duration_ticks"], inventory["ticks_per_second"])
    findings = {
        "status": "metadata-only", "output_parity": "unverified", "video_stream_count": len(vf),
        "audio_stream_count": len(af), "project_duration_seconds_ratio": [expected.numerator, expected.denominator],
        "project_fps": inventory["fps"], "project_resolution": inventory["resolution"],
        "project_sample_rate": inventory.get("sample_rate"), "reference_streams": streams,
    }
    if len(vf) == 1:
        v = vf[0]
        count = _integer(v.get("nb_frames"))
        rate = _ratio(v.get("avg_frame_rate"))
        duration_ticks = _integer(v.get("duration_ts"))
        time_base = _ratio(v.get("time_base"))
        duration = None if time_base is None or duration_ticks is None else time_base * duration_ticks
        delta = None if duration is None else duration - expected
        findings.update({"canvas_matches": [v.get("width"), v.get("height")] == inventory["resolution"],
                         "average_fps_matches": rate == fps if rate is not None else None,
                         "reference_declared_frame_count": count,
                         "reference_duration_delta_seconds_ratio": None if delta is None else
                         [delta.numerator, delta.denominator]})
    if len(af) == 1:
        rate = _integer(af[0].get("sample_rate"))
        project_rate = inventory.get("sample_rate")
        findings["audio_sample_rate_matches"] = rate == project_rate if rate and project_rate else None
    return findings



def frame_grid_candidate(inventory,probe):
    """Metadata-backed floor/ceil output grid, without claiming decoded parity."""
    fps=Fraction(*inventory["fps"])
    authored=Fraction(inventory["duration_ticks"],inventory["ticks_per_second"])
    if authored<=0 or fps.denominator!=1 or not 1<=fps<=120:
        raise ValueError("Reference grid requires positive duration and native integer FPS")
    streams=probe.get("streams",[])
    if not isinstance(streams,list):
        raise ValueError("Invalid reference stream inventory")
    visual=[s for s in streams if s.get("codec_type")=="video"]
    if len(visual)!=1:
        raise ValueError("Reference grid requires exactly one video stream")
    row=visual[0]
    def exact_int(raw):
        if type(raw) is int or isinstance(raw,str) and raw.isascii() and raw.isdecimal():
            return int(raw)
        return None
    count=exact_int(row.get("nb_frames"))
    duration_ts=exact_int(row.get("duration_ts"))
    tb=_ratio(row.get("time_base"))
    if ([row.get("width"),row.get("height")]!=inventory["resolution"]
            or _ratio(row.get("avg_frame_rate"))!=fps or _ratio(row.get("r_frame_rate"))!=fps
            or exact_int(row.get("start_pts"))!=0 or count is None or not 1<=count<=10_000_000
            or duration_ts is None or tb is None or tb<=0 or tb*duration_ts!=Fraction(count)/fps):
        raise ValueError("Reference video metadata does not establish the original integer frame grid")
    expected=authored*fps
    if count not in (floor(expected),ceil(expected)):
        raise ValueError("Reference frame count differs from authored floor/ceil grid")
    evidence={"fps":int(fps),"resolution":inventory["resolution"],"frame_count":count,
              "video_time_base":str(tb),"start_pts":0,"duration_ts":duration_ts}
    digest=sha256(json.dumps(evidence,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"policy":"reference-metadata-floor-or-ceil","status":"metadata-only-output-parity-unverified",
            "authored_duration_ticks":inventory["duration_ticks"],"ticks_per_second":inventory["ticks_per_second"],
            "authored_frame_position":str(expected),"reference_frame_count":count,
            "reference_frame_duration_seconds":str(Fraction(count)/fps),
            "delta_frames":str(Fraction(count)-expected),"reference_video_metadata":evidence,
            "reference_grid_sha256":digest}
