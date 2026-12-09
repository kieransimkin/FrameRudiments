"""Lower a finite packed 8×16 glyph decoder, not general GLSL bitwise code."""

import re

GLYPH_PREFIX = "isf_packed_glyph_"
GLYPH_CALL = GLYPH_PREFIX + "bit"
_TABLE = re.compile(
    r"\bconst\s+uvec4\s+font_data\s*\[\s*96\s*\]\s*=\s*uvec4\s*\[\s*96\s*\]\s*\("
    r"(?P<rows>[^;]{1,16384})\)\s*;"
)
_WORD = r"0[xX][0-9A-Fa-f]{8}"
_ROW = re.compile(
    rf"\s*uvec4\s*\(\s*({_WORD})\s*,\s*({_WORD})\s*,\s*({_WORD})\s*,\s*({_WORD})\s*\)\s*"
)
_SIZE = re.compile(r"\buvec2\s+glyphSize\s*=\s*uvec2\s*\(\s*8\s*,\s*16\s*\)\s*;")
# The capture is only a checked scalar reference. All raw bitwise and array
# syntax is removed before tokenizing; every other statement is guarded normally.
_DECODER = """
uint char_code = uint(96.0 * SEED);
if (char_code > 95) { char_code = 95; }
uvec4 char_data = font_data[char_code];
vec2 uv = gl_FragCoord.xy; uv = mod(uv, glyphSize);
uint localRow = uint(mod(uv.y - 1.0, 4.0));
uv.y = glyphSize.y - uv.y + 1.0; uint fourRowsData = 0;
if (uv.y < 4.0) fourRowsData = char_data.x;
else if (uv.y < 8.0) fourRowsData = char_data.y;
else if (uv.y < 12.0) fourRowsData = char_data.z;
else if (uv.y < 16.0) fourRowsData = char_data.w;
uint localCol = uint(uv.x);
uint current_line = fourRowsData >> (8*localRow) & uint(0xff);
uint current_pixel = (current_line >> (7-localCol)) & uint(0x01);
"""
_LEXEME = re.compile(r"0x[0-9a-f]+|[0-9]+(?:\.[0-9]+)?|[A-Za-z_]\w*|>>|[^\w\s]")
_WORDLIKE = re.compile(r"^\w")


def _token_pattern(text, captures=None):
    words = _LEXEME.findall(text)
    captures = captures or {}
    return re.compile(r"\b" + "".join(
        captures.get(word, re.escape(word))
        + (r"\s+" if _WORDLIKE.match(word) and _WORDLIKE.match(after) else r"\s*")
        for word, after in zip(words, [*words[1:], ";"], strict=True)
    ))


DECODER = _token_pattern(_DECODER, {"SEED": r"(?P<seed>[A-Za-z_]\w*)"})
STAMP_DECODER = _token_pattern(
    "float fillForCharCodeAtPixel(uint charCode, vec2 inTexCoord) { uvec4 char_data = font_data[charCode];"
    + _DECODER[_DECODER.index("vec2 uv"):].replace("gl_FragCoord.xy", "inTexCoord.xy")
    + "return float(current_pixel); }"
)
_DATE = _token_pattern("uint charCodeForDateByIndex(vec3 d, uint tIndex, bool monthFirst) {")
_CLOCK = _token_pattern("uint charCodeForTimeInSecondsByIndex(float timeInSec, uint tIndex, bool showAMPM) {")
_STAMP = _token_pattern("uint charCodeForTimeStampAtCell(uvec2 cellCoord) {")
_STAMP_CALL = _token_pattern("uint char_code = charCodeForTimeStampAtCell(uvec2(thisCell));")
_START_INDEX = _token_pattern("uint startIndex = (!hours24) ? cellCoord.x : cellCoord.x - 1;")
_CHAR_ZERO = _token_pattern("uint char_code = 0;")
_DIGIT_READ = re.compile(
    r"\bivec(?P<width>[24])\s+iChars\s*=[^;{}]+;\s*"
    r"int\s+localIndex\s*=\s*int\s*\(\s*mod\s*\(\s*float\s*\(\s*tIndex"
    r"(?:\s*-\s*[36])?\s*\)\s*,\s*(?P=width)\.0\s*\)\s*\)\s*;"
    r"\s*char_code\s*=\s*(?P<lookup>iChars\s*\[\s*localIndex\s*\])\s*;"
)

_DIGIT_PAIR = _token_pattern("""
ivec2 charsForInt2Digit(int val) {
    ivec2 iChars = ivec2(0);
    iChars.x = charCodeForDigit(val / 10);
    int tmp = val / 10;
    tmp *= 10;
    iChars.y = charCodeForDigit((val - tmp));
    return iChars;
}
""")
_YEAR_PREFIX = _token_pattern("""
ivec4 charsFor4Digit(float val, bool decimals) {
    ivec4 iChars = ivec4(0);
    int valAsInt = int(val);
    if (!decimals || val >= 100.0) {
        iChars.x = charCodeForDigit(valAsInt / 1000);
        int tmp = valAsInt / 1000;
        tmp *= 1000;
        iChars.y = charCodeForDigit((valAsInt - tmp)/100);
        tmp = valAsInt / 100;
        tmp *= 100;
        iChars.z = charCodeForDigit((valAsInt - tmp)/10);
        tmp = valAsInt / 10;
        tmp *= 10;
        iChars.w = charCodeForDigit((valAsInt - tmp));
    }
""")
_PAIR_INIT = re.compile(r"\bivec2\s+iChars\s*=\s*charsForInt2Digit\s*\(\s*int\s*\(\s*([A-Za-z_]\w*)\s*\)\s*\)\s*;")
_YEAR_INIT = _token_pattern("ivec4 iChars = charsFor4Digit(int(year), false);")
_PAIR = GLYPH_PREFIX + "pair_digit"
_YEAR = GLYPH_PREFIX + "year_digit"
_PAIR_HELPER = f"""
int {_PAIR}(int value, int slot) {{
    int tens = value / 10;
    return charCodeForDigit(slot == 0 ? tens : value - tens * 10);
}}
"""
_YEAR_HELPER = f"""
int {_YEAR}(int value, int slot) {{
    if (slot == 0) return charCodeForDigit(value / 1000);
    int divisor = slot == 1 ? 100 : (slot == 2 ? 10 : 1);
    int radix = divisor * 10;
    return charCodeForDigit((value - (value / radix) * radix) / divisor);
}}
"""


def _year_false_arm(source, prefix):
    """Prove the matched integer arm returns unchanged when decimals is false."""
    words = _LEXEME.findall(source[prefix.end():])
    pos = 0
    for head in (["else", "if", "(", "val", ">", "10.0", ")", "{"], ["else", "{"]):
        if words[pos:pos + len(head)] != head:
            return False
        pos += len(head)
        depth = 1
        while pos < len(words) and depth:
            depth += (words[pos] == "{") - (words[pos] == "}")
            pos += 1
        if depth:
            return False
    return words[pos:pos + 4] == ["return", "iChars", ";", "}"]


def _stamp_profile(source):
    # Index inputs are signed cell coordinates after clipping by the host
    # raster. A leading column in 24h mode used to wrap to UINT_MAX, which
    # deliberately selects no glyph. The negative sentinel does the same.
    profiles = (
        (_DATE, "int charCodeForDateByIndex(vec3 d, int tIndex, bool monthFirst) { if (tIndex < 0) return 0;", 1),
        (_CLOCK, "int charCodeForTimeInSecondsByIndex(float timeInSec, int tIndex, bool showAMPM) {"
                 " if (tIndex < 0) return 0;", 1),
        (_STAMP, "int charCodeForTimeStampAtCell(ivec2 cellCoord) {", 1),
        (_STAMP_CALL, "int char_code = charCodeForTimeStampAtCell(thisCell);", 1),
        (_START_INDEX, "int startIndex = (!hours24) ? cellCoord.x : cellCoord.x - 1;", 1),
        (_CHAR_ZERO, "int char_code = 0;", 3),
    )
    for pattern, replacement, expected in profiles:
        source, count = pattern.subn(replacement + " ", source)
        if count != expected:
            raise ValueError("ISF packed clock needs the checked calendar and cell bindings")

    pair, year = _DIGIT_PAIR.search(source), _YEAR_PREFIX.search(source)
    if year and not _year_false_arm(source, year):
        year = None

    def select(match):
        # Keep only the requested digit when the original helper's integer
        # formula is proved. Other exact modulo reads select a component.
        statement = match.group()
        start, end = match.span("lookup")
        before = source[match.start():start]
        after = source[end:match.end()]
        pair_call = _PAIR_INIT.match(statement) if pair else None
        year_call = _YEAR_INIT.match(statement) if year else None
        if pair_call:
            init = before[pair_call.end():]
            return f"{init}{_PAIR}(int({pair_call[1]}), localIndex){after}"
        if year_call:
            init = before[year_call.end():]
            return f"{init}{_YEAR}(int(float(int(year))), localIndex){after}"
        keys = "xy" if match["width"] == "2" else "xyzw"
        choice = "(" + "".join(
            f"localIndex == {i} ? iChars.{key} : " for i, key in enumerate(keys[:-1])
        ) + f"iChars.{keys[-1]})"
        return before + choice + after

    edits = [(m.start(), m.end(), select(m)) for m in _DIGIT_READ.finditer(source)]
    if pair:
        edits.append((pair.end(), pair.end(), _PAIR_HELPER))
    if year:
        edits.append((year.start(), year.start(), _YEAR_HELPER))
    for first, last, replacement in sorted(edits, reverse=True):
        source = source[:first] + replacement + source[last:]
    return source


# This all-numeric surrogate upper-bounds every invocation before emission.
# The actual body uses one constant lookup and two unsigned shifts/masks.
COST_BODY = """
    if (!(code >= 0.0)) return 0.0;
    int index = min(int(min(code, 95.0)), 95);
    vec2 uv = mod(point, vec2(8.0, 16.0));
    int row = int(mod(uv.y - 1.0, 4.0));
    float flipped = 16.0 - uv.y + 1.0;
    int packed = index;
    int word = 0;
    if (flipped < 4.0) word = packed;
    else if (flipped < 8.0) word = packed;
    else if (flipped < 12.0) word = packed;
    else if (flipped < 16.0) word = packed;
    int col = int(uv.x);
    float line = mod(float(word) / exp2(float(8 * row)), 256.0);
    return mod(line / exp2(float(7 - col)), 2.0);
"""
STUB = f"float {GLYPH_CALL}(float code, vec2 point) {{ {COST_BODY} }}"


def lower_glyph_decoder(source):
    if not (table := _TABLE.search(source)):
        return source, None, False
    rows = tuple(_ROW.finditer(table["rows"]))
    if len(rows) != 96 or _TABLE.search(source, table.end()):
        raise ValueError("ISF packed glyph table needs exactly 96 four-word entries")
    raw = table["rows"]
    if (
        raw[:rows[0].start()].strip() or raw[rows[-1].end():].strip()
        or any(raw[a.end():b.start()].strip() != "," for a, b in zip(rows, rows[1:]))
    ):
        raise ValueError("ISF packed glyph entries must be comma-separated hexadecimal literals")
    size, decoder = _SIZE.search(source), DECODER.search(source)
    stamp = decoder is None
    if stamp:
        decoder = STAMP_DECODER.search(source)
    if not size or not decoder or not size.start() < table.start() < decoder.start():
        raise ValueError("ISF packed glyphs need the checked 8×16 decoder")
    outside = source[:decoder.start()] + source[decoder.end():]
    outside = outside[:table.start()] + outside[table.end():]
    private = "font_data|char_data|localRow|localCol|fourRowsData|current_line"
    if not stamp:
        private += "|char_code|uv"
    if re.search(rf"\b(?:{private})\b", outside):
        raise ValueError("ISF packed glyph decoder temporaries must stay local to the checked block")
    decoded = (
        f"float fillForCharCodeAtPixel(int charCode, vec2 inTexCoord) {{ "
        f"return {GLYPH_CALL}(float(charCode), inTexCoord); }}"
        if stamp else f"float current_pixel = {GLYPH_CALL}(96.0 * {decoder['seed']}, gl_FragCoord.xy);"
    )
    edits = (
        (size.start(), size.end(), "const vec2 glyphSize = vec2(8.0, 16.0);"),
        (table.start(), table.end(), STUB),
        (decoder.start(), decoder.end(), decoded),
    )
    for first, last, replacement in reversed(edits):
        source = source[:first] + replacement + source[last:]
    if stamp:
        source = _stamp_profile(source)
    return source, tuple(tuple(int(value, 16) for value in row.groups()) for row in rows), stamp


def glyph_glsl(table):
    words = ",\n".join("uvec4(" + ", ".join(f"0x{v:08x}u" for v in row) + ")" for row in table)
    matrix = GLYPH_PREFIX + "data"
    return f"""
const uvec4 {matrix}[96] = uvec4[96]({words});
float {GLYPH_CALL}(float code, vec2 point) {{
    if (!(code >= 0.0)) return 0.0;
    int index = int(min(code, 95.0));
    vec2 uv = mod(point, vec2(8.0, 16.0));
    uint row = uint(mod(uv.y - 1.0, 4.0));
    float flipped = 16.0 - uv.y + 1.0;
    uvec4 words = {matrix}[index];
    uint word = 0u;
    if (flipped < 4.0) word = words.x;
    else if (flipped < 8.0) word = words.y;
    else if (flipped < 12.0) word = words.z;
    else if (flipped < 16.0) word = words.w;
    uint col = uint(uv.x);
    uint line = (word >> (8u * row)) & 0xffu;
    return float((line >> (7u - col)) & 1u);
}}
"""
