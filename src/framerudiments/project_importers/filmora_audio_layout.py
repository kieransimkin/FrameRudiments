"""Explicit Filmora native PCM source-layout candidate.

The native mix owns PCM conversion; this adapter binds observed WAV headers
to its existing exact mono duplication and float32 quantization policies.
"""
from ..audio_mix import _source_header

PROFILE = "observed-pcm-mono-float-v1"
RATE_PROFILE = "native-bandlimited-source-rate-v1"


def source_layout(path, rate, channels, *, rate_profile=None):
    sr, ch, width, frames, fmt = _source_header(path)
    if sr!=rate and rate_profile!=RATE_PROFILE:
        raise ValueError("Audio source sample rate differs; explicit resampling required")
    if ch==channels:
        mapping="identity"
    elif ch==1 and channels==2:
        mapping="mono_duplicate"
    else:
        raise ValueError("Audio source channel layout differs; explicit mapping required")
    quantization="pcm32_nearest_away" if fmt=="float32" else "none"
    return {"channel_mapping":mapping,"float_quantization":quantization}, {
        "sample_rate":sr,"channels":ch,"sample_width":width,"source_samples":frames,
        "sample_format":fmt,"output_channels":channels,"output_sample_rate":rate,"channel_mapping":mapping,
        "float_quantization":quantization,"output_parity":"unverified"}
