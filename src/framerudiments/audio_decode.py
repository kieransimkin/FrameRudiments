"""Bounded local selected-stream PCM preparation and provenance verification."""
from pathlib import Path
import json
import shutil
import subprocess

from .io import file_ref, sha256, read_json
from .wav_float_audit import FloatWav

SCHEMA="framerudiments.decoded-audio-source.v1"
POLICY="selected-native-rate-layout-float32-first-decoded-sample-v1"
MAX_BYTES=1024**3
CONTAINERS={".mp4",".mkv",".mov",".webm",".mp3"}


def _pin(path):
    path=Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Audio source must be an existing regular local file")
    return {"path":str(path),"sha256":sha256(path)}


def _tool(executable):
    path=shutil.which(str(executable))
    if path is None:
        raise ValueError("Audio preparation requires the specified FFmpeg tools")
    result=subprocess.run([path,"-version"],capture_output=True,text=True,timeout=15,check=False)
    if result.returncode or not result.stdout:
        raise ValueError("Audio preparation could not identify the specified FFmpeg tool")
    first=result.stdout.splitlines()[0]
    return path,{"version":first}


def _probe(path, ffprobe, index):
    command=[ffprobe,"-v","error","-protocol_whitelist","file,pipe","-show_entries",
             "stream=index,codec_type,codec_name,sample_rate,channels,channel_layout,time_base,start_pts,duration_ts",
             "-of","json",str(path)]
    result=subprocess.run(command,capture_output=True,timeout=30,check=False)
    if result.returncode or len(result.stdout)>1_000_000:
        raise ValueError("Embedded audio stream inventory exceeds bound")
    rows=json.loads(result.stdout)["streams"]
    matches=[s for s in rows if s.get("index")==index and s.get("codec_type")=="audio"]
    if len(matches)!=1:
        raise ValueError("Explicit container stream index is not audio")
    row=matches[0]
    rate=int(row["sample_rate"])
    channels=row["channels"]
    layout=row.get("channel_layout")
    if not 1<=rate<=192000 or type(channels) is not int or channels not in (1,2):
        raise ValueError("Embedded stream rate or channels unsupported")
    if layout not in (None,"unknown","mono" if channels==1 else "stereo"):
        raise ValueError("Embedded audio layout needs an explicit native channel mapping")
    return row,rate,channels


def prepare_decoded_audio(source, output, *, stream_index, ffmpeg="ffmpeg", ffprobe="ffprobe",
                          max_bytes=256*1024**2):
    """Explicit local decode to one reusable float WAV; no resampling or padding."""
    if type(stream_index) is not int or not 0<=stream_index<=4095:
        raise ValueError("Explicit absolute nonnegative stream index required")
    if type(max_bytes) is not int or not 1024**2<=max_bytes<=MAX_BYTES:
        raise ValueError("Invalid decoded audio size bound")
    source=_pin(source)
    if Path(source["path"]).suffix.lower() not in CONTAINERS:
        raise ValueError("Expected a nominated local video container or MP3 audio")
    ffmpeg,encoder=_tool(ffmpeg)
    ffprobe,probe_tool=_tool(ffprobe)
    stream,rate,channels=_probe(source["path"],ffprobe,stream_index)
    output=Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("Decoded audio output needs a new directory")
    if shutil.disk_usage(output.parent).free<max_bytes+64*1024**2:
        raise ValueError("Insufficient space for bounded decoded audio")
    output.mkdir()
    wav=output/"decoded.wav"
    receipt_path=output/"decode.json"
    try:
        args=[ffmpeg,"-nostdin","-hide_banner","-loglevel","error","-n",
              "-protocol_whitelist","file,pipe","-threads","1","-i",source["path"],
              "-map",f"0:{stream_index}","-vn","-sn","-dn","-map_metadata","-1","-map_chapters","-1",
              "-c:a","pcm_f32le","-rf64","never","-fs",str(max_bytes),str(wav)]
        result=subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=180,check=False)
        if result.returncode or not wav.is_file() or wav.stat().st_size>=max_bytes-65536:
            raise ValueError("Selected audio decode failed or reached explicit output size bound")
        actual=FloatWav.open(wav)
        if (actual.rate,actual.channels,actual.width)!=(rate,channels,4) or actual.frames<1:
            raise ValueError("Decoded audio header differs from selected native rate/layout")
        if sha256(source["path"])!=source["sha256"]:
            raise ValueError("Original container changed during selected-stream decode")
        receipt={"schema":SCHEMA,"policy":POLICY,"original":source,"stream":stream,"ffmpeg":encoder,
                 "ffprobe":probe_tool,"decoded":{**_pin(wav),"sample_rate":rate,"channels":channels,
                 "sample_width":4,"sample_count":actual.frames,"sample_format":"float32"},
                 "output_parity":"unverified"}
        receipt_path.write_text(json.dumps(receipt,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        return receipt,receipt_path
    except BaseException:
        for path in (receipt_path,wav):
            path.unlink(missing_ok=True)
        output.rmdir()
        raise


def verify_decoded_audio(reference, base, *, original=None, prepared=None):
    ref=file_ref(reference,base)
    receipt=read_json(ref["path"])
    if receipt.get("schema")!=SCHEMA or receipt.get("policy")!=POLICY:
        raise ValueError("Invalid selected-stream decode receipt")
    root=Path(ref["path"]).parent
    origin=file_ref(receipt["original"],root)
    if Path(origin["path"]).suffix.lower() not in CONTAINERS:
        raise ValueError("Invalid selected-stream original container")
    if original is not None and original["sha256"]!=origin["sha256"]:
        raise ValueError("Selected-stream decode receipt does not bind mapped original")
    decoded=receipt["decoded"]
    wave_ref=file_ref({k:decoded[k] for k in ("path","sha256")},root)
    if prepared is not None and wave_ref["sha256"]!=prepared["sha256"]:
        raise ValueError("Selected-stream decode receipt does not bind prepared WAV")
    wav=FloatWav.open(wave_ref["path"])
    row=receipt["stream"]
    if (row.get("codec_type")!="audio" or type(row.get("index")) is not int or not 0<=row["index"]<=4095
            or (wav.rate,wav.channels,wav.width,wav.frames)!=(decoded["sample_rate"],decoded["channels"],
                                        decoded["sample_width"],decoded["sample_count"])
            or decoded["sample_format"]!="float32" or wav.width!=4 or wav.frames<1
            or int(row["sample_rate"])!=wav.rate or row["channels"]!=wav.channels):
        raise ValueError("Decoded audio receipt does not match exact native stream format")
    return (*({k:r[k] for k in ("path","sha256")} for r in (ref,origin,wave_ref)),receipt)
