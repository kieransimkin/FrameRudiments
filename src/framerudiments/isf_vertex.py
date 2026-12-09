"""Exact-pin recognition for a fixed desktop ISF vertex adapter.

The supplied vertex bytes are evidence, never sent to the GPU compiler.
"""

from hashlib import sha256
from pathlib import Path
import re

MAX_VERTEX_BYTES = 16 * 1024
PINS = {
    # Shared by ten VIDVOX ISF-Files effects at 395072d48b3ce7351ccb20a5fda54470591324df.
    "28ef3314b843aeaccea752f74a8e9b41fe095c1bfdd875b32fb4079f7113b675": "clamped-neighbours-v1",
    "7ac3ed0d8dec33d6aa89e262514b823ae8c0d15f1f69264156b3d66dd6b362fc": "clamped-neighbours-v1",
    "5ad10607ff1b41253c534aa59e739c0798ed27836a1f485139848c770445b181": "clamped-neighbours-v1",
    "52b25d7448ca760a1e9348540c046dd7e2c486df8f539d96b5bc98a44d9ee9ab": "clamped-spread-v1",
    "0214ae716675bdd8cb536efbb7e8a26b924d20e97c77d3081ea8adaca7dfc66f": "morphology-neighbours-v1",
    "89d24abeafff871e3c7a874315f48080b533e87bbfb2ccca5492f42462afc561": "morphology-neighbours-v1",
    "4f58d394e64e9fdae7daba599fb82f54a522e197f57cde8854c564912767d3eb": "rotated-coordinates-v1",
    "3634738871a35a86d92b42cd57330ed6ba45e8a9e788e75e6c37987a01c927b2": "rotated-coordinates-v1",
}
NEIGHBOURS = {
    "left_coord": "-d.x, 0.0",
    "right_coord": "d.x, 0.0",
    "above_coord": "0.0, d.y",
    "below_coord": "0.0, -d.y",
    # This specific upstream recipe uses the horizontal step on both axes for diagonals.
    "lefta_coord": "-d.x, d.x",
    "righta_coord": "d.x, d.x",
    "leftb_coord": "-d.x, -d.x",
    "rightb_coord": "d.x, -d.x",
}
KERNEL = {
    f"texcoord{i}": f"{x}, {y}"
    for i, (x, y) in enumerate(
        (
            ("-amount", "-amount"),
            ("0.0", "-amount"),
            ("amount", "-amount"),
            ("-amount", "0.0"),
            ("amount", "0.0"),
            ("-amount", "amount"),
            ("0.0", "amount"),
            ("amount", "amount"),
        )
    )
}
PROFILES = {
    "clamped-neighbours-v1": (NEIGHBOURS, None),
    "clamped-spread-v1": (NEIGHBOURS, "spread"),
    "morphology-neighbours-v1": (KERNEL, "amount"),
    "rotated-coordinates-v1": ({"translated_coord": ""}, "angle"),
}
DECLARATION = re.compile(r"\s*(?:in|varying)\s+vec2\s+([A-Za-z][A-Za-z0-9_]*)\s*;")


def vertex_profile(path, expected=None):
    with Path(path).open("rb") as source:
        raw = source.read(MAX_VERTEX_BYTES + 1)
    if len(raw) > MAX_VERTEX_BYTES:
        raise ValueError("ISF vertex companion exceeds the 16 KiB limit")
    digest = sha256(raw).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError("ISF vertex companion changed after pinning")
    if digest not in PINS:
        raise ValueError("ISF vertex companion is not a recognised fixed profile")
    return dict(profile=PINS[digest], sha256=digest)


def extract_varyings(source, profile, reserved, uniforms):
    """Remove recognised leading declarations and bind them to the fixed vertex program."""
    allowed, control = PROFILES.get(profile, ({}, None))
    if control and uniforms.get(control) != "float":
        raise ValueError(f"ISF vertex profile needs the declared float input {control}")
    names = []
    while (match := DECLARATION.match(source)) is not None:
        name = match[1]
        if name not in allowed or name in reserved or name in names:
            raise ValueError("ISF fragment varying needs a matching pinned vertex profile")
        names.append(name)
        source = source[match.end() :]
    if profile is not None and not names:
        raise ValueError("ISF fragment does not declare inputs for the pinned vertex profile")
    return source, names


def vertex_source(profile, names):
    offsets, control = PROFILES[profile]
    fields = "\n".join(f"out vec2 {name};" for name in names)
    if profile == "rotated-coordinates-v1":
        assignments = """    vec2 offset = RENDERSIZE * (isf_FragNormCoord - vec2(0.5));
    float radius = length(offset);
    float phase = atan(offset.y, offset.x) + 6.283185307179586 * angle;
    translated_coord = (radius * vec2(cos(phase), sin(phase)) + vec2(0.5)) / RENDERSIZE + vec2(0.5);"""
    elif profile == "morphology-neighbours-v1":
        assignments = "\n".join(f"    {name} = isf_FragNormCoord + vec2({offsets[name]});" for name in names)
    else:
        assignments = "    vec2 d = spread / RENDERSIZE;\n" if control else "    vec2 d = 1.0 / RENDERSIZE;\n"
        assignments += "\n".join(
            f"    {name} = clamp(isf_FragNormCoord + vec2({offsets[name]}), 0.0, 1.0);" for name in names
        )
    uniforms = f"uniform float {control};\n" if control else ""
    return (
        "#version 330\nuniform vec2 RENDERSIZE;\nout vec2 isf_FragNormCoord;\n"
        + uniforms
        + fields
        + """
void main() {
    const vec2 corners[6] = vec2[6](
        vec2(-1.0, -1.0), vec2(1.0, -1.0), vec2(-1.0, 1.0),
        vec2(-1.0, 1.0), vec2(1.0, -1.0), vec2(1.0, 1.0));
    vec2 p = corners[gl_VertexID];
    isf_FragNormCoord = p * 0.5 + 0.5;
"""
        + assignments
        + "\n    gl_Position = vec4(p, 0.0, 1.0);\n}\n"
    )
