"""Lower the bounded ISF screen-entry pass-return idiom."""

import re

_ENTRY = re.compile(r"\bvoid\s+main\s*\(\s*\)\s*\{")
_ARM = re.compile(
    r"\bif\s*\(\s*PASSINDEX\s*==\s*(?:0|[1-9][0-9]?)\s*\)\s*\{"
    r"\s*gl_FragColor\s*=\s*[^;{}]+;\s*(?P<exit>return\s*;)\s*\}"
)
_RETURN = re.compile(r"\breturn\b")


def lower_pass_return(source):
    """Return after a complete write only; the rest is the exclusive else arm."""
    if not (entry := _ENTRY.search(source)):
        return source, False
    depth = 1
    stop = entry.end()
    for token in re.finditer(r"[{}]", source[stop:]):
        depth += 1 if token[0] == "{" else -1
        if not depth:
            stop += token.start()
            break
    else:
        return source, False
    body = source[entry.end():stop]
    if len(_RETURN.findall(body)) != 1 or not (arm := _ARM.search(body)):
        return source, False
    before, remaining = body[:arm.start()], body[arm.end():]
    # The checked arm must be a standalone, top-level statement. Moving an
    # adjacent dangling else or a loop-body return would change control flow.
    prefix = before.rstrip()
    depth = 0
    for char in prefix:
        depth += (char == "{") - (char == "}")
        if depth < 0:
            return source, False
    if depth or (prefix and not prefix.endswith(";")) or not remaining.strip() or re.match(r"\s*else\b", remaining):
        return source, False
    start, end = arm.span("exit")
    changed = body[:start] + body[end:arm.end()] + " else { " + remaining + " }"
    return source[:entry.end()] + changed + source[stop:], True
