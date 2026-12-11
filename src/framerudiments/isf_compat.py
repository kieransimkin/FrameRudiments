"""Recognise a closed subset of desktop ISF source directives before GLSL admission."""

import math
import re

from .gl_shader_guard import TOKEN, _strip_comments
from .isf_sort_network import expand_networks, network_definition

MAX_DIRECTIVES = 48
MAX_DEFINES = 16
MAX_CONDITIONS = 4
MAX_SOURCE_CHARS = 64 * 1024
NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
DEFINE = re.compile(rf"define[ \t]+([A-Za-z][A-Za-z0-9_]{{0,63}})[ \t]+([+-]?{NUMBER})")
REPEATED_PRODUCT = re.compile(
    r"define ([A-Za-z][A-Za-z0-9_]{0,63})\( *([A-Za-z][A-Za-z0-9_]{0,63}) *\) +"
    r"\2 *\* *\2( *\* *\2)?"
)
MAX_PRODUCT_NESTING = 4
DESKTOP_TESTS = {
    "ifdef GL_ES": False,
    "ifndef GL_ES": True,
    "if __VERSION__ <= 120": False,
}


def _expand_products(source, products, limit):
    """Expand only one-argument, two/three-copy product templates.

    Preserve the authored token sequence and precedence: X*X is not changed
    into pow(X, 2) or a product of newly parenthesised operands.
    """
    tokens = [token for token in TOKEN.finditer(source) if token.lastgroup != "space"]
    open_calls, closes = [], {}
    for index, token in enumerate(tokens):
        word = token.group()
        if word == "(":
            open_calls.append((index, False))
        elif word == "," and open_calls:
            opening, _ = open_calls[-1]
            open_calls[-1] = opening, True
        elif word == ")" and open_calls:
            opening, comma = open_calls.pop()
            closes[opening] = (index, comma)

    def expand(first, last, start, end, depth):
        pieces = []
        length = 0
        while first < last:
            token = tokens[first]
            times = products.get(token.group()) if token.lastgroup == "id" else None
            if times is None:
                first += 1
                continue
            # Bare names could gain a following parenthesis during
            # substitution, a general preprocessor rescan we do not emulate.
            if first + 1 >= last or tokens[first + 1].group() != "(":
                raise ValueError("ISF repeated product name must be followed by an argument")
            close, comma = closes.get(first + 1, (last, False))
            if close >= last or close == first + 2 or comma:
                raise ValueError("ISF repeated product needs exactly one balanced expression argument")
            if depth == MAX_PRODUCT_NESTING:
                raise ValueError("ISF repeated product nesting exceeds its limit")
            argument = expand(first + 2, close, tokens[first + 1].end(), tokens[close].start(), depth + 1)
            if not argument.strip():
                raise ValueError("ISF repeated product needs exactly one balanced expression argument")
            prefix = source[start:token.start()]
            length += len(prefix) + times * len(argument) + 3 * (times - 1) + 2
            if length > limit:
                raise ValueError("ISF compatibility expansion exceeds the source size limit")
            pieces.extend((prefix, " " + " * ".join([argument] * times) + " "))
            start, first = tokens[close].end(), close + 1
        if length + end - start > limit:
            raise ValueError("ISF compatibility expansion exceeds the source size limit")
        pieces.append(source[start:end])
        return "".join(pieces)

    return expand(0, len(tokens), 0, len(source), 0)


def desktop_fragment(source, *, reserved):
    """Select the fixed desktop path, expand checked forms, and emit no directives."""
    clean = _strip_comments(source, allow_directives=True)
    if "#" not in clean:
        return clean, dict(numeric_aliases=0, desktop_guards=0)

    branches = []
    aliases, products, networks = {}, {}, {}
    segment = []
    seen = guards = 0
    output = []
    length = 0
    enabled = True

    def substitute(match):
        if match.lastgroup == "id" and match.group() in aliases:
            value = aliases[match.group()]
            return f" ({value}) " if value[0] in "+-" else f" {value} "
        return match.group()

    def write(line):
        nonlocal length
        length += len(line) + 1
        if length > MAX_SOURCE_CHARS:
            raise ValueError("ISF compatibility expansion exceeds the source size limit")
        output.append(line)

    def flush():
        if segment:
            expanded = TOKEN.sub(substitute, "\n".join(segment))
            if products:
                expanded = _expand_products(expanded, products, MAX_SOURCE_CHARS - length)
            if networks:
                scratch_names = {scratch for rule in networks.values() for scratch, _, _ in rule.exchanges}
                if scratch_names & (aliases.keys() | products.keys() | networks.keys()):
                    raise ValueError("ISF sorting scratch storage cannot share a macro name")
                expanded = expand_networks(expanded, networks, MAX_SOURCE_CHARS - length)
            write(expanded)
            segment.clear()

    for line in clean.splitlines():
        if "#" in line:
            flush()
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
                    if len(aliases) + len(products) + len(networks) >= MAX_DEFINES or name in aliases or name in products or name in networks:
                        raise ValueError("ISF numeric alias limit exceeded or duplicate alias")
                    aliases[name] = value
            elif (match := REPEATED_PRODUCT.fullmatch(body)) is not None:
                name, _, cube = match.groups()
                if name in reserved or name.startswith(("gl_", "isf_", "GL_")) or "__" in name:
                    raise ValueError("ISF repeated product uses a reserved name")
                if enabled:
                    if len(aliases) + len(products) + len(networks) >= MAX_DEFINES or name in aliases or name in products or name in networks:
                        raise ValueError("ISF repeated product limit exceeded or duplicate alias")
                    products[name] = 3 if cube is not None else 2
            elif (network := network_definition(body, networks)) is not None:
                name, template = network
                if (
                    name in reserved or name.startswith(("gl_", "isf_", "GL_")) or "__" in name
                    or any(scratch in reserved for scratch, _, _ in template.exchanges)
                ):
                    raise ValueError("ISF sorting network uses a reserved name")
                if enabled:
                    if len(aliases) + len(products) + len(networks) >= MAX_DEFINES or name in aliases or name in products or name in networks:
                        raise ValueError("ISF sorting network limit exceeded or duplicate alias")
                    networks[name] = template
            else:
                # Reject unsupported directives even in an unused branch.
                raise ValueError(
                    "ISF unsupported preprocessor directive; includes and general macros are not permitted"
                )
            write("")
            continue
        segment.append(line if enabled else "")
    flush()
    if branches:
        raise ValueError("ISF desktop guard is missing #endif")
    evidence = dict(numeric_aliases=len(aliases), desktop_guards=guards)
    if products:
        evidence["product_macros"] = len(products)
    if networks:
        evidence["sorting_macros"] = len(networks)
    return "\n".join(output), evidence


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
