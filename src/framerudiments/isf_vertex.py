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
    # Reviewed VIDVOX blur/gaussian companions at the same pinned commit.
    "89ca7edddf103d2fdeac69d040e125babac9402a49af8db324dbf7bdcd15309c": "fast-blur-taps-v1",
    "52bd42943b713f7def2e651f0889769964f5338348aa6ba9a1d0ffc32157c9ec": "edge-blur-taps-v1",
    "d72906aaf8285572a1400ad1b938a94ebb082aed6d188f1fcf9d2cfa1a2e54ed": "multiscale-blur-taps-v1",
    "fe5f5b2b1867ed79d68a187c98468a8f6aa006b1f4875ea81162c009fa4b816b": "fixed-glow-taps-v1",
    "dadb6eec86b313cb740cb4513782d37252e8b514d4564dd8a40e1480aa4c4f12": "clamped-neighbours-v1",
    "d898af7c675289cf410ad2f8af897110a5cfcf46f130801613c6e0db28f708c1": "clamped-neighbours-v1",
    "c73d5510bed177c46aca0fa39fad787e5c3cc588a0b2890282b7e0a0ddd1930f": "clamped-neighbours-v1",  # Neon
    # Reviewed geometry and feedback neighbours from the same upstream tree.
    "9d9c147aa916dab161997e8ccfe6a29467a229909b6c787ee42a416d4d89d535": "pixel-neighbours-v1",
    "1117174b74b897ae100f8325b4542e215564ff92e2aa814d0fa790faf3ce2ef0": "flow-neighbours-v1",
    "0463ddb0ada014c251c4233c2f2ea90cc2e7409b241d3b08bfb49f8a927b4332": "perspective-quad-v1",
    "3efd9466cc3a7b51568f04c6068f8104be70f6b47d78abd9b3511a59a94b44c8": "pixel-corner-quad-v1",
    "2f9a340359fc6421343e9bd28479449c92ade14a105a52c9e69cc9e20986f295": "light-leak-matrix-v1",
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
    "fast-blur-taps-v1": ({"texOffsets": ""}, "blurAmount"),
    "edge-blur-taps-v1": ({"texOffsets": "", **NEIGHBOURS}, "blurAmount"),
    "multiscale-blur-taps-v1": ({"texOffsets": ""}, "blurAmount"),
    "fixed-glow-taps-v1": ({"texOffsets": ""}, None),
    "pixel-neighbours-v1": (NEIGHBOURS, None),
    "flow-neighbours-v1": (NEIGHBOURS, None),
    "perspective-quad-v1": ({}, None),
    "pixel-corner-quad-v1": ({}, None),
    "light-leak-matrix-v1": ({"rotmat": ""}, "angle"),
}
GEOMETRY_CONTROLS = {
    "perspective-quad-v1": dict.fromkeys(("xrot", "yrot", "zrot", "zoom"), "float"),
    "pixel-corner-quad-v1": dict.fromkeys(("topleft", "topright", "bottomleft", "bottomright"), "vec2"),
}
TAP_COUNTS = {
    "fast-blur-taps-v1": 5, "edge-blur-taps-v1": 5,
    "multiscale-blur-taps-v1": 5, "fixed-glow-taps-v1": 3,
}
DECLARATION = re.compile(
    r"\s*(?:in|varying)\s+(vec2|mat2)\s+([A-Za-z][A-Za-z0-9_]*)\s*(?:\[\s*(\d{1,2})\s*\])?\s*;"
)


def varying_types(profile, names):
    types = dict.fromkeys(names, "vec2")
    if profile == "light-leak-matrix-v1" and "rotmat" in types:
        types["rotmat"] = "mat2"
    if profile in TAP_COUNTS and "texOffsets" in types:
        types["texOffsets"] = f"vec2[{TAP_COUNTS[profile]}]"
    return types


def varying_declarations(profile, names, qualifier):
    fields = []
    for name, kind in varying_types(profile, names).items():
        base, bracket, size = kind.partition("[")
        fields.append(f"{qualifier} {base} {name}{bracket}{size};")
    return "\n".join(fields)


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
    for name, kind in GEOMETRY_CONTROLS.get(profile, {}).items():
        if uniforms.get(name) != kind:
            raise ValueError(f"ISF geometry profile needs the declared {kind} input {name}")
    names = []
    while (match := DECLARATION.match(source)) is not None:
        kind, name, extent = match.groups()
        if name not in allowed or name in reserved or name in names:
            raise ValueError("ISF fragment varying needs a matching pinned vertex profile")
        expected = varying_types(profile, [name])[name]
        if kind != expected.partition("[")[0]:
            raise ValueError("ISF varying type must match its pinned vertex profile")
        if (f"{kind}[{extent}]" if extent else kind) != expected:
            raise ValueError("ISF varying array size must match its pinned vertex profile")
        names.append(name)
        source = source[match.end() :]
    if profile is not None and profile not in GEOMETRY_CONTROLS and not names:
        raise ValueError("ISF fragment does not declare inputs for the pinned vertex profile")
    return source, names


def _blur_assignments(profile, names):
    lines = []
    count = TAP_COUNTS[profile]
    if "texOffsets" in names:
        # The companion may not initialize every output in every pass.
        # Keep unavailable taps at centre instead of reading undefined values.
        lines.extend(f"    texOffsets[{i}] = isf_FragNormCoord;" for i in range(count))
        lines.append("    vec2 stepUV = vec2(0.0);")
        if profile == "fixed-glow-taps-v1":
            lines.extend((
                "    if (PASSINDEX >= 0 && PASSINDEX <= 9) {",
                "        float radius = PASSINDEX < 2 ? 10.0 : 7.0;",
                "        stepUV = (PASSINDEX % 2 == 0 ? vec2(radius, 0.0) : vec2(0.0, radius)) / RENDERSIZE;",
                "    }",
            ))
        else:
            stages = ((3, 1, "1.5", "4.0"), (5, 0, "1.0", "6.0"))
            if profile == "multiscale-blur-taps-v1":
                stages = ((3, 3, "2.0", "3.0"), (5, 2, "1.5", "4.0"),
                          (7, 1, "1.0", "6.0"), (9, 0, "1.0", "6.0"))
            lines.extend((
                "    float safeRadius = clamp(blurAmount, -6.0, 24.0);",
                "    int level = int(floor(safeRadius / 6.0));",
                "    float remainder = mod(safeRadius, 6.0);",
            ))
            for first, level, divisor, limit in stages:
                lines.extend((
                    f"    if (PASSINDEX == {first} || PASSINDEX == {first + 1}) {{",
                    f"        float radius = level == {level} ? remainder / {divisor}"
                    f" : (level > {level} ? {limit} : 0.0);",
                    f"        stepUV = (PASSINDEX == {first} ? vec2(radius, 0.0)"
                    " : vec2(0.0, radius)) / RENDERSIZE;",
                    "    }",
                ))
        lines.extend((
            "    texOffsets[1] = clamp(isf_FragNormCoord - stepUV, 0.0, 1.0);",
            "    texOffsets[2] = clamp(isf_FragNormCoord + stepUV, 0.0, 1.0);",
        ))
        if count == 5:
            lines.extend((
                "    if (PASSINDEX == 3 || PASSINDEX == 4) {",
                "        texOffsets[3] = clamp(isf_FragNormCoord - 2.0 * stepUV, 0.0, 1.0);",
                "        texOffsets[4] = clamp(isf_FragNormCoord + 2.0 * stepUV, 0.0, 1.0);",
                "    }",
            ))
    neighbours = [name for name in names if name in NEIGHBOURS]
    if neighbours:
        lines.append("    vec2 d = 1.0 / RENDERSIZE;")
        for name in neighbours:
            lines.append(
                f"    {name} = PASSINDEX == 6 ? clamp(isf_FragNormCoord + "
                f"vec2({NEIGHBOURS[name]}), 0.0, 1.0) : isf_FragNormCoord;"
            )
    return "\n".join(lines)


def _vertex_position(profile):
    if profile == "pixel-corner-quad-v1":
        return """    vec2 corner = p.y < 0.0
        ? (p.x < 0.0 ? bottomleft : bottomright)
        : (p.x < 0.0 ? topleft : topright);
    gl_Position = vec4(2.0 * (corner / RENDERSIZE) - 1.0, 0.0, 1.0);"""
    if profile == "perspective-quad-v1":
        # The reviewed quad starts at z=0. Work in clip space, applying its
        # Z, Y, X turns and translation before perspective division in GL.
        return """    float aspect = RENDERSIZE.x / RENDERSIZE.y;
    vec3 point = vec3(p * vec2(aspect, 1.0) * zoom, 0.0);
    vec3 turn = 3.141592653589793 * vec3(-xrot, yrot, -zrot);
    vec3 cs = cos(turn);
    vec3 sn = sin(turn);
    point.xy = mat2(cs.z, -sn.z, sn.z, cs.z) * point.xy;
    point.xz = mat2(cs.y, sn.y, -sn.y, cs.y) * point.xz;
    point.yz = mat2(cs.x, sn.x, -sn.x, cs.x) * point.yz;
    float depth = point.z + aspect;
    gl_Position = vec4(point.x, point.y * aspect, depth, depth);"""
    return "    gl_Position = vec4(p, 0.0, 1.0);"


def vertex_source(profile, names):
    offsets, control = PROFILES[profile]
    fields = varying_declarations(profile, names, "out")
    if profile in TAP_COUNTS:
        assignments = _blur_assignments(profile, names)
    elif profile == "rotated-coordinates-v1":
        assignments = """    vec2 offset = RENDERSIZE * (isf_FragNormCoord - vec2(0.5));
    float radius = length(offset);
    float phase = atan(offset.y, offset.x) + 6.283185307179586 * angle;
    translated_coord = (radius * vec2(cos(phase), sin(phase)) + vec2(0.5)) / RENDERSIZE + vec2(0.5);"""
    elif profile == "morphology-neighbours-v1":
        assignments = "\n".join(f"    {name} = isf_FragNormCoord + vec2({offsets[name]});" for name in names)
    elif profile == "light-leak-matrix-v1":
        assignments = """    float turn = radians(clamp(angle, 0.0, 360.0));
    float c = cos(turn), s = sin(turn);
    rotmat = mat2(c, s, -s, c);"""
    elif profile == "pixel-neighbours-v1":
        assignments = "    vec2 pixel = isf_FragNormCoord * RENDERSIZE, d = vec2(1.0);\n" + "\n".join(
            f"    {name} = pixel + vec2({offsets[name]});" for name in names
        )
    elif profile in GEOMETRY_CONTROLS:
        assignments = ""
    else:
        spread = control or ("4.0" if profile == "flow-neighbours-v1" else "1.0")
        assignments = f"    vec2 d = {spread} / RENDERSIZE;\n" + "\n".join(
            f"    {name} = clamp(isf_FragNormCoord + vec2({offsets[name]}), 0.0, 1.0);" for name in names
        )
    uniforms = f"uniform float {control};\n" if control else ""
    uniforms += "".join(f"uniform {kind} {name};\n" for name, kind in GEOMETRY_CONTROLS.get(profile, {}).items())
    if profile in TAP_COUNTS:
        uniforms += "uniform int PASSINDEX;\n"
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
        + "\n" + _vertex_position(profile) + "\n}\n"
    )
