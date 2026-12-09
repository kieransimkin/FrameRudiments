"""Static ISF target dimension expressions with exact, bounded integer results."""

from fractions import Fraction
import re

MAX_PASS_SIDE = 2048
DECIMAL = r"[0-9]{1,4}(?:\.[0-9]{1,6})?"
FIXED = re.compile(r"[0-9]{1,4}(?:\.0{1,6})?")
SPACES = re.compile(r"[ \t]+")


def _fixed(value):
    return int(value.split(".")[0])


def pass_dimension(value, field, base):
    """Admit a fixed size or a shrinking function of its own output axis."""
    error = f"ISF {field} supports a fixed integer or a bounded scale of ${field}"
    if type(value) is int:
        if 1 <= value <= MAX_PASS_SIDE:
            return value
        raise ValueError(error)
    if not isinstance(value, str) or len(value) > 96:
        raise ValueError(error)
    if re.search(r"(?<=[A-Za-z0-9_.$])[ \t]+(?=[A-Za-z0-9_.$])", value):
        raise ValueError(error)
    expression = SPACES.sub("", value)
    if FIXED.fullmatch(expression):
        dimension = _fixed(expression)
        if 1 <= dimension <= MAX_PASS_SIDE:
            return dimension
        raise ValueError(error)
    floor_size = 1
    if (match := re.fullmatch(rf"max\((.+),({FIXED.pattern})\)", expression)) is not None:
        expression, minimum = match.groups()
        floor_size = _fixed(minimum)
        if not 1 <= floor_size <= MAX_PASS_SIDE:
            raise ValueError(error)
    if expression.startswith("floor(") and expression.endswith(")"):
        expression = expression[6:-1]
    match = re.fullmatch(
        rf"\${field}(?:([*/])({DECIMAL})|\*min\(\(({DECIMAL})\),1(?:\.0{{1,6}})?\))?", expression
    )
    if match is None:
        raise ValueError(error)
    op, number, limited = match.groups()
    factor = Fraction(number or limited or "1")
    if limited is not None:
        factor = min(factor, 1)
    if op == "/":
        if not 1 <= factor <= MAX_PASS_SIDE:
            raise ValueError(error)
        factor = 1 / factor
    if not 0 < factor <= 1:
        raise ValueError(error)
    return max(floor_size, base * factor.numerator // factor.denominator)
