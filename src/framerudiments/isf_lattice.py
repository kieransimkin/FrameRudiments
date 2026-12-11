"""Coalesce exact lane-wise wrapping and affine opacity into vector math."""

import re

_WORD = re.compile(r"[A-Za-z_]\w*|[0-9]+(?:\.[0-9]+)?|[^\w\s]")


def _shape(snippet, captures=None):
    captures = captures or {}
    words = _WORD.findall(snippet)
    return re.compile(r"\b" + "".join(
        captures.get(word, re.escape(word))
        + (r"\s+" if word[-1].isalnum() and after[0].isalnum() else r"\s*")
        for word, after in zip(words, [*words[1:], ";"], strict=True)
    ))


_WRAP = _shape("""
vec2 FN(vec2 loc, float zl, vec2 c, float p) {
    vec2 returnMe = loc;
    float zoomMult = (1.0/zl);
    vec2 modifiedCenter = 2.0*(1.0+p)*c/RENDERSIZE-(1.0+p);
    float modifiedPadding = p;
    returnMe.x = (returnMe.x)*zoomMult + p/2.0 - modifiedCenter.x;
    returnMe.y = (returnMe.y)*zoomMult + p/2.0 - modifiedCenter.y;
    returnMe.x = mod(returnMe.x,1.0+modifiedPadding) - p/2.0;
    returnMe.y = mod(returnMe.y,1.0+modifiedPadding) - p/2.0;
    return returnMe;
}
""", {"FN": r"(?P<fn>[A-Za-z_]\w*)"})
_OPACITY = re.compile(
    r"\bfloat\s+(?P<op>[A-Za-z_]\w*)\s*=\s*(?P<base>[A-Za-z_]\w*)\s*\+\s*"
    r"(?P<inc>[A-Za-z_]\w*)\s*\*\s*float\s*\(\s*(?P<i>[A-Za-z_]\w*)\s*\)\s*;"
    r"\s*(?P=op)\s*=\s*clamp\s*\(\s*(?P=op)\s*,\s*0\.0\s*,\s*1\.0\s*\)\s*;"
)


def lower_lattice(source):
    if not (matched := _WRAP.search(source)):
        return source, 0, 0
    if _WRAP.search(source, matched.end()):
        return source, 0, 0
    # Every component keeps the original division and subtraction order.
    native = (
        f"vec2 {matched['fn']}(vec2 loc, float zl, vec2 c, float p) {{ "
        "return mod(loc*(1.0/zl) + p/2.0 - (2.0*(1.0+p)*c/RENDERSIZE-(1.0+p)), 1.0+p) - p/2.0; } "
    )
    source = source[:matched.start()] + native + source[matched.end():]

    def fold(match):
        if match["op"] in {match["base"], match["inc"], match["i"]}:
            return match.group()
        return f"float {match['op']} = clamp({match['base']} + {match['inc']} * float({match['i']}), 0.0, 1.0);"

    count = sum(m["op"] not in {m["base"], m["inc"], m["i"]} for m in _OPACITY.finditer(source))
    return _OPACITY.sub(fold, source), 1, count
