"""Recognise a closed subset of desktop ISF source directives before GLSL admission."""

import math
import re

from .gl_shader_guard import TOKEN, _strip_comments

MAX_DIRECTIVES = 48
MAX_DEFINES = 16
MAX_CONDITIONS = 4
MAX_SOURCE_CHARS = 64 * 1024
NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
DEFINE = re.compile(rf"define[ \t]+([A-Za-z][A-Za-z0-9_]{{0,63}})[ \t]+([+-]?{NUMBER})")
DESKTOP_TESTS = {
    "ifdef GL_ES": False,
    "ifndef GL_ES": True,
    "if __VERSION__ <= 120": False,
}


def desktop_fragment(source, *, reserved):
    """Select the host's fixed desktop path, expand literal aliases, and emit no directives."""
    clean = _strip_comments(source, allow_directives=True)
    if "#" not in clean:
        return clean, dict(numeric_aliases=0, desktop_guards=0)

    branches = []
    aliases = {}
    seen = guards = 0
    output = []
    length = 0
    enabled = True

    def substitute(match):
        if match.lastgroup == "id" and match.group() in aliases:
            value = aliases[match.group()]
            return f" ({value}) " if value[0] in "+-" else f" {value} "
        return match.group()

    for line in clean.splitlines():
        if "#" in line:
            line = line.strip()
            if not line.startswith("#") or line.count("#") != 1:
                raise ValueError("ISF compatibility directive must occupy its own line")
            body = " ".join(line[1:].split())
            seen += 1
            if seen > MAX_DIRECTIVES:
                raise ValueError("ISF compatibility directive limit exceeded")
            if body in DESKTOP_TESTS:
                if len(branches) >= MAX_CONDITIONS:
                    raise ValueError("ISF desktop guard nesting limit exceeded")
                condition = DESKTOP_TESTS[body]
                branches.append((enabled, condition, False))
                enabled = enabled and condition
                guards += 1
            elif body == "else":
                if not branches or branches[-1][2]:
                    raise ValueError("ISF unexpected or duplicate #else")
                parent, condition, _ = branches[-1]
                branches[-1] = (parent, condition, True)
                enabled = parent and not condition
            elif body == "endif":
                if not branches:
                    raise ValueError("ISF unexpected #endif")
                enabled, _, _ = branches.pop()
            elif (match := DEFINE.fullmatch(body)) is not None:
                name, value = match.groups()
                magnitude = float(value)
                if (
                    name in reserved
                    or name.startswith(("gl_", "isf_", "GL_"))
                    or "__" in name
                    or not math.isfinite(magnitude)
                    or abs(magnitude) > 1e9
                ):
                    raise ValueError("ISF numeric alias uses a reserved name or out-of-range value")
                if enabled:
                    if len(aliases) >= MAX_DEFINES or name in aliases:
                        raise ValueError("ISF numeric alias limit exceeded or duplicate alias")
                    aliases[name] = value
            else:
                # Reject unsupported directives even in an unused branch.
                raise ValueError(
                    "ISF unsupported preprocessor directive; includes and general macros are not permitted"
                )
            output.append("")
            continue
        expanded = TOKEN.sub(substitute, line) if enabled else ""
        length += len(expanded) + 1
        if length > MAX_SOURCE_CHARS:
            raise ValueError("ISF compatibility expansion exceeds the source size limit")
        output.append(expanded)
    if branches:
        raise ValueError("ISF desktop guard is missing #endif")
    return "\n".join(output), dict(numeric_aliases=len(aliases), desktop_guards=guards)


LEGACY_FUNCTION_PREFIX = "isf_legacy_fn_"
LEGACY_FUNCTION_SIGNATURES = {
    "distance": ("vec2", "vec2"),
    "sign": ("vec2", "vec2", "vec2"),
    "round": ("float",),
}
LEGACY_DECLARATIONS = {
    name: re.compile(
        rf"\bfloat\s+{name}\s*\(\s*"
        + r"\s*,\s*".join(rf"{kind}\s+[A-Za-z_]\w*" for kind in signature)
        + r"\s*\)\s*[{;]"
    )
    for name, signature in LEGACY_FUNCTION_SIGNATURES.items()
}


def legacy_helper_names(source):
    """Separate a few legacy helper signatures from desktop GLSL builtins."""
    if re.search(rf"\b{LEGACY_FUNCTION_PREFIX}\w*", source):
        raise ValueError("ISF shader uses a reserved legacy helper alias")
    selected = {name for name, pattern in LEGACY_DECLARATIONS.items() if pattern.search(source)}
    if not selected:
        return source, []

    # A single token pass counts arguments at each parenthesis depth.
    # Distinct arities (for example unary sign) retain the native builtin.
    tokens = [token for token in TOKEN.finditer(source) if token.lastgroup != "space"]
    stack, edits = [], []
    for index, token in enumerate(tokens):
        value = token.group()
        if value == "(":
            head = tokens[index - 1] if index else None
            stack.append((head if head and head.group() in selected else None, 0))
        elif value == "," and stack:
            head, commas = stack[-1]
            stack[-1] = head, commas + 1
        elif value == ")" and stack:
            head, commas = stack.pop()
            if head and commas + 1 == len(LEGACY_FUNCTION_SIGNATURES[head.group()]):
                edits.append(head.start())
    parts, previous = [], 0
    for offset in sorted(edits):
        parts.extend((source[previous:offset], LEGACY_FUNCTION_PREFIX))
        previous = offset
    return "".join(parts) + source[previous:], sorted(selected)
