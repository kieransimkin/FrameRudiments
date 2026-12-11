"""Recognise finite compare/exchange templates and an exact 3×3 texture gather."""

from dataclasses import dataclass
import re

from .gl_shader_guard import TOKEN, _tokens

IDENT = r"[A-Za-z_][A-Za-z0-9_]{0,63}"
SIGNATURE = re.compile(rf"define ({IDENT})\(([^()]*)\) +(.+)")
FORMAL = re.compile(IDENT)
CALL = re.compile(rf"({IDENT}) *\( *([^()]*) *\) *; *")
LVALUE = re.compile(rf"({IDENT})(?: \[ (?:[0-9]|1[0-5]) \])?")
MAX_EXCHANGES = 24


@dataclass(frozen=True)
class Network:
    arity: int
    exchanges: tuple[tuple[str, int, int], ...]


def network_definition(body, earlier):
    """Only a canonical two-way exchange or composition of already checked exchanges."""
    decl = SIGNATURE.fullmatch(body)
    if decl is None:
        return None
    name, parameters, value = decl.groups()
    args = [arg.strip() for arg in parameters.split(",")]
    if not 2 <= len(args) <= 6 or len(set(args)) != len(args) or not all(FORMAL.fullmatch(a) for a in args):
        return None
    if len(args) == 2:
        a, b = map(re.escape, args)
        exact = re.fullmatch(
            rf"({IDENT}) *= *{a} *; *{a} *= *min *\( *{a} *, *{b} *\) *;"
            rf" *{b} *= *max *\( *\1 *, *{b} *\) *;", value,
        )
        if exact and exact[1] not in args:
            return name, Network(2, ((exact[1], 0, 1),))

    pos, pairs = 0, []
    while pos < len(value):
        call = CALL.match(value, pos)
        if not call or call[1] not in earlier:
            return None
        helper = earlier[call[1]]
        operands = [x.strip() for x in call[2].split(",")]
        if (
            len(operands) != helper.arity or len(set(operands)) != len(operands)
            or not set(operands) <= set(args)
        ):
            return None
        slots = [args.index(x) for x in operands]
        pairs.extend((scratch, slots[left], slots[right]) for scratch, left, right in helper.exchanges)
        if len(pairs) > MAX_EXCHANGES:
            raise ValueError("ISF sorting network exceeds its exchange budget")
        pos = call.end()
    return (name, Network(len(args), tuple(pairs))) if pairs else None


def expand_networks(source, networks, limit):
    tokens = [token for token in TOKEN.finditer(source) if token.lastgroup != "space"]
    parts, start, index, length = [], 0, 0, 0
    while index < len(tokens):
        token = tokens[index]
        network = networks.get(token.group())
        if network is None:
            index += 1
            continue
        if (
            index == 0 or tokens[index - 1].group() not in {"{", "}", ";"}
            or index + 1 >= len(tokens) or tokens[index + 1].group() != "("
        ):
            raise ValueError("ISF sorting network must be a standalone statement")
        args, current = [], []
        pos = index + 2
        while pos < len(tokens) and tokens[pos].group() not in {"(", ";", "{", "}"}:
            word = tokens[pos].group()
            if word in {",", ")"}:
                actual = LVALUE.fullmatch(" ".join(current))
                if not actual:
                    raise ValueError("ISF sorting network arguments must be local names or literal array cells")
                args.append((actual.group(), actual[1]))
                current = []
                if word == ")":
                    break
            else:
                current.append(word)
                if len(current) > 4:
                    raise ValueError("ISF sorting network arguments must be local names or literal array cells")
            pos += 1
        if (
            len(args) != network.arity or len({target for target, _ in args}) != len(args)
            or pos + 1 >= len(tokens) or tokens[pos].group() != ")" or tokens[pos+1].group() != ";"
            or {name for _, name in args} & {scratch for scratch, _, _ in network.exchanges}
            or {name for _, name in args} & networks.keys()
        ):
            raise ValueError("ISF sorting network needs distinct arguments and separate scratch storage")
        edits = []
        for scratch, left, right in network.exchanges:
            a, b = args[left][0], args[right][0]
            edits.append(f"{scratch} = {a}; {a} = min({a}, {b}); {b} = max({scratch}, {b});")
        expanded = "{ " + " ".join(edits) + " }"
        prefix = source[start:token.start()]
        length += len(prefix)+len(expanded)
        if length > limit:
            raise ValueError("ISF sorting network expansion exceeds its source limit")
        parts.extend((prefix,expanded))
        start, index = tokens[pos+1].end(), pos+2
    if length + len(source) - start > limit:
        raise ValueError("ISF sorting network expansion exceeds its source limit")
    parts.append(source[start:])
    return "".join(parts)


# This exact row-major gather fills all nine slots once, in the authored order.
# The unrolled body goes through ordinary binding and array flow checking.
_GRID = re.compile(
    rf"for \( int (?P<x>{IDENT}) = - 1 ; (?P=x) <= 1 ; \+\+ (?P=x) \) \{{ "
    rf"for \( int (?P<y>{IDENT}) = - 1 ; (?P=y) <= 1 ; \+\+ (?P=y) \) \{{ "
    rf"vec2 (?P<offset>{IDENT}) = vec2 \( float \( (?P=x) \) , float \( (?P=y) \) \) ; "
    rf"(?P<target>{IDENT}) \[ \( (?P=x) \+ 1 \) \* 3 \+ \( (?P=y) \+ 1 \) \] = "
    rf"IMG_PIXEL \( (?P<sampler>{IDENT}) , gl_FragCoord \. xy \+ (?P=offset) \* (?P<radius>{IDENT}) \) ; \}} \}}"
)


def lower_grid_gathers(source, limit, max_tokens):
    tokens = _tokens(source,max_tokens=max_tokens)
    pieces, start, length, count = [], 0, 0, 0
    for i, token in enumerate(tokens):
        if token.value != "for":
            continue
        words = " ".join(t.value for t in tokens[i:i+80])
        match = _GRID.match(words)
        if match is None or len(set(match.groupdict().values())) != len(match.groupdict()):
            continue
        _, _, offset, target, sampler, radius = match.groups()
        stop = tokens[i+len(match[0].split())-1].end
        body = " ".join(
            f"{{ vec2 {offset} = vec2({x}.0, {y}.0); "
            f"{target}[{(x+1)*3+y+1}] = IMG_PIXEL({sampler}, gl_FragCoord.xy + {offset} * {radius}); }}"
            for x in (-1,0,1) for y in (-1,0,1)
        )
        prefix = source[start:token.start]
        length += len(prefix)+len(body)+4
        if length > limit:
            raise ValueError("ISF 3×3 gather expansion exceeds its source limit")
        pieces.extend((prefix,"{ ",body," }"))
        start = stop
        count += 1
    if length + len(source) - start > limit:
        raise ValueError("ISF 3×3 gather expansion exceeds its source limit")
    pieces.append(source[start:])
    return "".join(pieces),count
