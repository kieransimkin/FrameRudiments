"""Coalesce the exact first-positive hit scan over a persistent circle trail."""

import re

TRAIL_CURSOR = "isf_circle_trail_index"
_TOKEN = re.compile(r"[A-Za-z_]\w*|[0-9]+(?:\.[0-9]+)?|[^\w\s]")


def _shape(snippet):
    words = _TOKEN.findall(snippet)
    return re.compile(r"\b" + "".join(
        re.escape(word) + (r"\s+" if word[-1].isalnum() and after[0].isalnum() else r"\s*")
        for word, after in zip(words, [*words[1:], ";"], strict=True)
    ))


_DISTANCE = _shape("""
float drawCircle(vec2 pt, vec2 circlePosition, float circleSize) {
    if (distance(pt, circlePosition)<circleSize) {
        return distance(pt, circlePosition) / circleSize;
    }
    return 0.0;
}
""")
_SCAN = _shape("""
int j = 0;
float val = 1.0 / (trailFloor-1.0);
for (int i=0; i<32; ++i) {
    float cSize = mix(startSize,endSize,float(i)/trailFloor);
    vec2 pos = vec2(float(i)*val,0.5);
    vec4 ptInfo = IMG_NORM_PIXEL(pointsBuffer,pos);
    if (ptInfo.g > 0.0)
        inCircle += drawCircle(loc,ptInfo.xy*aspectRatio,cSize);
    if (inCircle > 0.0) {
        j = i;
        break;
    }
    if (i == int(trailCount)) {
        j = i;
        break;
    }
}
if (inCircle > 0.0) {
    returnMe = mix(startColor,endColor,float(j)/floor(trailCount));
""")
_STATE = _shape("""
float inCircle = 0.0;
float aspectRatio = RENDERSIZE.x / RENDERSIZE.y;
vec2 loc = isf_FragNormCoord * aspectRatio;
float trailFloor = floor(trailCount);
""")
_ONE_DISTANCE = """
float drawCircle(vec2 pt, vec2 circlePosition, float circleSize) {
    float d = distance(pt, circlePosition);
    return d < circleSize ? d / circleSize : 0.0;
}
"""
_ONE_SCAN = f"""
int {TRAIL_CURSOR} = 0;
float val = trailFloor > 1.0 ? 1.0 / (trailFloor-1.0) : 0.0;
for ({TRAIL_CURSOR}=0; {TRAIL_CURSOR}<32; ++{TRAIL_CURSOR}) {{
    vec4 info = IMG_NORM_PIXEL(pointsBuffer,vec2(float({TRAIL_CURSOR})*val,0.5));
    inCircle = info.g > 0.0
        ? drawCircle(loc,info.xy*aspectRatio,mix(startSize,endSize,float({TRAIL_CURSOR})/trailFloor)) : 0.0;
    if (inCircle > 0.0 || {TRAIL_CURSOR} == int(trailCount)) break;
}}
if (inCircle > 0.0) {{
    returnMe = mix(startColor,endColor,float({TRAIL_CURSOR})/floor(trailCount));
"""


def lower_circle_trail(source, controls, targets):
    if re.search(rf"\b{TRAIL_CURSOR}\b", source):
        raise ValueError("ISF circle trail uses a reserved scan cursor")
    bounds = {
        row["name"]: (row.get("minimum"), row.get("maximum")) for row in controls if row["type"] == "float"
    }
    required = {"trailCount": (1., 32.), "startSize": (0., .5), "endSize": (0., .5)}
    if "pointsBuffer" not in targets or any(bounds.get(name) != extent for name, extent in required.items()):
        return source, False
    dist, state = _DISTANCE.search(source), _STATE.search(source)
    scan = _SCAN.match(source, state.end()) if state else None
    if not (dist and scan) or dist.end() > state.start():
        return source, False
    # The old index is dead without a hit, and no other code uses it or
    # the removed scalar intermediates. Prior distances are always zero
    # on any iteration after the first, since a positive hit exits immediately.
    counts = {"j": 4, "drawCircle": 2, "cSize": 2, "ptInfo": 3, "trailFloor": 3,
              "trailCount": 4, "startSize": 1, "endSize": 1}
    if any(len(re.findall(rf"\b{name}\b", source)) != count for name, count in counts.items()):
        return source, False
    source = source[:scan.start()] + _ONE_SCAN + source[scan.end():]
    return source[:dist.start()] + _ONE_DISTANCE + source[dist.end():], True
