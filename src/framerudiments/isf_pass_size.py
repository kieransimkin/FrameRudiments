"""Static ISF target dimension expressions with exact, bounded integer results."""

from fractions import Fraction
import re

MAX_PASS_SIDE = 2048
DECIMAL = r"[0-9]{1,4}(?:\.[0-9]{1,6})?"
FIXED = re.compile(r"[0-9]{1,4}(?:\.0{1,6})?")
CONTROL = r"\$([A-Za-z_][A-Za-z_0-9]{0,63})"
SPACES = re.compile(r"[ \t]+")


def _fixed(value):
    return int(value.split(".")[0])


def _control_size(name, declarations, values, minimum, maximum):
    """Get a configuration-time scalar, or its upper bound for static planning."""
    row = next((row for row in declarations if row.get("name") == name), {})
    if (
        name in {"WIDTH", "HEIGHT", "progress"}
        or row.get("type") not in {"float", "long"}
        or not minimum <= row.get("minimum", -1) <= row.get("maximum", maximum + 1) <= maximum
    ):
        raise ValueError(
            f"ISF bounded scale or size ${name} needs a non-timed float/long with MIN/MAX in [{minimum}, {maximum}]"
        )
    value = row["maximum"] if values is None else values.get(name)
    accepted = (int,) if row["type"] == "long" else (int, float)
    if type(value) not in accepted or not row["minimum"] <= value <= row["maximum"]:
        raise ValueError(f"ISF pass size ${name} needs a configured value within its declared range")
    return Fraction(str(value))


def pass_dimension(value, field, base, *, declarations=(), values=None):
    """Admit fixed or control-sized targets without evaluating arbitrary expressions."""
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
    elif (match := re.fullmatch(rf"max\(({FIXED.pattern}),(.+)\)", expression)) is not None:
        minimum, expression = match.groups()
    else:
        minimum = None
    if minimum is not None:
        floor_size = _fixed(minimum)
        if not 1 <= floor_size <= MAX_PASS_SIDE:
            raise ValueError(error)
    if expression.startswith("floor(") and expression.endswith(")"):
        expression = expression[6:-1]
    if (control := re.fullmatch(rf"\${field}\*{CONTROL}", expression)) is not None:
        scale = _control_size(control[1], declarations, values, 0, 1)
        return max(floor_size, base * scale.numerator // scale.denominator)
    if expression != f"${field}" and (control := re.fullmatch(CONTROL, expression)) is not None:
        if control[1] in {"WIDTH", "HEIGHT"}:
            raise ValueError(error)
        dimension = _control_size(control[1], declarations, values, 1, MAX_PASS_SIDE)
        return max(floor_size, dimension.numerator // dimension.denominator)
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
