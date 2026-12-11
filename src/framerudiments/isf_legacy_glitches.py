"""Desktop GLSL compatibility for four separately pinned VIDVOX shaders."""

import re


def _replace_one(body: str, pattern: str, replacement: str) -> str:
    result, count = re.subn(pattern, replacement, body)
    if count != 1:
        raise ValueError("The pinned legacy glitch shader no longer matches its desktop profile")
    return result


def _broken_lcd(body: str) -> str:
    # The authored signed fBm may be negative. GLSL pow is undefined for
    # negative bases even here, where every exponent is positive.
    result, count = re.subn(r"\bpow\s*\(\s*f\s*,", "pow(max(f, 0.0),", body)
    if count != 3:
        raise ValueError("The pinned Broken LCD noise ramps do not match")
    return result


def _four_rectangles(body: str) -> str:
    # The source sets glitchCount to 3 and tests i > glitchCount before
    # doing any work. The extra six nominal iterations are unreachable.
    return _replace_one(
        body,
        r"for\s*\(int\s+i\s*=\s*0;\s*i\s*<\s*10;\s*\+\+i\)\s*\{\s*"
        r"if\s*\(i\s*>\s*glitchCount\)\s*break;",
        "for (int i = 0; i < 4; ++i) {",
    )


def _poly_glitch(body: str) -> str:
    # Desktop GLSL requires a constant global initializer. The reciprocal
    # was only used inside ColorForPtIndex, never while sizeSpread is zero.
    body = _replace_one(body, r"\bfloat\s+divisions\s*=\s*1\.0\s*/\s*sizeSpread\s*;", "")
    body = _replace_one(
        body,
        r"(vec4\s+ColorForPtIndex\s*\([^)]*\)\s*\{)",
        r"\1\n    float divisions = 1.0 / sizeSpread;",
    )
    body = _replace_one(body, r"\bvv_FragNormCoord\b", "isf_FragNormCoord")
    # At a positive but unrepresentably small spread, cell math can
    # overflow. Keep the author's passthrough for this degenerate grid.
    body = _replace_one(
        body, r"\bvec2\s+ptIndex\s*=\s*floor\s*\(thisPoint\s*/\s*inSpread\)\s*;", ""
    )
    body = _replace_one(
        body,
        r"if\s*\(sizeSpread\s*>\s*0\.0\)\s*\{",
        "if (sizeSpread > 0.0 && !isinf(2.0 / sizeSpread)) {\n"
        "        vec2 ptIndex = floor(thisPoint / inSpread);",
    )
    # Metadata offers only Single (0) and Double (1), so the authored
    # five-or-six attempt bound can be made explicit in the shader.
    return _replace_one(body, r"i\s*<\s*pointCount", "i < 6.0 && i < pointCount")


PROFILES = {
    "167fca49415b476b29929987b8f3079ea13f377cb45d9926b1089ec3aa5d5a4f": (
        "Broken LCD.fs", _broken_lcd, "Keep every authored noise octave; use zero for negative noise ramp bases.", 0,
    ),
    "85b9559eed380da253f8176eccdc651f3a8b270ca4eaef9e8955c94ace811820": (
        "Pattern Glitch.fs", _four_rectangles, "Keep the four authored rectangle attempts and every pattern choice.", 4,
    ),
    "06684f0fd3bbf58af6d586cedfee2e2d5ea9816da48aefa30f2641e414aaf3b8": (
        "Poly Glitch.fs", _poly_glitch,
        "Bind desktop coordinates and calculate spacing locally; zero or overflowing spacing passes through.", 6,
    ),
    "e931397f4651030d26e46a4c2c70241ead17c51d63e230f7fedea6e8fa9b1f1a": (
        "Stylize Glitch.fs", _four_rectangles, "Keep legal desktop overloads and all four rectangle attempts.", 4,
    ),
}
