"""Selected embedded audio source provenance, synthetic PCM only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from framerudiments.audio_decode import prepare_decoded_audio, verify_decoded_audio
from framerudiments.io import sha256
from framerudiments.project_importers.__main__ import main
from framerudiments.project_importers.filmora_audio_streams import SCHEMA
from framerudiments.project_importers import importer_for
from test_project_importers import fixture, wav


def tool(name):
    path=os.environ.get("FRAMERUDIMENTS_"+name.upper()) or shutil.which(name)
    if not path:
        pytest.skip(name+" unavailable")
    return path


def file_ref(path):
    return {"path":str(path),"sha256":sha256(path)}


def test_selected_embedded_stream_end_to_end(tmp_path,capsys):
    source,media=fixture(tmp_path)
    first=tmp_path/"first.wav"
    second=tmp_path/"second.wav"
    wav(first,300)
    wav(second,-900)
    container=tmp_path/"streams.mkv"
    ffmpeg,ffprobe=tool("ffmpeg"),tool("ffprobe")
    subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i","color=c=black:s=32x32:r=25:d=0.08",
                    "-i",str(first),"-i",str(second),"-map","0:v","-map","1:a","-map","2:a",
                    "-c:v","ffv1","-c:a","pcm_s16le",str(container)],check=True,timeout=30)
    output=tmp_path/"prepared"
    # Explicit selection by absolute container stream index, not guessed from Filmora token.
    assert main(["prepare-audio-source",str(container),"--output",str(output),"--stream-index","2",
                 "--ffmpeg",ffmpeg,"--ffprobe",ffprobe,"--max-bytes",str(1024**2)])==0
    capsys.readouterr()
    receipt_ref=file_ref(output/"decode.json")
    _,_,decoded,receipt=verify_decoded_audio(receipt_ref,tmp_path,original=file_ref(container))
    assert receipt["stream"]["index"]==2 and receipt["decoded"]["sample_count"]==3840
    assert Path(decoded["path"]).is_file()
    media["sound"]=container
    strict=importer_for(source).compile(source,media)
    assert strict.blockers
    binding={"source_uuid":"sound","filmora_stream_id":1,"container_stream_index":2,"decode_receipt":receipt_ref}
    mapping=tmp_path/"bindings.json"
    mapping.write_text(json.dumps({"schema":SCHEMA,"bindings":[binding]}),encoding="utf-8")
    layout="observed-pcm-mono-float-v1"
    from framerudiments.project_importers.filmora_audio_streams import stream_bindings,resolve_stream
    with pytest.raises(ValueError,match="declared stream"):
        resolve_stream(stream_bindings(mapping),"sound",1,file_ref(container),
                       {"audStreamInfo":[{"audStreamId":1,"sampleRate":44100,"channels":1}]})
    plan=importer_for(source).compile(source,media,audio_layout_profile=layout,audio_stream_map=mapping)
    assert not plan.blockers
    assert plan.audio_mix["clips"][0]["decode_receipt"]["sha256"]==receipt_ref["sha256"]
    media_map=tmp_path/"media.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"native"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),
                 "--audio-layout-profile",layout,"--audio-stream-map",str(mapping)])==0
    capsys.readouterr()
    with wave.open(str(out/"audio-mix.wav"),"rb") as stream:
        assert stream.getparams()[:4]==(1,4,48000,3840)
        assert stream.readframes(3840)==(-900*65536).to_bytes(4,"little",signed=True)*3840
    from framerudiments.project import Project
    p=Project.load(out/"project.json")
    assert any(r["sha256"]==sha256(container) for r in p.provenance_inputs)
    # Wrong selected stream binding and changed original both fail closed.
    binding["container_stream_index"]=1
    mapping.write_text(json.dumps({"schema":SCHEMA,"bindings":[binding]}),encoding="utf-8")
    assert importer_for(source).compile(source,media,audio_layout_profile=layout,audio_stream_map=mapping).blockers
    with container.open("ab") as handle:
        handle.write(b"changed")
    with pytest.raises(ValueError):
        Project.load(out/"project.json")


def test_non_audio_selection_rejected_before_output(tmp_path):
    source=tmp_path/"video.mkv"
    ffmpeg,ffprobe=tool("ffmpeg"),tool("ffprobe")
    subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i","color=c=black:s=32x32:d=0.04",
                    "-c:v","ffv1",str(source)],check=True,timeout=30)
    output=tmp_path/"blocked"
    with pytest.raises(ValueError,match="not audio"):
        prepare_decoded_audio(source,output,stream_index=0,ffmpeg=ffmpeg,ffprobe=ffprobe,max_bytes=1024**2)
    assert not output.exists()
