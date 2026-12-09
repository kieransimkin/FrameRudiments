"""Check bounded ISF control flow without changing the GL transition grammar."""

import re

from .gl_shader_guard import (
    PURE_CALLS,
    SWIZZLES,
    VALUE_TYPES,
    _Checker,
    _tokens,
)

MAX_STEPS = 256
MAX_EXPANDED_CALLS = 384
MAX_BLOCK_DEPTH = 6
MAX_LOOP_DEPTH = 2
MAX_TRIPS = 16
OUTPUT = "isf_host_colour"


class ISFBodyChecker(_Checker):
    def __init__(self, source, uniforms, helpers):
        super().__init__(
            _tokens(source),
            host_uniforms=uniforms,
            pure_calls=(PURE_CALLS - {"getFromColor", "getToColor"}) | helpers,
        )
        self.expanded_steps = 0
        self.expanded_calls = 0
        self.loops = 0
        self.branches = 0

    def _charge(self, multiplier, calls=0):
        self.expanded_steps += multiplier
        self.expanded_calls += multiplier * calls
        if self.expanded_steps > MAX_STEPS or self.expanded_calls > MAX_EXPANDED_CALLS:
            raise ValueError("ISF expanded control-flow work exceeds its static budget")

    def _expr(self, names, multiplier, stop=";"):
        before = self.calls
        self.expression(names, stop=stop)
        self._charge(multiplier, self.calls - before)
        self.take(stop)

    def _literal(self):
        token = self.take()
        if token.category != "number" or re.fullmatch(r"[0-9]{1,2}", token.value) is None:
            raise ValueError("ISF for loop requires fixed decimal integer bounds")
        return int(token.value)

    def _branch(self, visible, readonly, scale, depth, loop_depth):
        self.take("if")
        self.take("(")
        self._expr(visible, scale, ")")
        self.branches += 1
        self._block(visible, readonly, scale, depth + 1, loop_depth, nested=True)
        if self.peek() == "else":
            self.take("else")
            if self.peek() == "if":
                if depth + 1 > MAX_BLOCK_DEPTH:
                    raise ValueError("ISF branch nesting exceeds its static limit")
                self._branch(visible, readonly, scale, depth + 1, loop_depth)
            else:
                self._block(visible, readonly, scale, depth + 1, loop_depth, nested=True)

    def _loop(self, visible, readonly, scale, depth, loop_depth):
        if loop_depth >= MAX_LOOP_DEPTH:
            raise ValueError("ISF loop nesting exceeds its static limit")
        self.take("for")
        self.take("(")
        self.take("int")
        name = self._variable(self.take(), visible)
        self.take("=")
        first = self._literal()
        self.take(";")
        self.take(name)
        comparison = self.take().value
        if comparison not in {"<", "<="}:
            raise ValueError("ISF for loop needs an increasing literal upper bound")
        stop = self._literal()
        self.take(";")
        if self.peek() == "++":
            self.take("++")
            self.take(name)
        else:
            self.take(name)
            self.take("++")
        self.take(")")
        trips = stop - first + (comparison == "<=")
        if not 1 <= trips <= MAX_TRIPS:
            raise ValueError("ISF for loop needs 1..16 fixed iterations")
        self._charge(scale * (trips + 1))
        self.loops += 1
        self._block(
            visible | {name}, readonly | {name}, scale * trips, depth + 1, loop_depth + 1, nested=True
        )

    def _block(self, visible, readonly, scale, depth, loop_depth, *, nested=False):
        if depth > MAX_BLOCK_DEPTH:
            raise ValueError("ISF block nesting exceeds its static limit")
        local, immutable = set(visible), set(readonly)
        if nested:
            self.take("{")
        while self.peek() not in (None, "}"):
            action = self.peek()
            if action == "if":
                self._branch(local, immutable, scale, depth, loop_depth)
            elif action == "for":
                self._loop(local, immutable, scale, depth, loop_depth)
            else:
                constant = action == "const"
                if constant:
                    self.take("const")
                if self.peek() in VALUE_TYPES:
                    self.take()
                    name = self._variable(self.take(), local)
                    self.take("=")
                    self._expr(local, scale)
                    local.add(name)
                    if constant:
                        immutable.add(name)
                    continue
                token = self.take()
                if constant or token.category != "id" or token.value not in local or token.value in immutable:
                    raise ValueError("ISF may assign an initialized mutable local or gl_FragColor only")
                if self.peek() == ".":
                    self.take(".")
                    swizzle = self.take().value
                    if (
                        not 1 <= len(swizzle) <= 4
                        or set(swizzle) - SWIZZLES
                        or len(set(swizzle)) != len(swizzle)
                    ):
                        raise ValueError("ISF local write needs a non-repeating swizzle")
                if self.take().value not in {"=", "+=", "-=", "*=", "/="}:
                    raise ValueError("ISF assignment must use a bounded arithmetic assignment")
                self._expr(local, scale)
        if nested:
            self.take("}")

    def inspect(self):
        names = set(self.host_uniforms)
        self._block(names | {OUTPUT}, names, 1, 0, 0)
        if self.peek() is not None:
            raise ValueError("ISF shader has an unmatched closing brace")
        return dict(
            tokens=len(self.tokens),
            branches=self.branches,
            loops=self.loops,
            expanded_steps=self.expanded_steps,
            expanded_calls=self.expanded_calls,
        )
