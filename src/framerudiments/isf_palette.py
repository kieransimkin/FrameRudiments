"""Recognise literal RGB palettes and a small exact two-index lookup grammar."""

from dataclasses import dataclass
import re

PALETTE_PREFIX = "isf_palette_data_"
_NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_CHANNEL = rf"{_NUMBER}(?: / {_NUMBER})?"
_LITERAL_RGB = re.compile(rf"vec3 \( {_CHANNEL}(?: , {_CHANNEL} , {_CHANNEL})? \)")


def palette_constant(words, earlier):
    # The caller has already checked the full constant expression. No
    # evaluation or normalisation of the GLSL literals is done here.
    if len(words) == 1:
        return words[0] in earlier
    return _LITERAL_RGB.fullmatch(" ".join(words)) is not None and all(
        float(words[i + 1]) != 0.0 for i, word in enumerate(words) if word == "/"
    )


@dataclass(frozen=True)
class PaletteLookup:
    row: str
    column: str
    table: tuple[tuple[str, ...], ...]

    @property
    def cells(self):
        return sum(map(len, self.table))

    def emit(self, symbol):
        rows, columns = len(self.table), len(self.table[0])
        bounds = (
            f"if ({self.row} < 0 || {self.row} >= {rows} || "
            f"{self.column} < 0 || {self.column} >= {columns}) return vec3(0.0);"
        )
        index = f"clamp({self.row}, 0, {rows - 1}) * {columns} + clamp({self.column}, 0, {columns - 1})"
        values = ", ".join(colour for row in self.table for colour in row)
        data = f"const vec3 {symbol}[{self.cells}] = vec3[{self.cells}]({values});\n"
        return data, f"{bounds} return {symbol}[{index}];", f"{bounds} return vec3(float({index}));"


def palette_lookup(words, selectors, palette):
    """Return a lookup only for the entire exact, side-effect-free helper.

    Every authored cell must assign one visible RGB constant. Contiguous
    indices, rectangular shape and a zero default are proven here, not by
    probing a few sample calls. All other source uses the normal guard.
    """
    if len(words) < 12 or words[0] != "vec3" or words[2:5] != ["=", "vec3", "("]:
        return None
    result = words[1]
    if not re.fullmatch(r"[A-Za-z_]\w*", result) or result in selectors or result in palette:
        return None
    if not re.fullmatch(r"0+(?:\.0*)?|\.0+", words[5]) or words[6:8] != [")", ";"]:
        return None
    pos = 8
    rows = []
    while True:
        head = ["if", "(", selectors[0], "==", str(len(rows)), ")", "{"]
        if words[pos:pos + len(head)] != head:
            return None
        pos += len(head)
        row = []
        while True:
            cell = ["if", "(", selectors[1], "==", str(len(row)), ")", result, ".", "rgb", "="]
            if words[pos:pos + len(cell)] != cell:
                return None
            pos += len(cell)
            colour_and_end = words[pos:pos + 2]
            if len(colour_and_end) != 2 or colour_and_end[0] not in palette or colour_and_end[1] != ";":
                return None
            row.append(colour_and_end[0])
            pos += 2
            if words[pos:pos + 1] != ["else"]:
                break
            pos += 1
        if words[pos:pos + 1] != ["}"] or (rows and len(rows[0]) != len(row)):
            return None
        rows.append(tuple(row))
        pos += 1
        if words[pos:pos + 1] != ["else"]:
            break
        pos += 1
    if words[pos:] != ["return", result, ";"]:
        return None
    return PaletteLookup(*selectors, tuple(rows))
