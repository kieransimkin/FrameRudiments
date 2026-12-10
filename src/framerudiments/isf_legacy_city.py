"""Compatibility for the reviewed City Lights fragment and vertex pair."""

import hashlib
import re

from .isf_compat import desktop_fragment


FRAGMENT_SHA256 = "9a5cf9ad9dd48d780021bc5938b7c84a93c6b59f27f46b440726f1bf0f76d77d"
VERTEX_SHA256 = "53f73500fdfcc163eb836fcd129113a8d8f780cd17b93c29cb008fa785ad2696"

# Match only the first pass's duplicate description, keeping the later value
# and leaving strict duplicate validation in place for every other field.
_DUPLICATE = re.compile(
    r'("TARGET":\s*"edges",\s*)"DESCRIPTION":\s*"PASSINDEX is 0",\s*'
    r'(?="DESCRIPTION":\s*"Pass 0")'
)

_VERTEX_PRELUDE = """#version 330
uniform vec2 RENDERSIZE;
uniform int PASSINDEX;
uniform float blurAmount;
out vec2 isf_FragNormCoord;

void isf_vertShaderInit() {
    const vec2 corners[6] = vec2[6](
        vec2(-1.0, -1.0), vec2(1.0, -1.0), vec2(-1.0, 1.0),
        vec2(-1.0, 1.0), vec2(1.0, -1.0), vec2(1.0, 1.0));
    vec2 p = corners[gl_VertexID];
    isf_FragNormCoord = p * 0.5 + 0.5;
    gl_Position = vec4(p, 0.0, 1.0);
}
"""


def clean_header(text: str) -> str:
    """Resolve the one duplicate descriptive key in the pinned header."""
    cleaned, count = _DUPLICATE.subn(r"\1", text)
    if count != 1:
        raise ValueError("unexpected City Lights duplicate metadata layout")
    return cleaned


def vertex_source(raw: bytes) -> str:
    """Run the original companion calculations on the host fullscreen quad."""
    if hashlib.sha256(raw).hexdigest() != VERTEX_SHA256:
        raise ValueError("unexpected City Lights vertex source digest")
    body, _ = desktop_fragment(raw.decode("utf-8"), reserved=())
    return _VERTEX_PRELUDE + body


def _adapt(body: str) -> str:
    body, _ = desktop_fragment(body, reserved=())
    return body


PROFILES = {
    FRAGMENT_SHA256: (
        "City Lights.fs",
        _adapt,
        "Keep the last duplicate DESCRIPTION and preserve the pinned vertex "
        "varyings and all eight ordered passes.",
        # Pass 1 always uses radius 1. Passes 2 and 3 truncate the metadata
        # control (1..15) to an integer; the center plus 15 steps takes at
        # most 16 iterations and reads up to 31 texels.
        16,
    ),
}
