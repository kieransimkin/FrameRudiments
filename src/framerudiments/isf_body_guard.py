"""Check bounded ISF control flow without changing the GL transition grammar."""

from collections import Counter
import re

from .gl_shader_guard import (
    HOST_PRIVATE,
    FORBIDDEN_STATEMENTS,
    PURE_CALLS,
    VALUE_TYPES as COMMON_VALUE_TYPES,
    _Checker,
    _tokens,
)

from .isf_compat import LEGACY_FUNCTION_PREFIX
from .isf_circle_trail import TRAIL_CURSOR
from .isf_palette import PALETTE_PREFIX, palette_constant, palette_lookup

MAX_ISF_SOURCE_TOKENS = 4096
MAX_ISF_BODY_TOKENS = 3072
MAX_EXPRESSION_WORK = 8192
MAX_STEPS = 256
MAX_EXPANDED_CALLS = 384
# These are whole-source admission budgets, not the per-draw limits. Static
# complexity stays bounded even when the runtime cost uses exclusive arms.
MAX_PASS_CHAIN_STEPS = 1024
MAX_PASS_CHAIN_CALLS = 1536
MAX_PASS_CHAIN_EXPRESSION_WORK = 32768
WORK_FIELDS = ("expanded_steps", "expanded_calls", "expanded_expression_tokens")
MAX_DIRECT_CALLS = 128
MAX_BLOCK_DEPTH = 6
MAX_IF_ARMS = 20
MAX_LOOP_DEPTH = 2
MAX_TRIPS = 16
MAX_CONTROL_TRIPS = 32
# At most two destinations ever run these statistics. Their combined
# expanded-work ceiling is 32 ordinary invocations per destination, not
# a relaxation for any full-size or dynamically sized pass.
MAX_MICRO_TRIPS = 256
MICRO_WORK_FACTOR = 32
MAX_HELPERS = 16
OVERLOAD_VECTOR_TYPES = frozenset({"vec2", "vec3", "vec4"})
# A call selects one implementation. Independently take the maximum for
# each safety metric, even when the exact GLSL overload is statically apparent.
HELPER_WORST_COST = frozenset({"expanded_steps", "expanded_calls", "expanded_expression_tokens", "helper_depth"})
MAX_RECORDS = 4
MAX_RECORD_FIELDS = 4
RECORD_NAME = re.compile(r"[A-Z][A-Za-z0-9_]{0,31}")
FIELD_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
MAX_CONSTANTS = 8
MAX_ALIASES = 8
MAX_LOOP_BOUND = 32767
MAX_FLOAT_LITERAL = 1e10
# A leading zero can make a GLSL integer octal; trip counting uses decimal only.
DECIMAL_INTEGER = re.compile(r"(?:0|[1-9][0-9]{0,4})")
WHOLE_FLOAT = re.compile(r"(0|[1-9][0-9]{0,4})\.0*|\.0+")
WRAPPER = "isf_run_fragment"
MAX_PARAMETERS = 12
MAX_DECLARATORS = 12
MAX_ARRAY_LENGTH = 16
MAX_ARRAY_ELEMENTS = 64
MATRIX_TYPES = frozenset({"mat2", "mat3", "mat4"})
LOCAL_BUILTIN_SHADOWS = frozenset({"distance"})
PASS_SNAPSHOT_CALLS = frozenset({"IMG_PIXEL", "IMG_NORM_PIXEL"})
IMAGE_CALLS = PASS_SNAPSHOT_CALLS | {"IMG_SIZE", "IMG_THIS_PIXEL", "IMG_THIS_NORM_PIXEL"}
LOCAL_PRECISION = frozenset({"highp", "mediump", "lowp"})
PRECISION_TYPES = (COMMON_VALUE_TYPES | MATRIX_TYPES) - {"bool", "bvec2", "bvec3", "bvec4"}
VALUE_TYPES = COMMON_VALUE_TYPES | MATRIX_TYPES
ISF_PURE_CALLS = (PURE_CALLS - {"getFromColor", "getToColor"}) | MATRIX_TYPES | {
    "transpose", "determinant", "matrixCompMult",
}
MAX_HELPER_DEPTH = 6
OUTPUT = "isf_host_colour"
FRAGMENT_RESULT = "isf_fragment_output"
ISF_PRIVATE = (HOST_PRIVATE - {"out_color"}) | {FRAGMENT_RESULT}
SWIZZLE_FAMILIES = ("xyzw", "rgba", "stpq")


# A flat, ordered weighted RGB reduction can be emitted without any loop
# header operations. Guard the original bindings and charge every sample/helper
# and arithmetic expression at every tap. This is not a general loop exception.
_RADIAL_TAP_COUNT = 41
_RADIAL_BLOCK_TOKENS = 47
_TAP_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_RADIAL_REDUCTION = re.compile(
    rf"\{{ float (?P<f>{_TAP_NAME}) = \( (?P<i>{_TAP_NAME}) \+ {_TAP_NAME} \) / 40\.0* ; "
    rf"float (?P<w>{_TAP_NAME}) = 4\.0* \* \( (?P=f) - (?P=f) \* (?P=f) \) ; "
    rf"{_TAP_NAME} \+= (?P<tap>{_TAP_NAME}) \( {_TAP_NAME} \+ {_TAP_NAME} "
    rf"\* (?P=f) \* {_TAP_NAME} , {_TAP_NAME} \) \* (?P=w) ; "
    rf"{_TAP_NAME} \+= (?P=w) ; \}}"
)


def _decimal_case(words):
    if len(words) == 1 and DECIMAL_INTEGER.fullmatch(words[0]):
        return int(words[0])
    if len(words) == 2 and words[0] == "-" and DECIMAL_INTEGER.fullmatch(words[1]):
        return -int(words[1])
    return None


def _choice_argument(tokens, opening, position, arity):
    """Recover one argument, without mistaking nested commas for separators."""
    depth, count, start = 1, 0, opening + 1
    argument = None
    for i in range(start, len(tokens)):
        value = tokens[i].value
        if depth == 1 and value in {"?", ":"}:
            # The unparenthesized middle of a ternary can contain a comma.
            break
        if depth == 1 and value in {",", ")"}:
            if i == start:
                break
            if count == position:
                argument = [token.value for token in tokens[start:i]]
            count += 1
            if value == ")":
                if count == arity:
                    return argument
                break
            start = i + 1
        elif value in {"(", "["}:
            depth += 1
        elif value in {")", "]"}:
            depth -= 1
    raise ValueError("ISF choice-dispatch helper needs an unambiguous argument list")


def _array_length(kind):
    return int(kind.rsplit("[", 1)[1][:-1]) if kind.endswith("]") else 0


def _array_extent(parser):
    parser.take("[")
    size = parser.take().value
    if not DECIMAL_INTEGER.fullmatch(size) or not 1 <= int(size) <= MAX_ARRAY_LENGTH:
        raise ValueError("ISF arrays need an explicit length of 1..16")
    parser.take("]")
    return int(size)


def _array_constructor(parser, kind, length, element):
    parser.take(kind)
    parser.take("[")
    if parser.peek() != "]" and parser.take().value != str(length):
        raise ValueError("ISF array constructor length must match the declaration")
    parser.take("]")
    parser.take("(")
    for i in range(length):
        ending = element()
        if ending != (")" if i == length - 1 else ","):
            raise ValueError("ISF array constructor requires exactly one value per element")


def _all_components(kind):
    if length := _array_length(kind):
        return (1 << length) - 1
    return (1 << int(kind[-1])) - 1 if kind.endswith(("2", "3", "4")) and "vec" in kind else 1


def _component_mask(kind, swizzle, *, write=False):
    family = next((f for f in SWIZZLE_FAMILIES if all(ch in f for ch in swizzle)), "")
    if _array_length(kind) or "vec" not in kind or not 1 <= len(swizzle) <= 4 or not family:
        raise ValueError("ISF swizzle needs vector components from one naming family")
    indices = {family.index(ch) for ch in swizzle}
    mask = sum(1 << i for i in indices)
    if mask & ~_all_components(kind) or (write and len(indices) != len(swizzle)):
        raise ValueError("ISF swizzle is outside the vector or repeats a written component")
    return mask


def _index_mask(kind, index):
    if "vec" not in kind or index not in {"0", "1", "2", "3"}:
        raise ValueError("ISF vector indexing requires a literal component of a declared vector")
    mask = 1 << int(index)
    if mask & ~_all_components(kind):
        raise ValueError("ISF vector index is outside the vector")
    return mask


class ISFBodyChecker(_Checker):
    def __init__(
        self, source, uniforms, helpers, *, functions=None, reserved=(), loop_constants=None, pass_targets=(),
        local_controls=(), local_callables=(), control_bounds=None, control_choices=None, float_bounds=None, records=None,
        micro_passes=None, circle_trail=False,
    ):
        self.functions = {} if functions is None else functions
        self.records = {} if records is None else records
        self.reserved = {OUTPUT, WRAPPER, "isf_arg", *LOCAL_PRECISION, *reserved, *self.records}
        self.pass_targets = frozenset(pass_targets)
        self.feedback_snapshots = 0
        self.local_controls = frozenset(local_controls)
        self.local_callables = LOCAL_BUILTIN_SHADOWS | frozenset(local_callables)
        self.scoped_value_bindings = 0
        self.control_bounds = control_bounds or {}
        self.float_bounds = float_bounds or {}
        self.float_loop_aliases = {}
        self.zero_witness = None
        self.zero_witnesses = 0
        self.counted_witness = None
        self.counted_witnesses = 0
        self.bounded_float_loops = 0
        self.control_choices = control_choices or {}
        self.exhaustive_choice_chains = 0
        self.micro_passes = micro_passes or {}
        self.circle_trail = circle_trail
        self.micro_active = False
        self.micro_fixed_loops = 0
        self.micro_work = {}
        self.pass_budget_chains = 0
        self.pass_read_scopes = []
        self.pass_budget_extra = (0, 0, 0)
        self.unevaluated_initializers = 0
        self.unevaluated_work = (0, 0, 0)
        self.choice_parameters = {}
        self.choice_contract = None
        self.inlined_image_reads = 0
        self.discarded_image_reads = 0
        self.loop_aliases = {}
        self.control_loops = 0
        self.helper_depth = 0
        self.loop_constants = {} if loop_constants is None else loop_constants
        super().__init__(
            _tokens(source, max_tokens=MAX_ISF_BODY_TOKENS),
            host_uniforms=uniforms,
            host_private=ISF_PRIVATE,
            max_calls=MAX_DIRECT_CALLS,
            pure_calls=ISF_PURE_CALLS | helpers | self.functions.keys() | self.records.keys(),
        )
        self.identifier_counts = Counter(t.value for t in self.tokens if t.category == "id")
        # A direct int copy of a declared control is usable only if its
        # declaration is its sole write anywhere in this function.
        writes = {"=", "+=", "-=", "*=", "/=", "++", "--"}
        self.bound_writes = Counter(
            token.value for i, token in enumerate(self.tokens)
            if token.category == "id" and (
                (i + 1 < len(self.tokens) and self.tokens[i + 1].value in writes)
                or (i and self.tokens[i - 1].value in {"++", "--"})
            )
        )
        self.expanded_steps = 0
        self.expanded_calls = 0
        self.expanded_expression_tokens = 0
        self.loops = 0
        self.unrolled_radial_taps = 0
        self.unrolled_radial_tokens = 0
        self.branches = 0
        self.deferred_locals = 0
        self.short_arms = 0
        self.return_sites = 0
        self.component_initializers = 0
        self.literal_indices = 0
        self.counted_indices = 0
        self.counter_ranges = {}
        self.loop_exits = []
        self.break_sites = 0
        self.continue_sites = 0
        self.array_elements = 0
        self.clamped_indices = []
        self.compatibility_edits = []
        self.empty_statements = 0
        self.local_precision_qualifiers = 0
        self.source = source

    def _variable(self, token, current):
        return super()._variable(token, set(current) | self.reserved)

    def _numeric_limit(self, literal):
        # Decimal point/exponent makes this a float literal, not a GLSL int.
        # Loop and index parsers keep their own independent, smaller bounds.
        return MAX_FLOAT_LITERAL if any(mark in literal for mark in ".eE") else super()._numeric_limit(literal)

    def _charge(self, multiplier, calls=0, *, steps=1):
        self.expanded_steps += multiplier * steps
        self.expanded_calls += multiplier * calls
        factor = MICRO_WORK_FACTOR if self.micro_active else 1
        if self.expanded_steps > MAX_STEPS * factor or self.expanded_calls > MAX_EXPANDED_CALLS * factor:
            raise ValueError("ISF expanded control-flow work exceeds its static budget")

    def _value_components(self, kind):
        return (1 << len(self.records[kind])) - 1 if kind in self.records else _all_components(kind)

    def _value_member(self, kind, name, *, write=False):
        if kind not in self.records:
            return _component_mask(kind, name, write=write)
        try:
            return 1 << self.records[kind].index(name)
        except ValueError:
            raise ValueError(f"ISF record {kind} has no field {name}") from None

    def _declared_field(self, visible, start):
        if self.index - start < 2:
            return False
        kind = visible.get(self.tokens[self.index - 2].value)
        if kind not in self.records:
            return False
        if (
            (self.index - start >= 3 and self.tokens[self.index - 3].value == ".")
            or (self.index + 1 < len(self.tokens) and self.tokens[self.index + 1].value == "(")
        ):
            raise ValueError("ISF record fields are scalar members of a declared value, not methods")
        self._value_member(kind, self.tokens[self.index].value)
        return True

    def _vector_access_mask(self, kind, index):
        if kind in self.records:
            raise ValueError("ISF records use field names, not subscripts")
        if index not in self.counter_ranges:
            return _index_mask(kind, index)
        lo, hi = self.counter_ranges[index]
        if "vec" not in kind or lo < 0 or hi >= int(kind[-1]):
            raise ValueError("ISF loop index range is outside the vector")
        return ((1 << (hi - lo + 1)) - 1) << lo

    def _array_access(self, length, index, *, delta=0, clamp=False):
        if index in self.counter_ranges:
            lo, hi = self.counter_ranges[index]
            lo, hi = lo + delta, hi + delta
        elif DECIMAL_INTEGER.fullmatch(index) and not delta:
            lo = hi = int(index)
        elif clamp:
            return (1 << length) - 1
        else:
            raise ValueError("ISF array index must be a literal or a fixed loop counter")
        if not 0 <= lo <= hi < length:
            raise ValueError("ISF array index is outside the fixed array")
        return ((1 << (hi - lo + 1)) - 1) << lo

    def rendered_source(self):
        parts, end = [], 0
        for lo, hi, value in sorted(self.clamped_indices + self.compatibility_edits):
            parts.extend((self.source[end:lo], value))
            end = hi
        return "".join(parts) + self.source[end:]

    def _record_index(self, index):
        if index in self.counter_ranges:
            self.counted_indices += 1
        else:
            self.literal_indices += 1

    def _expr(self, names, multiplier, stop=";", *, pending=None, readonly=()):
        before = self.calls
        start = self.index

        array_masks = {}
        clamps_before = len(self.clamped_indices)

        def validate_index(tokens, pos, start):
            if (
                pos <= start
                or pos + 2 >= len(tokens)
                or (pos - 2 >= start and tokens[pos - 2].value == ".")
            ):
                raise ValueError("ISF indexing requires a single literal component or a checked index on a declared value")
            kind = names.get(tokens[pos - 1].value, "")
            if length := _array_length(kind):
                i = tokens[pos + 1].value
                end = pos + 2
                delta = 0
                if (
                    end + 2 < len(tokens)
                    and tokens[end].value in {"+", "-"}
                    and DECIMAL_INTEGER.fullmatch(tokens[end + 1].value)
                    and int(tokens[end + 1].value) <= MAX_ARRAY_LENGTH
                    and names.get(i) == "int"
                ):
                    delta = int(tokens[end + 1].value) * (-1 if tokens[end].value == "-" else 1)
                    end += 2
                if tokens[end].value != "]":
                    raise ValueError("ISF array reads require a literal or an integer name with a small offset")
                clamp = names.get(i) == "int" and i not in self.counter_ranges
                array_masks[pos - 1] = self._array_access(length, i, delta=delta, clamp=clamp)
                if clamp:
                    # Clamp before adding the offset so no integer overflow is
                    # introduced. All originally in-range addresses are unchanged.
                    expr = f"clamp({i}, {-delta}, {length - 1 - delta})"
                    if delta:
                        expr = f"({expr} {'+' if delta > 0 else '-'} {abs(delta)})"
                    self.clamped_indices.append((tokens[pos + 1].start, tokens[end].start, expr))
                else:
                    self._record_index(i)
                return end + 1
            if tokens[pos + 2].value != "]":
                raise ValueError("ISF vector indexing requires a single literal component")
            if pos - 3 >= start and tokens[pos - 2].value == "(" and tokens[pos - 1].value == ")":
                # Lowered global aliases are checked zero-argument getters.
                kind = self.functions.get(tokens[pos - 3].value, {}).get("global_alias_type", "")
            index = tokens[pos + 1].value
            if kind in MATRIX_TYPES:
                if index not in {"0", "1", "2", "3"} or int(index) >= int(kind[-1]):
                    raise ValueError("ISF matrix indexing requires an in-range literal column")
            else:
                self._vector_access_mask(kind, index)
            self._record_index(index)
            return pos + 3

        self.expression(names, stop=stop, vector_index=validate_index)
        new_clamps = len(self.clamped_indices) - clamps_before
        if self.calls + len(self.clamped_indices) > MAX_DIRECT_CALLS:
            raise ValueError("ISF function call budget exceeded by array bounds checks")
        tokens = self.tokens[start : self.index]
        for i, token in enumerate(tokens):
            name = token.value
            if name in IMAGE_CALLS and i + 2 < len(tokens) and tokens[i + 1].value == "(":
                sampled = tokens[i + 2].value
                if sampled in self.pass_targets and names.get(sampled) == "vec4":
                    raise ValueError("ISF feedback snapshot is a value, not a sampler")
            if i > 0 and tokens[i - 1].value == ".":
                continue
            kind = names.get(name, "")
            if kind and name in self.local_callables and i + 1 < len(tokens) and tokens[i + 1].value == "(":
                raise ValueError("ISF a local value is not callable")
            if name in self.pass_targets and kind == "sampler2D" and i + 1 < len(tokens) and tokens[i + 1].value == ".":
                raise ValueError("ISF pass sampler cannot use a value swizzle")
            if _array_length(kind) and i + start not in array_masks:
                raise ValueError("ISF local arrays may only be read one element at a time")
            if not pending or name not in pending:
                continue
            read_mask = self._value_components(kind)
            if i + start in array_masks:
                read_mask = array_masks[i + start]
            elif i + 2 < len(tokens):
                accessor = tokens[i + 1].value
                if accessor == ".":
                    read_mask = self._value_member(kind, tokens[i + 2].value)
                elif accessor == "[" and kind not in MATRIX_TYPES:
                    read_mask = self._vector_access_mask(kind, tokens[i + 2].value)
            if pending[name] & read_mask:
                raise ValueError(
                    f"GL shader unknown or inaccessible identifier: {name} (uninitialized components)"
                )
        steps, calls = 1, self.calls - before + new_clamps
        work = len(tokens) + 12 * new_clamps
        for i, (token, next_token) in enumerate(zip(tokens, tokens[1:])):
            if next_token.value == "(" and token.value in self.records:
                count = len(self.records[token.value])
                _choice_argument(tokens, i + 1, 0, count)
                work += count
            if next_token.value == "(" and token.value in self.functions:
                helper = self.functions[token.value]
                if (
                    (sampler := helper.get("image_forward")) and names.get(sampler) == "sampler2D"
                    and (not i or tokens[i - 1].value != ".")
                ):
                    try:
                        _choice_argument(tokens, i + 1, 0, 1)
                    except ValueError:
                        # Preserve the original GLSL and charge if we cannot
                        # isolate one argument unambiguously.
                        pass
                    else:
                        self.compatibility_edits.append((token.start, next_token.end, f"IMG_NORM_PIXEL({sampler}, "))
                        self.inlined_image_reads += 1
                        work += 2  # Added sampler name and comma; one sample is still charged.
                        continue
                if contract := helper.get("choice_contract"):
                    position, arity, accepted = contract
                    arg = _choice_argument(tokens, i + 1, position, arity)
                    value = _decimal_case(arg)
                    if len(arg) == 1 and arg[0] in readonly and names.get(arg[0]) == "int":
                        domain = self.control_choices.get(arg[0], ())
                    else:
                        domain = () if value is None else {value}
                    if not domain or not accepted.issuperset(domain):
                        raise ValueError("ISF choice-dispatch helper argument is not proved in its declared cases")
                self.helper_depth = max(self.helper_depth, helper["helper_depth"] + 1)
                if self.helper_depth > MAX_HELPER_DEPTH:
                    raise ValueError("ISF helper call chain exceeds its static depth limit")
                steps += helper["expanded_steps"]
                calls += helper["expanded_calls"]
                work += helper["expanded_expression_tokens"]
        self.expanded_expression_tokens += multiplier * work
        if self.expanded_expression_tokens > MAX_EXPRESSION_WORK * (MICRO_WORK_FACTOR if self.micro_active else 1):
            raise ValueError("ISF expanded expression tokens exceed the static budget")
        self._charge(multiplier, calls, steps=steps)
        if isinstance(stop, str):
            return self.take(stop).value
        ending = self.take().value
        if ending not in stop:
            raise ValueError("ISF declaration needs a comma or semicolon")
        return ending

    def _literal(self, *, whole_float=False):
        negative = self.peek() == "-"
        if negative:
            self.take("-")
        token = self.take()
        if whole_float:
            if not WHOLE_FLOAT.fullmatch(token.value):
                raise ValueError("ISF float loop requires literal whole-number float bounds")
            value = int(token.value.split(".", 1)[0] or 0)
        elif DECIMAL_INTEGER.fullmatch(token.value):
            value = int(token.value)
        elif not negative and token.value in self.loop_constants:
            value = self.loop_constants[token.value]
        else:
            raise ValueError("ISF for loop requires fixed decimal integer bounds or literal integer constants")
        if abs(value) > MAX_LOOP_BOUND:
            raise ValueError("ISF for loop bound is outside the supported integer range")
        return -value if negative else value

    def _arm(self, visible, readonly, pending, scale, depth, loop_depth, helper):
        if depth > MAX_BLOCK_DEPTH:
            raise ValueError("ISF branch nesting exceeds its static limit")
        if self.peek() == "{":
            return self._block(
                visible, readonly, scale, depth, loop_depth, pending=pending, nested=True, helper=helper
            )
        if self.peek() != "if":
            self.short_arms += 1
        return self._statement(
            dict(visible),
            set(readonly),
            dict(pending),
            scale,
            depth,
            loop_depth,
            helper=helper,
            allow_declaration=False,
        )

    @staticmethod
    def _join_flow(outcomes, visible):
        live = [flow for flow in outcomes if flow is not None]
        if not live:
            return None
        merged = {}
        for flow in live:
            for name, missing in flow.items():
                if name in visible:
                    merged[name] = merged.get(name, 0) | missing
        return merged

    def _choice_equality(self, start, visible, selectors):
        words = [token.value for token in self.tokens[start : self.index - 1]]
        if words.count("==") != 1:
            return None
        pivot = words.index("==")
        for lhs, rhs in ((words[:pivot], words[pivot + 1 :]), (words[pivot + 1 :], words[:pivot])):
            if len(lhs) == 1 and lhs[0] in selectors and visible.get(lhs[0]) == "int":
                if (value := _decimal_case(rhs)) is not None:
                    return lhs[0], value
        return None

    def _is_pass_chain(self):
        """Recognize only complete braced host-pass chains before charging."""
        tokens = self.tokens
        index = self.index
        seen = set()
        while True:
            words = [token.value for token in tokens[index:index + 7]]
            if (
                len(words) != 7 or words[:4] != ["if", "(", "PASSINDEX", "=="]
                or words[5:] != [")", "{"] or not DECIMAL_INTEGER.fullmatch(words[4])
                or words[4] in seen
            ):
                return False
            seen.add(words[4])
            index += 7
            nesting = 1
            while index < len(tokens) and nesting:
                value = tokens[index].value
                nesting += (value == "{") - (value == "}")
                index += 1
            if nesting:
                return False
            if index == len(tokens) or tokens[index].value != "else":
                return len(seen) > 1
            index += 1
            if index == len(tokens):
                return False
            if tokens[index].value == "{":
                return True

    def _named_reads(self, tokens):
        # Treat every mention as a read, including size queries, local pass
        # snapshots and mentions in unreachable pixel branches.
        return {token.value for token in tokens if token.value in self.pass_targets}

    def checked_pass_reads(self, count, helpers):
        if count is None or len(self.pass_read_scopes) != 1:
            return None
        lo, hi, reads = self.pass_read_scopes[0]
        if self._named_reads(self.tokens[:lo] + self.tokens[hi:]):
            return None
        if any(re.search(rf"\b{re.escape(name)}\b", helpers) for name in self.pass_targets):
            return None
        indices = set(range(count))
        covered = reads.keys() - {None}
        if not covered <= indices or (covered != indices and None not in reads):
            return None
        return [sorted(reads.get(index, reads.get(None, ()))) for index in range(count)]

    def _work(self):
        return tuple(getattr(self, key) for key in WORK_FIELDS)

    def _set_work(self, work):
        for key, value in zip(WORK_FIELDS, work, strict=True):
            setattr(self, key, value)
        if self.expanded_steps > MAX_STEPS or self.expanded_calls > MAX_EXPANDED_CALLS:
            raise ValueError("ISF expanded control-flow work exceeds its static budget")
        if self.expanded_expression_tokens > MAX_EXPRESSION_WORK:
            raise ValueError("ISF expanded expression tokens exceed the static budget")

    def _pass_budget(self):
        return tuple(a + b for a, b in zip(self._work(), self.pass_budget_extra, strict=True))

    def _branch(self, visible, readonly, pending, scale, depth, loop_depth, helper):
        # A direct else-if chain is a list of alternatives, not nested bodies.
        outcomes = []
        selector, seen = None, set()
        # Parameter contracts are only inferred for a whole helper dispatch:
        # no preamble can mutate the argument before its first comparison.
        parameters = self.choice_parameters if helper and depth == 0 and self.index == 0 else {}
        counted = self.counter_ranges.keys() & readonly
        controls = self.control_choices.keys() & readonly if not helper else set()
        selectors = parameters.keys() | counted | controls
        simple_choices = bool(selectors)
        pass_chain = (
            not helper and depth == 0 and self.pass_targets and "PASSINDEX" in readonly
            and visible.get("PASSINDEX") == "int" and self._is_pass_chain()
        )
        arm_costs = []
        pass_reads = {}
        chain_start = self.index

        def arm(arm_pending=pending, *, pass_index=None):
            start_index = self.index
            before = self._work() if pass_chain else ()
            tiny = pass_chain and pass_index in self.micro_passes
            loops_before = self.micro_fixed_loops
            was_active = self.micro_active
            self.micro_active = tiny or was_active
            if tiny:
                self._set_work((0, 0, 0))
            try:
                flow = self._arm(visible, readonly, arm_pending, scale, depth + 1, loop_depth, helper)
            finally:
                self.micro_active = was_active
            if pass_chain:
                charge = self._work() if tiny else tuple(a - b for a, b in zip(self._work(), before, strict=True))
                ordinary = (MAX_STEPS, MAX_EXPANDED_CALLS, MAX_EXPRESSION_WORK)
                if tiny and (
                    self.micro_fixed_loops != loops_before
                    or any(x > cap for x, cap in zip(charge, ordinary, strict=True))
                ):
                    previous = self.micro_work.get(pass_index, (0, 0, 0))
                    self.micro_work[pass_index] = tuple(a + b for a, b in zip(previous, charge, strict=True))
                    charge = (0, 0, 0)
                arm_costs.append(charge)
                pass_reads[pass_index] = self._named_reads(self.tokens[start_index:self.index])
                self._set_work(before)
            return flow

        first_seed = None
        witnessed = []
        unique_choices = True
        while True:
            if len(outcomes) >= MAX_IF_ARMS:
                raise ValueError("ISF flat branch chain exceeds its static arm limit")
            condition_start = self.take("if").start
            self.take("(")
            start = self.index
            self._expr(visible, scale, ")", pending=pending, readonly=readonly)
            condition_end = self.tokens[self.index - 1].end
            case = None
            if simple_choices:
                case = self._choice_equality(start, visible, selectors)
                if case is None or (selector is not None and case[0] != selector):
                    simple_choices = False
                else:
                    selector, value = case
                    unique_choices &= value not in seen
                    seen.add(value)
            witness = self._zero_test(start, depth) if not outcomes else None
            self.branches += 1
            hit = arm(pass_index=int(self.tokens[start + 2].value) if pass_chain else None)
            outcomes.append(hit)
            witnessed.append((case, hit))
            if witness is not None and hit is not None:
                _, _, starts_at_zero, outside, assigned = witness
                fresh = {name: missing & ~hit.get(name, 0) for name, missing in pending.items() if name in outside}
                for name, mask in fresh.items():
                    assigned[name] = assigned.get(name, 0) | mask
                if starts_at_zero:
                    first_seed = self._apply_witness(pending, fresh)
            if self.peek() != "else":
                # Only remove the implicit fallthrough. Every explicit arm is
                # still checked, joined and charged, even for impossible values.
                if (
                    simple_choices and selector in parameters and self.peek() is None
                    and len(outcomes) >= 2 and all(flow is None for flow in outcomes)
                ):
                    self.choice_contract = (parameters[selector], len(self.parameters), frozenset(seen))
                    # The driver sees a syntactically total helper. Calls with
                    # a value outside these cases cannot reach compilation.
                    self.compatibility_edits.append((condition_start, condition_end, " "))
                elif simple_choices and (
                    (selector in controls and self.control_choices[selector] <= seen)
                    or (selector in counted and set(range(
                        self.counter_ranges[selector][0], self.counter_ranges[selector][1] + 1
                    )) <= seen)
                ):
                    self.exhaustive_choice_chains += 1
                else:
                    outcomes.append(pending)
                break
            self.take("else")
            if self.peek() != "if":
                outcomes.append(arm(first_seed if len(outcomes) == 1 and first_seed is not None else pending))
                break
        counted_witness = self.counted_witness
        if (
            simple_choices and unique_choices and counted_witness is not None
            and (selector, depth) == counted_witness[:2]
        ):
            # The loop visits these exact cases, on every path, at this block
            # depth. Remember their writes only at loop exit, not during an
            # arbitrary iteration where one or more cases may not have fired.
            _, _, guaranteed, outside, assigned = counted_witness
            for (_, value), hit in witnessed:
                if value in guaranteed and hit is not None:
                    for name in outside & pending.keys():
                        missing = pending[name]
                        assigned[name] = assigned.get(name, 0) | (missing & ~hit.get(name, 0))
        if pass_chain:
            # All tests cost work; only one body can run in a draw, even
            # across lanes. Every body still passes full flow/syntax checks.
            maximum = tuple(max(costs) for costs in zip(*arm_costs))
            gross = tuple(sum(costs) for costs in zip(*arm_costs))
            self._set_work(tuple(a + b for a, b in zip(self._work(), maximum, strict=True)))
            self.pass_budget_extra = tuple(
                prior + total - worst for prior, total, worst in zip(self.pass_budget_extra, gross, maximum, strict=True)
            )
            self.pass_budget_chains += 1
            self.pass_read_scopes.append((chain_start, self.index, pass_reads))
        return self._join_flow(outcomes, visible)

    @staticmethod
    def _apply_witness(pending, assigned):
        return {name: remaining for name, mask in pending.items() if (remaining := mask & ~assigned.get(name, 0))}

    def _unwritten_to_scope_exit(self, name):
        # Scan this declaration's remaining lexical block, not sibling
        # branches that can independently use the same spelling.
        writes = {"=", "+=", "-=", "*=", "/=", "++", "--"}
        depth = 0
        for i in range(self.index, len(self.tokens)):
            word = self.tokens[i].value
            if word == "}" and not depth:
                break
            depth += (word == "{") - (word == "}")
            if word == name and (
                (i + 1 < len(self.tokens) and self.tokens[i + 1].value in writes)
                or (i and self.tokens[i - 1].value in {"++", "--"})
            ):
                return False
        return True

    def _cast_radius(self, words, readonly):
        if len(words) != 7 or words[:4] != ["float", "(", "int", "("] or words[5:] != [")", ")"]:
            return None
        name = words[4]
        return self.float_bounds.get(name) if name in readonly else None

    def _loop_reaches_every_step(self):
        """Only a structured body without exits can witness a guaranteed visit."""
        nesting = 0
        if self.peek() != "{":
            return False
        for token in self.tokens[self.index:]:
            word = token.value
            if word in {"break", "continue", "return", "for"}:
                return False
            nesting += (word == "{") - (word == "}")
            if not nesting:
                return True
        return False

    def _zero_test(self, start, depth):
        witness = self.zero_witness
        if witness is None or witness[1] != depth:
            return None
        words = [token.value for token in self.tokens[start:self.index - 1]]
        if len(words) != 3 or words[1] != "==":
            return None
        name = witness[0]
        number = words[2] if words[0] == name else words[0] if words[2] == name else ""
        if WHOLE_FLOAT.fullmatch(number) and float(number) == 0.0:
            return witness
        return None

    def _loop(self, visible, readonly, pending, scale, depth, loop_depth, helper):
        if loop_depth >= MAX_LOOP_DEPTH:
            raise ValueError("ISF loop nesting exceeds its static limit")
        loop_start = self.index
        self.take("for")
        self.take("(")
        if self.peek() in {"int", "float"}:
            counter_type = self.take().value
            name = self._variable(self.take(), visible)
            initialized = pending
        else:
            counter_type = "int"
            name = self.take().value
            if visible.get(name) != "int" or name in readonly:
                raise ValueError("ISF loop counter must be a new or writable local int")
            # Initializer runs before either the test or the first iteration;
            # throughout the body the counter is protected like a new counter.
            initialized = {key: value for key, value in pending.items() if key != name}
        self.take("=")
        whole_float = counter_type == "float"
        radius = None
        prefix = [token.value for token in self.tokens[self.index:self.index + 5]]
        if (
            whole_float and len(prefix) == 5 and prefix[0] == "-" and prefix[2] == "*"
            and WHOLE_FLOAT.fullmatch(prefix[1]) and float(prefix[1]) == 1.0
            and prefix[3] in self.float_loop_aliases and prefix[4] == ";"
        ):
            radius = prefix[3]
            self.index += 4
            first = 0  # The checked symmetric span below supplies the actual extrema.
        else:
            first = self._literal(whole_float=whole_float)
        self.take(";")
        self.take(name)
        comparison = self.take().value
        if comparison not in {"<", "<=", ">", ">="}:
            raise ValueError("ISF for loop requires a fixed step and matching comparison")
        up = comparison in {"<", "<="}
        step = "++" if up else "--"
        bound = self.peek()
        interval = None
        cast_words = [token.value for token in self.tokens[self.index:self.index + 7]]
        if whole_float and comparison == "<=":
            interval = self._cast_radius(cast_words, readonly)
            if interval is not None:
                self.index += 7
            else:
                interval = self.float_loop_aliases.get(bound)
                if interval is None and bound in readonly:
                    interval = self.float_bounds.get(bound)
                if interval is not None:
                    self.take(bound)
        elif not whole_float:
            interval = self.loop_aliases.get(bound)
            if interval is None and bound in readonly:
                interval = self.control_bounds.get(bound)
            if interval is not None:
                self.take(bound)
        if radius is not None and (bound != radius or interval is None or comparison != "<="):
            raise ValueError("ISF symmetric float loop needs the same checked radius on both ends")
        if interval is None:
            lo = hi = self._literal(whole_float=whole_float)
        else:
            lo, hi = interval
        self.take(";")
        if self.peek() in {"++", "--"}:
            self.take(step)
            self.take(name)
        else:
            self.take(name)
            self.take(step)
        self.take(")")
        inclusive = comparison in {"<=", ">="}
        minimum_trips = (lo - first if up else first - hi) + inclusive
        trips = (hi - first if up else first - lo) + inclusive
        if radius is not None:
            minimum_trips, trips = 2 * lo + 1, 2 * hi + 1
        body_start = self.index
        radial = False
        if (
            whole_float and interval is None and first == 0 and up and trips == _RADIAL_TAP_COUNT
            and not loop_depth and visible.get("startImage") == visible.get("endImage") == "sampler2D"
        ):
            # Match one bounded slice, rather than joining arbitrary suffixes.
            block = [token.value for token in self.tokens[body_start:body_start + _RADIAL_BLOCK_TOKENS]]
            if len(block) == _RADIAL_BLOCK_TOKENS:
                shape = _RADIAL_REDUCTION.fullmatch(" ".join(block))
                radial = bool(shape and shape["i"] == name and shape["tap"] in self.functions)
        if whole_float and interval is not None:
            if not 1 <= minimum_trips <= trips <= MAX_TRIPS:
                raise ValueError("ISF bounded float loop needs 1..16 iterations across the declared range")
            self.bounded_float_loops += 1
        elif interval is None:
            micro_loop = self.micro_active and not whole_float and loop_depth == 0 and 1 <= trips <= MAX_MICRO_TRIPS
            if micro_loop and trips > MAX_TRIPS:
                self.micro_fixed_loops += 1
            trail_loop = (
                self.circle_trail and name == TRAIL_CURSOR and not whole_float and not loop_depth
                and first == 0 and up and trips == 32
            )
            if not radial and not micro_loop and not trail_loop and not 1 <= trips <= MAX_TRIPS:
                raise ValueError("ISF for loop needs 1..16 fixed iterations")
        else:
            if not 1 <= minimum_trips <= trips <= MAX_CONTROL_TRIPS:
                raise ValueError("ISF control-bounded loop needs 1..32 iterations across the declared range")
            self.control_loops += 1
        self._charge(scale * (trips + 1), steps=0 if radial else 1)
        self.loops += 1
        edits_before = len(self.compatibility_edits)
        final = first + (trips - 1) * (1 if up else -1)
        if not whole_float:
            self.counter_ranges[name] = min(first, final), max(first, final)
        # Any indexed read must be valid for the entire range. An indexed
        # write can only establish a definitely known component if the range
        # has one value; ordinary writes still flow out of the first step.
        exits = []
        assigned = {}
        outer_witness = self.zero_witness
        outer_counted_witness = self.counted_witness
        counted_assigned = {}
        no_exits = self._loop_reaches_every_step()
        if not whole_float and no_exits:
            # A runtime bound controls total coverage; only the minimum
            # span is guaranteed when inferring cumulative assignments.
            stride = 1 if up else -1
            guaranteed = range(first, first + minimum_trips * stride, stride)
            self.counted_witness = (name, depth + 1, guaranteed, frozenset(visible) - {name}, counted_assigned)
        else:
            self.counted_witness = None
        starts_at_zero = radius is None and first == 0
        if whole_float and (starts_at_zero or radius is not None) and no_exits:
            self.zero_witness = (name, depth + 1, starts_at_zero, frozenset(visible), assigned)
        else:
            self.zero_witness = None
        self.loop_exits.append(exits)
        try:
            locals_ = visible | {name: counter_type}
            immutable = readonly | {name}
            if whole_float and self.peek() == "for":
                # Legacy noise kernels chain two counted loops without outer
                # braces. The inner loop is the sole body of the outer one.
                if depth + 1 > MAX_BLOCK_DEPTH:
                    raise ValueError("ISF block nesting exceeds its static limit")
                natural = self._loop(
                    locals_, immutable, initialized, scale * trips, depth + 1, loop_depth + 1, helper
                )
            else:
                natural = self._block(
                    locals_, immutable, scale * trips, depth + 1, loop_depth + 1,
                    pending=initialized, nested=True, helper=helper,
                )
        finally:
            self.zero_witness = outer_witness
            self.counted_witness = outer_counted_witness
            self.loop_exits.pop()
            if not whole_float:
                del self.counter_ranges[name]
        # Conservatively keep the least-initialized state of a completed
        # iteration, a break or a continue. Early helper returns never join
        # normal loop exits. The header still proves at least one iteration.
        if natural is not None and any(assigned.values()):
            self.zero_witnesses += 1
            natural = self._apply_witness(natural, assigned)
        if natural is not None and any(counted_assigned.values()):
            self.counted_witnesses += 1
            natural = self._apply_witness(natural, counted_assigned)
        if radial:
            if len(self.compatibility_edits) != edits_before:
                raise ValueError("ISF radial reduction must not require nested source rewrites")
            tokens = self.tokens[body_start:self.index]
            # Only the first RHS in the checked shape refers to the counter.
            # Reject any other use (including a position expecting an lvalue).
            if [i for i, token in enumerate(tokens) if token.value == name] != [5]:
                raise ValueError("ISF radial counter must occur once in the tap fraction")
            begin, end = tokens[0].start, tokens[-1].end
            counter = tokens[5]
            before, after = self.source[begin:counter.start], self.source[counter.end:end]
            emitted = "{ " + " ".join(f"{before}{i}.0{after}" for i in range(trips)) + " }"
            extra = len(tokens) * trips + 2 - (self.index - loop_start)
            self.unrolled_radial_tokens += extra
            if len(self.tokens) + self.unrolled_radial_tokens > MAX_ISF_BODY_TOKENS:
                raise ValueError("ISF radial expansion exceeds its body token limit")
            self.unrolled_radial_taps += trips
            self.compatibility_edits.append((self.tokens[loop_start].start, end, emitted))
        return self._join_flow([natural, *exits], visible)

    def _pass_snapshot(self, name, local, pending, scale, immutable):
        # This declaration's name is introduced only after its initializer:
        # its sample still refers to the pass sampler, not to a vec4 or a
        # new texture. Keep that sampler's name read-only in both scopes.
        self.take("=")
        prefix = [token.value for token in self.tokens[self.index : self.index + 4]]
        if len(prefix) != 4 or prefix[0] not in PASS_SNAPSHOT_CALLS or prefix[1:] != ["(", name, ","]:
            raise ValueError("ISF feedback snapshot needs IMG_PIXEL or IMG_NORM_PIXEL of the same pass target")
        start = self.index + 1
        self._expr(local, scale, pending=pending, readonly=immutable)
        depth = 0
        for index in range(start, self.index - 1):
            word = self.tokens[index].value
            depth += (word == "(") - (word == ")")
            if not depth:
                if index != self.index - 2:
                    raise ValueError("ISF feedback snapshot needs a single image sample")
                break
        local[name] = "vec4"
        self.feedback_snapshots += 1
        return pending

    def _pure_unused_initializer(self, name):
        # The original declaration still goes through expression, scope, and
        # work checks. GLSL also still type-checks it in the disabled block.
        if self.identifier_counts[name] != 1 or self.index + 1 >= len(self.tokens):
            return False
        callee = self.functions.get(self.tokens[self.index].value)
        return bool(callee and self.tokens[self.index + 1].value == "(")

    def _disable_initializer(self, start, before):
        self.unevaluated_initializers += 1
        self.unevaluated_work = tuple(
            old + after - prior for old, after, prior in zip(self.unevaluated_work, self._work(), before, strict=True)
        )
        self._set_work(before)
        # Insert at token boundaries rather than dropping invalid GLSL or
        # rewriting any part of the actual initializer expression.
        end = self.tokens[self.index - 1].end
        self.compatibility_edits.extend([(start, start, "if (false) { "), (end, end, " } ")])

    def _check_whole_work(self):
        frame_micro = tuple(sum(charge[i] * self.micro_passes[index] for index, charge in self.micro_work.items())
                            for i in range(len(WORK_FIELDS)))
        if any(x > cap * MICRO_WORK_FACTOR * 2 for x, cap in zip(
            frame_micro, (MAX_STEPS, MAX_EXPANDED_CALLS, MAX_EXPRESSION_WORK), strict=True
        )):
            raise ValueError("ISF fixed micro passes exceed their shared work budget")
        gross = tuple(a + b for a, b in zip(self._pass_budget(), self.unevaluated_work, strict=True))
        if any(cost > cap for cost, cap in zip(
            gross, (MAX_PASS_CHAIN_STEPS, MAX_PASS_CHAIN_CALLS, MAX_PASS_CHAIN_EXPRESSION_WORK), strict=True
        )):
            raise ValueError("ISF shader exceeds the whole-source work budget")

    def _discarded_image_statement(self, local, immutable, pending, scale):
        """Check and charge one bare sample; do not change authored effects."""
        name = self.peek()
        opening = self.index + 1
        arity = 2 if name in PASS_SNAPSHOT_CALLS else 1
        if self.tokens[opening:opening + 1] and self.tokens[opening].value == "(":
            argument = _choice_argument(self.tokens, opening, 0, arity)
            if len(argument) == 1 and local.get(argument[0]) == "sampler2D" and argument[0] in immutable:
                depth = 0
                for i in range(opening, len(self.tokens)):
                    word = self.tokens[i].value
                    depth += (word == "(") - (word == ")")
                    if depth:
                        continue
                    tail = self.tokens[i + 1:i + 4]
                    if len(tail) == 3 and tail[0].value == "." and tail[2].value == ";":
                        _component_mask("vec4", tail[1].value)
                    elif not tail or tail[0].value != ";":
                        break
                    self._expr(local, scale, pending=pending, readonly=immutable)
                    self.discarded_image_reads += 1
                    return pending
        raise ValueError("ISF discarded sample needs one standalone lookup of a declared image or pass")

    def _statement(
        self, local, immutable, pending, scale, depth, loop_depth, *, helper, allow_declaration=True
    ):
        action = self.peek()
        if action is None:
            raise ValueError("ISF shader has an incomplete statement")
        start = self.tokens[self.index].start
        if action == "{":
            return self._block(
                local, immutable, scale, depth + 1, loop_depth, pending=pending, nested=True, helper=helper
            )
        if action in {"break", "continue"}:
            if not self.loop_exits:
                raise ValueError(f"ISF {action} needs an enclosing fixed counted loop")
            self.take(action)
            self.take(";")
            self._charge(scale)
            if action == "break":
                self.break_sites += 1
            else:
                self.continue_sites += 1
            self.loop_exits[-1].append(pending)
            return None
        if action == "return":
            if not helper:
                raise ValueError("ISF main does not accept an early return")
            self.take("return")
            self._expr(local, scale, pending=pending, readonly=immutable)
            self.return_sites += 1
            return None
        if action == "if":
            return self._branch(local, immutable, pending, scale, depth, loop_depth, helper)
        if action == "for":
            return self._loop(local, immutable, pending, scale, depth, loop_depth, helper)
        constant = action == "const"
        if constant:
            self.take("const")
        if self.peek() in LOCAL_PRECISION:
            qualifier = self.take()
            if self.peek() not in PRECISION_TYPES:
                raise ValueError("ISF local precision qualifier needs a numeric declaration")
            self.local_precision_qualifiers += 1
            self.compatibility_edits.append((qualifier.start, qualifier.end, " "))
        if self.peek() in VALUE_TYPES | self.records.keys():
            if not allow_declaration:
                raise ValueError("ISF declarations in an if arm require braces")
            kind = self.take().value
            for position in range(MAX_DECLARATORS):
                token = self.take()
                if (
                    position == 0 and not constant and kind == "vec4"
                    and token.value in self.pass_targets and local.get(token.value) == "sampler2D"
                ):
                    return self._pass_snapshot(token.value, local, pending, scale, immutable)
                symbol = token.value
                binds_control = symbol in self.local_controls and symbol in immutable
                binds_callable = symbol in self.local_callables and symbol not in local
                if (
                    position == 0 and not constant and kind in PRECISION_TYPES
                    and (binds_control or binds_callable)
                ):
                    self.take("=")
                    ending = self._expr(local, scale, frozenset({",", ";"}), pending=pending, readonly=immutable)
                    if ending != ";":
                        raise ValueError("ISF scoped value binding needs a single initialized declaration")
                    # GLSL introduces the local after its initializer: that
                    # expression uses the outer value/builtin, not this local.
                    local[symbol] = kind
                    immutable.discard(symbol)
                    self.scoped_value_bindings += 1
                    return pending
                name = self._variable(token, local)
                local_kind = kind
                length = 0
                if self.peek() == "[":
                    if kind in MATRIX_TYPES or kind in self.records:
                        raise ValueError("ISF arrays need scalar or vector elements")
                    length = _array_extent(self)
                    local_kind = f"{kind}[{length}]"
                    self.array_elements += length
                    if self.array_elements > MAX_ARRAY_ELEMENTS:
                        raise ValueError("ISF array storage exceeds 64 elements per function")
                if self.peek() in {",", ";"} and not constant:
                    ending = self.take().value
                    self._charge(scale, steps=max(1, length, len(self.records.get(local_kind, ()))))
                    self.deferred_locals += 1
                    pending[name] = self._value_components(local_kind)
                else:
                    self.take("=")
                    if length:
                        def element():
                            return self._expr(local, scale, frozenset({",", ")"}), pending=pending, readonly=immutable)

                        _array_constructor(self, kind, length, element)
                        ending = self.take().value
                        if ending not in {",", ";"}:
                            raise ValueError("ISF array declaration needs a comma or semicolon")
                    else:
                        begin = self.index
                        unused = (
                            helper and depth == 0 and position == 0 and action == "float"
                            and self._pure_unused_initializer(name)
                        )
                        before = self._work() if unused else ()
                        ending = self._expr(local, scale, frozenset({",", ";"}), pending=pending, readonly=immutable)
                        if unused and ending == ";":
                            self._disable_initializer(start, before)
                        if kind == "int" and self.bound_writes.get(name) == 1:
                            words = [t.value for t in self.tokens[begin:self.index - 1]]
                            if (fixed := _decimal_case(words)) is not None and abs(fixed) <= MAX_LOOP_BOUND:
                                self.loop_aliases[name] = (fixed, fixed)
                            elif len(words) == 1 and words[0] in immutable and words[0] in self.control_bounds:
                                self.loop_aliases[name] = self.control_bounds[words[0]]
                        if kind == "float" and self.float_bounds:
                            words = [t.value for t in self.tokens[begin:self.index - 1]]
                            if (bounds := self._cast_radius(words, immutable)) is not None and self._unwritten_to_scope_exit(name):
                                self.float_loop_aliases[name] = bounds
                local[name] = local_kind
                if constant:
                    immutable.add(name)
                if ending == ";":
                    return pending
            raise ValueError("ISF accepts at most twelve locals per declaration")

        if not constant and action in IMAGE_CALLS - {"IMG_SIZE"}:
            return self._discarded_image_statement(local, immutable, pending, scale)
        if (
            not constant and action in ISF_PURE_CALLS and action not in VALUE_TYPES
            and self.index + 1 < len(self.tokens) and self.tokens[self.index + 1].value == "("
        ):
            # Some legacy fragments discard a numeric call. This is
            # side-effect-free, but still pays the ordinary expression budget.
            self._expr(local, scale, pending=pending, readonly=immutable)
            return pending
        token = self.take()
        if constant or token.category != "id" or token.value not in local or token.value in immutable:
            raise ValueError("ISF may assign an initialized mutable local or gl_FragColor only")
        name = token.value
        write_mask = self._value_components(local[name])
        accessor = self.peek()
        length = _array_length(local[name])
        if length and accessor != "[":
            raise ValueError("ISF local arrays may only be written one element at a time")
        partial = accessor in {".", "["}
        definite_write = True
        if accessor == ".":
            self.take(".")
            write_mask = self._value_member(local[name], self.take().value, write=True)
        elif accessor == "[":
            self.take("[")
            index = self.take().value
            write_mask = self._array_access(length, index) if length else self._vector_access_mask(local[name], index)
            self.take("]")
            self._record_index(index)
            definite_write = write_mask.bit_count() == 1
        operator = self.take().value
        if operator not in {"=", "+=", "-=", "*=", "/="}:
            raise ValueError("ISF assignment must use a bounded arithmetic assignment")
        if operator != "=" and local[name] in self.records and not partial:
            raise ValueError("ISF records do not support whole-value arithmetic assignment")
        missing = pending.get(name, 0)
        if operator != "=" and missing & write_mask:
            raise ValueError("ISF compound writes require initialized components")
        self._expr(local, scale, pending=pending, readonly=immutable)
        if partial and definite_write and missing & write_mask:
            self.component_initializers += 1
        remainder = missing & ~write_mask if definite_write else missing
        if remainder:
            pending[name] = remainder
        else:
            pending.pop(name, None)
        return pending

    def _block(self, visible, readonly, scale, depth, loop_depth, *, pending=(), nested=False, helper=False):
        if depth > MAX_BLOCK_DEPTH:
            raise ValueError("ISF block nesting exceeds its static limit")
        local, immutable, flow = dict(visible), set(readonly), dict(pending)
        if nested:
            self.take("{")
        outer_aliases = self.loop_aliases.copy()
        outer_float_aliases = self.float_loop_aliases.copy()
        try:
            while self.peek() not in (None, "}"):
                if self.peek() == ";":
                    # A spare semicolon after a block or statement has no control
                    # flow, even when the preceding branch returned on every path.
                    token = self.take(";")
                    self.empty_statements += 1
                    self._charge(scale)
                    self.compatibility_edits.append((token.start, token.end, " "))
                    continue
                if flow is None:
                    raise ValueError("ISF helper contains unreachable statements after a guaranteed return or loop exit")
                flow = self._statement(local, immutable, flow, scale, depth, loop_depth, helper=helper)
        finally:
            self.loop_aliases = outer_aliases
            self.float_loop_aliases = outer_float_aliases
        if nested:
            self.take("}")
        return None if flow is None else {name: mask for name, mask in flow.items() if name in visible}

    def inspect(self, *, complete_output=False):
        names = self.host_uniforms
        outputs = {OUTPUT: "vec4"}
        initial = {OUTPUT: _all_components("vec4")} if complete_output else {}
        pending = self._block(names | outputs, names, 1, 0, 0, pending=initial)
        self._check_whole_work()
        if complete_output and OUTPUT in pending:
            raise ValueError("ISF partial output writes must assign all four channels on every path")
        return self._report()

    def inspect_helper(self, parameters, readonly_parameters):
        self.parameters = parameters
        self.choice_parameters = {key: index for index, (key, kind) in enumerate(parameters.items()) if kind == "int"}
        names = self.host_uniforms | parameters
        readonly = (self.host_uniforms.keys() - parameters.keys()) | readonly_parameters
        if self._block(names, readonly, 1, 0, 0, helper=True) is not None:
            raise ValueError("ISF helper must return a value on every path")
        self._check_whole_work()
        return self._report()

    def _report(self):
        if self.peek() is not None:
            raise ValueError("ISF shader has an unmatched closing brace")
        return dict(
            tokens=len(self.tokens),
            branches=self.branches,
            loops=self.loops,
            unrolled_radial_taps=self.unrolled_radial_taps,
            unrolled_radial_tokens=self.unrolled_radial_tokens,
            control_loops=self.control_loops,
            bounded_float_loops=self.bounded_float_loops,
            zero_witnesses=self.zero_witnesses,
            counted_witnesses=self.counted_witnesses,
            exhaustive_choice_chains=self.exhaustive_choice_chains,
            inlined_image_reads=self.inlined_image_reads,
            discarded_image_reads=self.discarded_image_reads,
            unevaluated_initializers=self.unevaluated_initializers,
            palette_cells=0,
            overload_forwards=0,
            expanded_steps=self.expanded_steps,
            expanded_calls=self.expanded_calls,
            expanded_expression_tokens=self.expanded_expression_tokens,
            helper_depth=self.helper_depth,
            deferred_locals=self.deferred_locals,
            short_arms=self.short_arms,
            component_initializers=self.component_initializers,
            literal_indices=self.literal_indices,
            counted_indices=self.counted_indices,
            array_elements=self.array_elements,
            clamped_indices=len(self.clamped_indices),
            return_sites=self.return_sites,
            break_sites=self.break_sites,
            continue_sites=self.continue_sites,
            empty_statements=self.empty_statements,
            local_precision_qualifiers=self.local_precision_qualifiers,
            feedback_snapshots=self.feedback_snapshots,
            scoped_value_bindings=self.scoped_value_bindings,
        )


def _parameter_signature(args):
    return ", ".join(
        f"{'const in ' if const else ''}{ty}" + (f" {token.value}" if token is not None else "")
        for ty, token, const in args
    )


def _alias_reads(source, aliases):
    """Lower variable reads to checked calls, without introducing GLSL globals."""
    if not aliases:
        return source
    tokens = _tokens(source, max_tokens=MAX_ISF_BODY_TOKENS)
    parts, previous_end = [], 0
    for index, token in enumerate(tokens):
        if token.value not in aliases or (index and tokens[index - 1].value == "."):
            continue
        if index + 1 < len(tokens) and tokens[index + 1].value == "(":
            raise ValueError("ISF read-only global aliases are values, not callable names")
        parts.extend((source[previous_end:token.end], "()"))
        previous_end = token.end
    return "".join(parts) + source[previous_end:]


def _alias_shadowing_parameters(args, visible_aliases):
    """Only typed value parameters can hide an earlier lowered alias."""
    return {
        token.value for ty, token, _ in args
        if ty in VALUE_TYPES and token is not None
        and token.category == "id" and token.value in visible_aliases
    }


def _overload_shape(kind, args):
    types = tuple(ty for ty, _, _ in args)
    if len(types) == 1:
        if kind in OVERLOAD_VECTOR_TYPES and types == (kind,):
            return "vector", types
        if kind == "float" and types[0] in OVERLOAD_VECTOR_TYPES | {"float"}:
            return "scalar", types
    if kind in {"float", "vec3", "vec4"} and types == ("vec2", kind):
        return "sample", types
    return None, types


def _sample_forward(words, name, args, visible):
    """The only same-family edge is the exact earlier scalar sampling variant."""
    if len(args) != 2 or args[0][0] != "vec2" or args[1][0] not in {"vec3", "vec4"}:
        return False
    first, value = (token.value for _, token, _ in args)
    ty = args[1][0]
    prefix = ["return", value, "*"] if ty == "vec3" else ["return", "vec4", "(", value, ".", "rgb", "*"]
    pos = len(prefix)
    if words[:pos] != prefix or words[pos:pos + 4] != [name, "(", first, ","]:
        return False
    call = words[pos + 4:pos + 9]
    if len(call) != 5 or call[1:] != ["(", value, ")", ")"]:
        return False
    if ("float", (ty,)) not in visible.get(call[0], ()):
        return False
    tail = words[pos + 9:]
    return tail == [";"] if ty == "vec3" else tail == [",", "1.0", ")", ";"]


def split_functions(
    source, uniforms, host_helpers, *, shadowable=(), local_controls=(), control_bounds=None, control_choices=None,
    forward_images=(), float_bounds=None,
):
    """Check complete helpers and matching prototypes without forwarding raw declarations."""
    parser = _Checker(
        _tokens(source, max_tokens=MAX_ISF_SOURCE_TOKENS),
        host_uniforms=uniforms,
        pure_calls=VALUE_TYPES,
        host_private=ISF_PRIVATE,
    )
    if any(token.category == "id" and token.value.startswith(PALETTE_PREFIX) for token in parser.tokens):
        raise ValueError("ISF shader uses a reserved palette data name")
    private = ISF_PRIVATE | {WRAPPER, OUTPUT, "isf_arg", "gl_FragColor"}
    blocked = (
        set(uniforms) | host_helpers | ISF_PURE_CALLS | VALUE_TYPES | private
    )
    names, declarations = set(), []
    constants, loop_constants = {}, {}
    palette_constants = set()
    constant_array_elements = 0
    prototypes, definitions = {}, {}
    overload_families, visible_signatures, variant_visibility = {}, {}, {}
    helper_count = 0
    records, variant_records = {}, {}
    aliases = {}
    scratch_arrays = {}
    localized_arrays = set()
    main = None
    while parser.peek() is not None:
        kind = parser.take().value
        if kind == "struct":
            name = parser.take().value
            if (
                main is not None or not RECORD_NAME.fullmatch(name) or "__" in name
                or name in blocked | names | records.keys() or len(records) == MAX_RECORDS
            ):
                raise ValueError("ISF needs a unique checked record type before main")
            fields = []
            parser.take("{")
            while parser.peek() != "}":
                if len(fields) == MAX_RECORD_FIELDS or parser.take().value != "float":
                    raise ValueError("ISF records allow only up to four scalar float fields")
                member = parser.take().value
                if (not FIELD_NAME.fullmatch(member) or "__" in member or member in fields
                        or member in FORBIDDEN_STATEMENTS | VALUE_TYPES | {"struct", "return", "void", "const"}):
                    raise ValueError("ISF record field needs a unique, non-reserved identifier")
                fields.append(member)
                parser.take(";")
            parser.take("}")
            parser.take(";")
            if not fields:
                raise ValueError("ISF records need at least one float field")
            records[name] = tuple(fields)
            blocked.add(name)
            declarations.append(f"struct {name} {{ " + " ".join(f"float {field};" for field in fields) + " };")
            continue
        precision = kind in LOCAL_PRECISION
        if precision:
            kind = parser.take().value
            if kind not in PRECISION_TYPES:
                raise ValueError("ISF helper precision hint needs a numeric return type")
        if kind == "const":
            if main is not None:
                raise ValueError("ISF permits at most eight typed constants before main")
            type_name = parser.take().value
            symbol = parser.take()
            name = symbol.value
            if type_name not in VALUE_TYPES or name in blocked or name in names or "__" in name:
                raise ValueError("ISF needs a typed, non-reserved global constant")
            parser._variable(symbol, set(constants))
            if parser.peek() == "[":
                if len(constants) - len(palette_constants) >= MAX_CONSTANTS:
                    raise ValueError("ISF permits at most eight typed constants before main")
                if type_name in MATRIX_TYPES:
                    raise ValueError("ISF arrays need scalar or vector elements")
                length = _array_extent(parser)
                constant_array_elements += length
                if constant_array_elements > MAX_ARRAY_ELEMENTS:
                    raise ValueError("ISF global constant arrays may contain at most 64 elements")
                start = parser.take("=").end

                earlier = {name for name, typ in constants.items() if not _array_length(typ)}

                def constant_element():
                    parser.expression(earlier, stop=frozenset({",", ")"}))
                    return parser.take().value

                _array_constructor(parser, type_name, length, constant_element)
                end = parser.take(";").start
                constants[name] = f"{type_name}[{length}]"
                blocked.add(name)
                declarations.append(f"const {type_name} {name}[{length}] = {source[start:end]};")
                continue
            parser.take("=")
            start = parser.tokens[parser.index - 1].end
            first = parser.index
            parser.expression({name for name, typ in constants.items() if not _array_length(typ)})
            literal = [token.value for token in parser.tokens[first : parser.index]]
            if type_name == "vec3" and palette_constant(literal, palette_constants):
                palette_constants.add(name)
            elif len(constants) - len(palette_constants) >= MAX_CONSTANTS:
                raise ValueError("ISF permits at most eight typed constants before main")
            value = None
            if type_name == "int" and literal:
                if len(literal) == 1 and DECIMAL_INTEGER.fullmatch(literal[0]):
                    value = int(literal[0])
                elif len(literal) == 2 and literal[0] == "-" and DECIMAL_INTEGER.fullmatch(literal[1]):
                    value = -int(literal[1])
            end = parser.take(";").start
            constants[name] = type_name
            blocked.add(name)
            declarations.append(f"const {type_name} {name} = {source[start:end]};")
            if value is not None and abs(value) <= MAX_LOOP_BOUND:
                loop_constants[name] = value
            continue
        symbol = parser.take()
        name = symbol.value
        if kind == "void" and name == "main":
            if main is not None:
                raise ValueError("ISF accepts exactly one void main() entry point")
        elif (
            kind not in VALUE_TYPES | records.keys()
            or symbol.category != "id"
            or name in blocked
            or name in aliases
            or name.startswith("gl_")
            or "__" in name
        ):
            raise ValueError(
                "ISF expects a unique typed helper or void main(); global declarations are unsupported"
            )
        if precision and parser.peek() != "(":
            raise ValueError("ISF file-scope precision hints are only supported on numeric helpers")
        if name != "main" and parser.peek() == "[":
            if kind in MATRIX_TYPES or kind in records or name in names or main is not None:
                raise ValueError("ISF scratch arrays need a unique scalar/vector declaration before main")
            parser._variable(symbol, set())
            length = _array_extent(parser)
            if length + sum(size for _, size in scratch_arrays.values()) > MAX_ARRAY_ELEMENTS:
                raise ValueError("ISF scratch arrays exceed 64 declared elements")
            parser.take(";")
            scratch_arrays[name] = (kind, length)
            blocked.add(name)
            continue
        if name != "main" and parser.peek() == "=":
            if kind in records or name in names or main is not None or len(aliases) == MAX_ALIASES:
                raise ValueError("ISF supports up to eight unique read-only global aliases before main")
            start = parser.take("=").end
            # Global runtime initializers are only portable after lowering.
            # They can read uniforms, constants and earlier aliases, but not
            # use textures or invoke shader-defined helpers.
            scalar_uniforms = {key for key, ty in uniforms.items() if ty != "sampler2D"}
            allowed_calls = parser.pure_calls
            parser.pure_calls = ISF_PURE_CALLS
            try:
                parser.expression(scalar_uniforms | constants.keys() | aliases.keys())
            finally:
                parser.pure_calls = allowed_calls
            end = parser.take(";").start
            body = "return " + _alias_reads(source[start:end], aliases) + ";"
            definitions[name] = [([], body, dict(constants), {}, frozenset(aliases))]
            aliases[name] = kind
            names.add(name)
            declarations.append((kind, name, [], 0))
            continue
        parser.take("(")
        args = []
        if parser.peek() == "void":
            parser.take("void")
        if name != "main" and parser.peek() != ")":
            while True:
                const = parser.peek() == "const"
                if const:
                    parser.take("const")
                if parser.peek() == "in":
                    parser.take("in")
                argument_type = parser.take().value
                if argument_type in LOCAL_PRECISION:
                    argument_type = parser.take().value
                    if argument_type not in PRECISION_TYPES:
                        raise ValueError("ISF helper parameter precision hint needs a numeric type")
                if argument_type not in VALUE_TYPES | records.keys() | {"sampler2D"} or len(args) == MAX_PARAMETERS:
                    raise ValueError("ISF helper parameters must be typed values or sampler2D (up to twelve)")
                token = None if parser.peek() in {",", ")"} else parser.take()
                args.append((argument_type, token, const))
                if parser.peek() != ",":
                    break
                parser.take(",")
        parser.take(")")
        if name != "main":
            signature = (kind, tuple((ty, const) for ty, _, const in args))
            family, types = _overload_shape(kind, args)
            if name in definitions:
                prior, signatures = overload_families.get(name, (None, ()))
                if (
                    family is None or family != prior or types in signatures
                    or name.startswith(LEGACY_FUNCTION_PREFIX) or name in prototypes or parser.peek() == ";" or main is not None
                    or (family == "sample" and ("vec2", "float") not in signatures)
                ):
                    raise ValueError("ISF helper names must be unique except for checked distinct unary or sampling definitions")
            if name not in prototypes:
                helper_count += 1
                if helper_count > MAX_HELPERS:
                    raise ValueError("ISF supports at most sixteen helper definitions")
            if parser.peek() == ";":
                parser.take(";")
                labels = [token for _, token, _ in args if token is not None]
                if (
                    any(token.category != "id" or "__" in token.value for token in labels)
                    or len(labels) != len({token.value for token in labels})
                ):
                    raise ValueError("ISF helper prototype parameter labels must be unique identifiers")
                if name in prototypes:
                    raise ValueError("ISF accepts only one prototype for each helper")
                prototypes[name] = signature
                names.add(name)
                # Prototype names have no binding; emit only the checked types.
                args = [(ty, None, const) for ty, _, const in args]
                declarations.append(f"{kind} {name}({_parameter_signature(args)});")
                continue
            if name in prototypes and prototypes[name] != signature:
                raise ValueError("ISF helper definition must match its prototype")
            if any(token is None for _, token, _ in args):
                raise ValueError("ISF helper definitions require named parameters")
            if family and name not in prototypes and main is None:
                if family != "sample" or kind == "float" or name in overload_families:
                    overload_families.setdefault(name, (family, set()))[1].add(types)
        opening = parser.take("{")
        depth = 1
        while depth:
            closing = parser.take()
            depth += (closing.value == "{") - (closing.value == "}")
        # A parameter wins over the outer alias throughout the function.
        shadows = _alias_shadowing_parameters(args, aliases)
        body = _alias_reads(source[opening.end : closing.start], aliases.keys() - shadows)
        if scratch_arrays:
            tokens = _tokens(body, max_tokens=MAX_ISF_BODY_TOKENS)
            reads = {
                token.value for i, token in enumerate(tokens)
                if token.value in scratch_arrays and (not i or tokens[i - 1].value != ".")
            }
            if reads & localized_arrays:
                raise ValueError("ISF scratch arrays may be used by only one function")
            if reads & {token.value for _, token, _ in args}:
                raise ValueError("ISF scratch arrays cannot collide with a function parameter")
            # No global storage reaches GL. The same local-array assignment and
            # bounds checks run from the top of each invocation, even for helpers.
            body = "".join(
                f"{kind} {symbol}[{length}];\n"
                for symbol, (kind, length) in scratch_arrays.items() if symbol in reads
            ) + body
            localized_arrays.update(reads)
        if name == "main":
            main = body
        else:
            # Keep both lexical visibility and source order; forward calls need
            # a prototype already in scope at this definition.
            variants = definitions.setdefault(name, [])
            declarations.append((kind, name, args, len(variants)))
            variant_visibility[name, len(variants)] = {
                symbol: frozenset(typed) for symbol, typed in visible_signatures.items()
            }
            variant_records[name, len(variants)] = dict(records)
            variants.append((args, body, dict(constants), dict(loop_constants), frozenset(names)))
            visible_signatures.setdefault(name, set()).add((kind, types))
            names.add(name)
    if main is None:
        raise ValueError("ISF accepts exactly one void main() entry point")
    if scratch_arrays.keys() - localized_arrays:
        raise ValueError("ISF scratch arrays need a single function owner")
    if prototypes.keys() - definitions.keys():
        raise ValueError("ISF helper prototype has no definition")

    functions, rendered, visiting = {}, {}, set()
    palette_data = {}
    rgb_helpers = {
        entry[1] for entry in declarations if not isinstance(entry, str) and entry[0] == "vec3"
    }
    forward_names = {
        entry[1] for entry in declarations if not isinstance(entry, str) and entry[0] == "vec4"
    }

    def image_forward(name, definition):
        args, body, _, _, _ = definition
        if not forward_images or name in prototypes or len(args) != 1 or args[0][0] != "vec2":
            return None
        # Definitions remain checked and emitted. Only this exact single,
        # unmodified coordinate sample can replace a call to the helper.
        words = [token.value for token in _tokens(body, max_tokens=MAX_ISF_BODY_TOKENS)]
        if (
            len(words) == 8 and words[:3] == ["return", "IMG_NORM_PIXEL", "("]
            and words[3] in forward_images and words[4:] == [",", args[0][1].value, ")", ";"]
        ):
            return words[3]
        return None

    def check_variant(name, definition, index, earlier_reports):
        args, body, earlier_constants, earlier_loop_constants, available = definition
        shadows = _alias_shadowing_parameters(args, available & aliases.keys())
        tokens = _tokens(body, max_tokens=MAX_ISF_BODY_TOKENS)
        # A hidden getter must not enter the callable environment.
        calls = {
            token.value for token, after in zip(tokens, tokens[1:])
            if after.value == "(" and token.value in available and token.value not in shadows
        }
        forwarding = name in calls and (
            overload_families.get(name, (None,))[0] == "sample" and bool(earlier_reports)
            and _sample_forward([token.value for token in tokens], name, args, variant_visibility[name, index])
        )
        dependencies = {callee: check(callee) for callee in sorted(calls - ({name} if forwarding else set()))}
        if forwarding:
            # That lexical definition has the exact (vec2, float) signature.
            # The parent family budget still takes the maximum over variants.
            dependencies[name] = earlier_reports[0][0]
        visible = dict(uniforms, **earlier_constants)
        guard = ISFBodyChecker(
            body, visible, host_helpers, functions=dependencies, reserved=names - shadows,
            records=variant_records.get((name, index), {}),
            loop_constants=earlier_loop_constants,
            local_controls=set(local_controls) - {token.value for _, token, _ in args},
            local_callables=names - aliases.keys(),
            control_choices={
                key: values for key, values in (control_choices or {}).items()
                if key not in {token.value for _, token, _ in args}
            },
            float_bounds={
                key: bounds for key, bounds in (float_bounds or {}).items()
                if key not in {token.value for _, token, _ in args}
            },
            control_bounds={
                key: bounds for key, bounds in (control_bounds or {}).items()
                if key not in {token.value for _, token, _ in args}
            },
        )
        parameters, readonly = {}, set()
        for ty, token, const in args:
            if (
                token.category == "id" and (token.value in shadowable or token.value in shadows)
                and token.value not in parameters and token.value not in guard.reserved and ty in VALUE_TYPES
            ):
                parameter = token.value
            else:
                parameter = guard._variable(token, parameters)
            parameters[parameter] = ty
            if const or ty == "sampler2D":
                readonly.add(parameter)
        if name in rgb_helpers and name not in prototypes and tuple(parameters.values()) == ("int", "int"):
            palette = (palette_constants & earlier_constants.keys()) - parameters.keys()
            if lookup := palette_lookup([token.value for token in tokens], tuple(parameters), palette):
                guard._variable(tokens[1], visible | parameters)
                data, native, cost_body = lookup.emit(f"{PALETTE_PREFIX}{name}")
                # Charge a verified, conservatively more costly expression.
                # The generated lookup is clamped even on a non-selected lane.
                cost_guard = ISFBodyChecker(cost_body, visible, host_helpers)
                report = cost_guard.inspect_helper(parameters, readonly)
                report["palette_cells"] = lookup.cells
                palette_data[name] = data
                return report, native, None
        report = guard.inspect_helper(parameters, readonly)
        report["overload_forwards"] = int(bool(forwarding))
        return report, guard.rendered_source(), guard.choice_contract

    def check(name):
        if name in visiting:
            raise ValueError("ISF recursive helper call is unsupported")
        if name in functions:
            return functions[name]
        visiting.add(name)
        variants = []
        for index, definition in enumerate(definitions[name]):
            variants.append(check_variant(name, definition, index, variants))
        reports, texts, contracts = zip(*variants)
        report = {
            key: (max if key in HELPER_WORST_COST else sum)(row[key] for row in reports)
            for key in reports[0]
        }
        if any(contracts):
            if len(variants) != 1:
                raise ValueError("ISF choice-dispatch helpers cannot be overloaded")
            report["choice_contract"] = contracts[0]
        if (
            len(variants) == 1 and name not in aliases
            and name in forward_names and (image := image_forward(name, definitions[name][0]))
        ):
            report["image_forward"] = image
        if name in aliases:
            report["global_alias_type"] = aliases[name]
        report["implementations"] = len(variants)
        visiting.remove(name)
        functions[name] = report
        rendered[name] = texts
        return report

    for name in definitions:
        check(name)
    def emit(declaration):
        if isinstance(declaration, str):
            return declaration
        kind, name, args, variant = declaration
        return palette_data.get(name, "") + f"{kind} {name}({_parameter_signature(args)}) {{ {rendered[name][variant]} }}"

    return (
        main, "\n".join(map(emit, declarations)), functions, constants, loop_constants,
        len(parser.tokens), len(aliases), constant_array_elements, records,
    )
