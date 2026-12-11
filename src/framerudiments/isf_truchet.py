"""Make the checked four-way Truchet tile idiom defined on desktop GLSL."""

import re

# Only the complete ordered four-way formula is adapted. An unrelated
# partially assigned variable must still fail definite-assignment checks.
_BRANCH = re.compile(
    r"\bfloat\s+df\s*;\s*float\s+check\s*=\s*dnoise\s*;\s*"
    r"if\s*\(\s*check\s*<=\s*\.25\s*\)\s*\{\s*df\s*=\s*subuv\.x\s*-\s*subuv\.y\s*;\s*\}\s*"
    r"else\s+if\s*\(\s*check\s*<=\s*\.5\s*\)\s*\{\s*df\s*=\s*1\.\s*-\s*subuv\.y\s*-"
    r"\s*subuv\.x\s*;\s*\}\s*"
    r"else\s+if\s*\(\s*check\s*<=\s*\.75\s*\)\s*\{\s*df\s*=\s*subuv\.y\s*-"
    r"\s*subuv\.x\s*;\s*\}\s*"
    r"else\s+if\s*\(\s*check\s*<=\s*1\.\s*\)\s*\{\s*df\s*=\s*subuv\.y\s*-"
    r"\s*1\.\s*\+\s*subuv\.x\s*;\s*\}\s*"
    r"shade\s*=\s*smoothstep\s*\(\s*\.0\s*,\s*-\s*\.02\s*,\s*df\s*\)\s*;"
)
_SCALE = re.compile(
    r"\bfloat\s+fScale\s*=\s*\(\s*tSize\s*==\s*0\.0\s*\)\s*\?\s*"
    r"max\s*\(\s*RENDERSIZE\.x\s*,\s*RENDERSIZE\.y\s*\)\s*:\s*1\.0\s*/\s*tSize\s*;"
)
_COORDS = re.compile(
    r"\s*vec2\s+uv\s*=\s*\(\s*gl_FragCoord\.xy\s*-\s*0\.5\s*\*\s*RENDERSIZE\.xy"
    r"\s*\)\s*/\s*min\s*\(\s*RENDERSIZE\.y\s*,\s*RENDERSIZE\.x\s*\)\s*;"
    r"\s*uv\s*\*=\s*fScale\s*;"
)
_LOWERED = """
float df;
float check = dnoise;
if (!(check >= 0.0 && check <= 1.0)) return vec3(0.0);
if (check <= .25) {
    df = subuv.x - subuv.y;
} else if (check <= .5) {
    df = 1. - subuv.y - subuv.x;
} else if (check <= .75) {
    df = subuv.y - subuv.x;
} else {
    df = subuv.y - 1. + subuv.x;
}
float isf_truchet_edge = clamp((df - .0) / (-.02 - .0), 0., 1.);
shade = isf_truchet_edge * isf_truchet_edge * (3. - 2. * isf_truchet_edge);
"""


def lower_truchet(source, unit_sizes):
    if "tSize" not in unit_sizes or len(re.findall(r"\btSize\b", source)) != 2:
        return source, False
    branch, scale = _BRANCH.search(source), _SCALE.search(source)
    if branch is None or scale is None or branch.end() > scale.start() or not _COORDS.match(source, scale.end()):
        return source, False
    if re.search(r"\bisf_truchet_edge\b", source):
        raise ValueError("ISF Truchet adapter name is reserved")
    # A centered, aspect-corrected coordinate is at most max(side)/2
    # in magnitude. Keep that value multiplied by 1/tSize finite, with
    # room for the hash dot product; an unrenderably tiny tile uses the
    # shader's own zero-size branch. Normal positive sizes are unchanged.
    scale_body = (
        "float fScale = (tSize <= max(RENDERSIZE.x, RENDERSIZE.y) * 1e-35)"
        " ? max(RENDERSIZE.x, RENDERSIZE.y) : 1.0 / tSize;"
    )
    source = source[:scale.start()] + scale_body + source[scale.end():]
    source = source[:branch.start()] + _LOWERED + source[branch.end():]
    return source, True
