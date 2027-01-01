"""Read the observed v5 Filmora static IVOS alpha mask, bounded and in-memory."""
from hashlib import sha256
import re
import struct
from zipfile import ZipFile
import zlib

MAX_MASK_BYTES=32*1024*1024
GUID=b"992F8FAF-4785-4962-9EB2-4B653B748146"


def decode_ivos(archive_path,mask_path):
    match=re.fullmatch(r"%Anonymous_dir%/Anon/Extra/([0-9a-f]{32})\.ivos",mask_path if isinstance(mask_path,str) else "")
    if not match:
        raise ValueError("Mask must identify an exact in-project IVOS member")
    identifier=match.group(1)
    member=f"ProjectFolder/Anon/Extra/{identifier}.ivos"
    with ZipFile(archive_path) as archive:
        entries=[i for i in archive.infolist() if i.filename==member]
        if len(entries)!=1 or not 128<=entries[0].file_size<=MAX_MASK_BYTES:
            raise ValueError("Missing, duplicate or oversized IVOS asset")
        raw=archive.read(entries[0])
    if (len(raw)<128 or raw[:4]!=b"\x05\0\0\0" or raw[4:40]!=GUID or raw[40:44]!=b"\x20\0\0\0"
            or raw[44:76]!=identifier.encode("ascii") or raw[76:80]!=b"\x01\0\0\0"):
        raise ValueError("Unmapped static IVOS header")
    offset_a,offset_b,flag,w,h,stride,length=struct.unpack("<7I",raw[80:108])
    if (offset_a or offset_b or flag not in (0,1) or not 1<=w<=stride<=8192 or not 1<=h<=8192
            or stride*h>MAX_MASK_BYTES or length<1 or 108+length+20!=len(raw)
            or raw[-20:]!=b"\x01\0\0\0"+b"\0"*16):
        raise ValueError("Unmapped IVOS mask geometry or footer")
    dec=zlib.decompressobj()
    try:
        data=dec.decompress(raw[108:108+length],stride*h+1)
    except zlib.error as exc:
        raise ValueError("Corrupt IVOS compressed mask") from exc
    if len(data)!=stride*h or not dec.eof or dec.unused_data or dec.unconsumed_tail:
        raise ValueError("IVOS decoded extent differs from declared stride")
    pixels=b"".join(data[y*stride:y*stride+w] for y in range(h)) if stride!=w else data
    return pixels,{"member":member,"member_sha256":sha256(raw).hexdigest(),"alpha_sha256":sha256(pixels).hexdigest(),
                   "width":w,"height":h,"stride":stride,"flag":flag,"decoded_bytes":len(pixels),
                   "layout":"observed-v5-single-static-luma-mask","source_parity":"unverified"}
