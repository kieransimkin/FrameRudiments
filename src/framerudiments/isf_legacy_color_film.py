"""Exact-source compatibility for the polyphonic palette and film transition."""

import re

_PALETTE_HELPER = re.compile(
    r"\bvec4\s+colorForAuthorAndNote\s*\(\s*int\s+author\s*,\s*int\s+note\s*\)\s*\{"
    r"\s*vec4\s+inputPixelColor\s*=\s*vec4\(0\.0\)\s*;\s*inputPixelColor\.a\s*=\s*1\.0\s*;"
    r"(?P<choices>.*?)\breturn\s+inputPixelColor\s*;\s*\}", re.S,
)
_AUTHOR = re.compile(r"\s*(?:else\s+)?if\s*\(author\s*==\s*(\d+)\)\s*\{([^{}]*)\}", re.S)
_NOTE = re.compile(
    r"\s*(?:else\s+)?if\s*\(note\s*==\s*(\d+)\)\s*inputPixelColor\.rgb\s*=\s*([A-Za-z_]\w*)\s*;"
)


def _matches(pattern, text):
    position = 0
    matches = []
    while match := pattern.match(text, position):
        matches.append(match)
        position = match.end()
    if text[position:].strip():
        raise ValueError("ISF polyphonic profile contains an unexpected palette statement")
    return matches


def _polyphonic(body):
    """Index the same author/note constants without 156 conditional branches."""
    helper = _PALETTE_HELPER.search(body)
    if not helper:
        raise ValueError("ISF polyphonic profile is missing the reviewed palette")
    palette = []
    for index, author in enumerate(_matches(_AUTHOR, helper['choices'])):
        if int(author[1]) != index:
            raise ValueError("ISF polyphonic profile author order has changed")
        notes = _matches(_NOTE, author[2])
        if [int(note[1]) for note in notes] != list(range(12)):
            raise ValueError("ISF polyphonic profile note order has changed")
        palette.extend(note[2] for note in notes)
    if len(palette) != 156:
        raise ValueError("ISF polyphonic profile needs exactly thirteen twelve-note palettes")
    rows = ",\n    ".join(", ".join(palette[i:i + 12]) for i in range(0, 156, 12))
    replacement = (
        f"const vec3 isf_polyphonic_palette[156] = vec3[156](\n    {rows}\n);\n"
        "vec4 colorForAuthorAndNote(int author, int note) {\n"
        "    if (author < 0 || author >= 13 || note < 0 || note >= 12) return vec4(0.,0.,0.,1.);\n"
        "    return vec4(isf_polyphonic_palette[author * 12 + note], 1.);\n}\n"
    )
    body = body[:helper.start()] + replacement + body[helper.end():]
    # Raster points are already inside the normalized viewport; clamp its edge
    # for drivers where multiplying the last sample could round up.
    body, hits = re.subn(
        r"\bint\s+thisIndex\s*=\s*int\(isf_FragNormCoord\.x \* float\(colorsCount\)\)\s*;",
        "int thisIndex = clamp(int(isf_FragNormCoord.x * float(colorsCount)), 0, colorsCount - 1);",
        body,
    )
    if hits != 1:
        raise ValueError("ISF polyphonic profile is missing its reviewed note lookup")
    return body


def _film_burn(body):
    """Normalize the three authored macros and avoid the desktop builtin name."""
    declarations = {
        "pi": r"(?m)^\s*#define\s+pi\s+3\.14159265358979323[^\S\n]*$",
        "clamps": r"(?m)^\s*#define\s+clamps\(x\)\s+clamp\(x,0\.,1\.\)[^\S\n]*$",
        "repeats": r"(?m)^\s*#define\s+repeats\s+50\.[^\S\n]*$",
    }
    for name, declaration in declarations.items():
        body, hits = re.subn(declaration, "\n", body)
        if hits != 1:
            raise ValueError(f"ISF film-burn profile is missing its reviewed {name} macro")
    body = re.sub(r"\bpi\b", "3.14159265358979323", body)
    body = re.sub(r"\brepeats\b", "50.", body)
    body = re.sub(
        r"\bclamps\((length\(p-vec2\(.+?\)\)\*mix\(20\.,70\.,rand\(i\)\))\)",
        r"clamp(\1,0.,1.)",
        body,
    )
    if re.search(r"\bclamps\b", body):
        raise ValueError("ISF film-burn profile is missing its reviewed clamp expression")
    body, hits = re.subn(r"\btexture(?=\s*\()", "isf_film_blend", body)
    if hits != 2:
        raise ValueError("ISF film-burn profile is missing its reviewed texture helper")
    return body


PROFILES = {
    "93c1ee2ac83e00b6afd76b1dbdd0f2cb3de03cd72f63b49c761c06c828ac0cc0": (
        "Color Organ Polyphonic.fs",
        _polyphonic,
        "Uses the same 13×12 author palettes as a constant lookup; guards the active-note array edge.",
        0,
    ),
    "0f4cc0d0e5bbd3eb6d6e39c8ca01edd12a5de3dc2dab63b82bc07f053a4053e6": (
        "Film Burn.fs",
        _film_burn,
        "Normalizes three exact macros and the legacy texture overload; retains 13 flare and 50 blur taps.",
        50,
    ),
}
