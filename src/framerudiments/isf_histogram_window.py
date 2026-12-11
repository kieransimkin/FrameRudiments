"""Lower a checked low/high histogram window to a fixed 128-bin scan."""

import re

_WINDOW = re.compile(
    r"\bint\s+rangeLength\s*=\s*128\s*-\s*int\s*\(\s*midRange\s*\*\s*127\.0\s*\)\s*;\s*"
    r"int\s+rangeStart\s*=\s*\(\s*isf_FragNormCoord\.x\s*<\s*0\.5\s*\)\s*\?\s*"
    r"int\s*\(\s*minStart\s*\*\s*256\.0\s*\)\s*:\s*256\s*-\s*rangeLength\s*;"
)
_SCAN = re.compile(
    r"\bfor\s*\(\s*int\s+(?P<index>[A-Za-z_]\w*)\s*=\s*rangeStart\s*;\s*"
    r"(?P=index)\s*<\s*rangeStart\s*\+\s*rangeLength\s*;\s*\+\+\s*(?P=index)\s*\)\s*\{"
)
_COUNTER = "isf_histogram_step"


def _untouched(source, names):
    symbols = "|".join(re.escape(name) for name in names)
    return not re.search(
        rf"(?:\b(?:{symbols})\s*(?:\+\+|--|[+*/-]?=(?!=)))|"
        rf"(?:(?:\+\+|--)\s*\b(?:{symbols})\b)",
        source,
    )


def lower_histogram_window(source, controls):
    if re.search(rf"\b{_COUNTER}\b", source):
        raise ValueError("ISF histogram window uses a reserved counter name")
    bounds = {
        row["name"]: (row.get("minimum"), row.get("maximum")) for row in controls if row["type"] == "float"
    }
    if bounds.get("midRange") != (0., .5) or bounds.get("minStart") != (0., .25):
        return source, False
    if any(len(re.findall(rf"\b{name}\b", source)) != 1 for name in ("midRange", "minStart")):
        return source, False
    window = _WINDOW.search(source)
    scan = _SCAN.search(source, window.end()) if window else None
    if not scan:
        return source, False
    prefix = source[window.end():scan.start()]
    if "{" in prefix or "}" in prefix or not _untouched(prefix, ("rangeStart", "rangeLength")):
        return source, False
    depth = 1
    for brace in re.finditer(r"[{}]", source[scan.end():]):
        depth += 1 if brace[0] == "{" else -1
        if not depth:
            stop = scan.end() + brace.start()
            break
    else:
        return source, False
    if not _untouched(source[scan.end():stop], ("rangeStart", "rangeLength", scan["index"])):
        return source, False
    # Length lies in [65,128]; the left starts in [0,64], and the right
    # ends at bin 255. Check the early exit before computing a bin number.
    # The ordinary guard still admits 128 trips only on a tiny named pass.
    header = (
        f"for (int {_COUNTER} = 0; {_COUNTER} < 128; ++{_COUNTER}) {{ "
        f"if ({_COUNTER} >= rangeLength) break; int {scan['index']} = rangeStart + {_COUNTER}; "
    )
    return source[:scan.start()] + header + source[scan.end():], True
