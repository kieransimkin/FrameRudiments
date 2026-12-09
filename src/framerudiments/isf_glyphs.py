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
_decoder_words = _LEXEME.findall(_DECODER)
DECODER = re.compile(r"\b" + "".join(
    (r"(?P<seed>[A-Za-z_]\w*)" if word == "SEED" else re.escape(word))
    + (r"\s+" if _WORDLIKE.match(word) and _WORDLIKE.match(after) else r"\s*")
    for word, after in zip(_decoder_words, [*_decoder_words[1:], ";"], strict=True)
))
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
        return source, None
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
    if not size or not decoder or not size.start() < table.start() < decoder.start():
        raise ValueError("ISF packed glyphs need the checked 8×16 decoder")
    outside = source[:decoder.start()] + source[decoder.end():]
    outside = outside[:table.start()] + outside[table.end():]
    if re.search(r"\b(?:font_data|char_code|char_data|uv|localRow|localCol|fourRowsData|current_line)\b", outside):
        raise ValueError("ISF packed glyph decoder temporaries must stay local to the checked block")
    edits = (
        (size.start(), size.end(), "const vec2 glyphSize = vec2(8.0, 16.0);"),
        (table.start(), table.end(), STUB),
        (decoder.start(), decoder.end(),
         f"float current_pixel = {GLYPH_CALL}(96.0 * {decoder['seed']}, gl_FragCoord.xy);"),
    )
    for first, last, replacement in reversed(edits):
        source = source[:first] + replacement + source[last:]
    return source, tuple(tuple(int(value, 16) for value in row.groups()) for row in rows)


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
