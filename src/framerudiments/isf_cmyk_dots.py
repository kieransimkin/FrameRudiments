"""Vectorize ink conversion in the checked CMYK lookaround idiom."""

import re

_PREFIX = "isf_cmyk_dot_"
_WORD = re.compile(r"[A-Za-z_]\w*|[0-9]+(?:\.[0-9]+)?|[^\w\s]")


def _shape(snippet):
    words = _WORD.findall(snippet)
    return re.compile(r"\b" + "".join(
        re.escape(word) + (r"\s+" if word[-1].isalnum() and after[0].isalnum() else r"\s*")
        for word, after in zip(words, [*words[1:], ";"], strict=True)
    ))


_CONVERT = _shape("""
vec4 RGBAtoCMYK(vec4 inColor) {
    vec4 ret;
    ret.w = 1.0 - max(max(inColor.x, inColor.y), inColor.z);
    ret.x = (1.0-inColor.x-ret.w)/(1.0-ret.w);
    ret.y = (1.0-inColor.y-ret.w)/(1.0-ret.w);
    ret.z = (1.0-inColor.z-ret.w)/(1.0-ret.w);
    return ret;
}
""")
_CENTER = _shape("""
vec2 gridDotLoc = vec2(gridOriginLoc.x*gridSize, gridOriginLoc.y*gridSize) + vec2(gridSize/2.0);
vec2 renderDotLoc = ccTrans * gridDotLoc;
vec4 renderDotImageColorRGB = IMG_PIXEL(inputImage, renderDotLoc);
vec4 renderDotImageColorCMYK = RGBAtoCMYK(renderDotImageColorRGB);
float imageChannelAmount = renderDotImageColorCMYK[i];
float dotRadius = imageChannelAmount * (gridSize*1.50/2.0);
""")
_NEIGHBOR = _shape("""
gridDotLoc = vec2((gridOriginLoc.x+originOffsets[j].x)*gridSize,
                 (gridOriginLoc.y+originOffsets[j].y)*gridSize) + vec2(gridSize/2.0);
renderDotLoc = ccTrans * gridDotLoc;
renderDotImageColorRGB = IMG_PIXEL(inputImage, renderDotLoc);
renderDotImageColorCMYK = RGBAtoCMYK(renderDotImageColorRGB);
imageChannelAmount = renderDotImageColorCMYK[i];
dotRadius = imageChannelAmount * (gridSize*1.50/2.0);
""")
_INK_LOOP = _shape("for (i=0; i<4; ++i) {")
_INK = _PREFIX + "ink"
_HELPER = f"""
vec4 {_INK}(vec4 rgb) {{
    float k = 1.0 - max(max(rgb.x, rgb.y), rgb.z);
    return vec4((1.0 - rgb.xyz - k) / (1.0 - k), k);
}}
"""


def lower_cmyk_dots(source):
    if re.search(rf"\b{_PREFIX}\w*", source):
        raise ValueError("ISF CMYK adapter prefix is reserved")
    convert, center, neighbor = _CONVERT.search(source), _CENTER.search(source), _NEIGHBOR.search(source)
    if not (convert and center and neighbor) or not convert.end() <= center.start() < neighbor.start():
        return source, False
    # The removed intermediates and old converter must have no other uses.
    # Require the exact outer four-ink traversal; no arbitrary channel expression is
    # rewritten as a colour channel. All remaining code is checked normally.
    counts = {"RGBAtoCMYK": 3, "gridDotLoc": 4, "renderDotImageColorRGB": 4,
              "renderDotImageColorCMYK": 4, "imageChannelAmount": 4}
    if any(len(re.findall(rf"\b{name}\b", source)) != count for name, count in counts.items()):
        return source, False
    loop = _INK_LOOP.search(source, convert.end(), center.start())
    if not loop:
        return source, False
    depth = 1
    for char in source[loop.end():neighbor.end()]:
        depth += (char == "{") - (char == "}")
        if not depth:
            return source, False
    # Keep the sample position live for the distance/coverage test; each
    # RGB texel is still sampled just once, in the authored tap order.
    converted = f"{_INK}(IMG_PIXEL(inputImage, renderDotLoc)); "
    radius = "renderDotImageColorCMYK[i] * (gridSize*1.50/2.0); "
    first = (
        "vec2 renderDotLoc = ccTrans * (vec2(gridOriginLoc.x*gridSize, gridOriginLoc.y*gridSize)"
        " + vec2(gridSize/2.0)); vec4 renderDotImageColorCMYK = " + converted + "float dotRadius = " + radius
    )
    next_tap = (
        "renderDotLoc = ccTrans * (vec2((gridOriginLoc.x+originOffsets[j].x)*gridSize,"
        " (gridOriginLoc.y+originOffsets[j].y)*gridSize) + vec2(gridSize/2.0)); renderDotImageColorCMYK = " + converted + "dotRadius = " + radius
    )
    edits = ((convert, _HELPER), (center, first), (neighbor, next_tap))
    for match, replacement in reversed(edits):
        source = source[:match.start()] + replacement + source[match.end():]
    return source, True
