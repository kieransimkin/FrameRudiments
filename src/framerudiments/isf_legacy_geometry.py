"""Exact-source compatibility adaptations for reviewed ISF geometry shaders."""

import re


def _sub(body, pattern, replacement, count=1):
    result, found = re.subn(pattern, replacement, body)
    if found != count:
        raise ValueError("Reviewed ISF geometry source no longer matches its compatibility profile")
    return result


def _circle_warp(body):
    body = _sub(body, r"vec4\s+inputPixelColor;", "vec4 inputPixelColor = vec4(0.0);")
    body = _sub(body, r"(vec4 inputPixelColor = vec4\(0\.0\);)",
                r"\1\n    if (width <= 0.0 || radius <= 0.0) { gl_FragColor = inputPixelColor; return; }")
    body = _sub(
        body, r"float a = atan\(\(returnMe.y-0.5\),\(returnMe.x-0.5\)\);",
        "vec2 axis = returnMe - 0.5;\n"
        "    float a = axis.x == 0.0 ? sign(axis.y) * (0.5 * pi) : atan(axis.y, axis.x);",
    )
    body = _sub(body, r"float\s+a\s*=\s*\(atan\(ct.y-pt.y,ct.x-pt.x\)\s*\+\s*pi\)\s*/\s*\(2.0\*pi\);", "")
    return _sub(
        body,
        r"pt\.y -= 0\.5;\s*pt\.y /= 2\.0\*sqrt\(pow\(radius,2\.0\)-pow\(\(pt\.x-0\.5\),2\.0\)\);"
        r"\s*pt\.y \+= 0\.5;\s*inputPixelColor = IMG_NORM_PIXEL\(inputImage,pt\);",
        "float span = pow(radius,2.0)-pow(abs(pt.x-0.5),2.0);\n"
        "        if (span > 0.0) {\n"
        "            pt.y -= 0.5;\n"
        "            pt.y /= 2.0*sqrt(span);\n"
        "            pt.y += 0.5;\n"
        "            inputPixelColor = IMG_NORM_PIXEL(inputImage,pt);\n"
        "        }",
    )


def _circle_wrap(body):
    body = _sub(body, r"vec4\s+inputPixelColor;", "vec4 inputPixelColor = vec4(0.0);")
    body = _sub(
        body, r"atan\(loc\.x-center\.x,loc\.y-center\.y\)",
        "((loc.y == center.y) ? sign(loc.x-center.x)*halfpi : atan(loc.x-center.x,loc.y-center.y))",
    )
    return _sub(
        body, r"\(\(loc.x < 0.0\)\|\|\(loc.x > 1.0\)\|\|\(loc.y < 0.0\)\|\|\(loc.y > 1.0\)\)",
        "(!(loc.x >= 0.0 && loc.x <= 1.0 && loc.y >= 0.0 && loc.y <= 1.0))",
    )


def _diagonal_blur(body):
    return _sub(body, r"vec4\s+returnMe;", "vec4 returnMe = vec4(0.0);")


def _hatch_blur(body):
    body = _diagonal_blur(body)
    return _sub(body, r"\bfloat\s+i;", "")


def _line_group(body):
    body = _sub(body, r"(if \(x < leftX\)\s*return) 0;", r"\1 0.0;")
    body = _sub(
        body, r"vec4\s+out_color\s*=\s*vec4\(0\.0\);",
        "vec4 out_color = vec4(0.0);\n"
        "    if (lineCount < 1.0) { gl_FragColor = out_color; return; }",
    )
    body = _sub(body, r"float\s+nearestNode = \(x - leftX\) / distanceBetweenNodes;",
                "float nearestNode = distanceBetweenNodes == 0.0 ? 0.0 : (x - leftX) / distanceBetweenNodes;")
    body = _sub(
        body, r"float\s+distanceBetweenNodes\s*=\s*(totalNormLength \* RENDERSIZE\.[xy]) / \(lineCount - 1\);",
        r"float distanceBetweenNodes = lineCount == 1.0 ? 0.0 : \1 / (lineCount - 1);", count=3,
    )
    body = _sub(
        body, r"float\s+progress = \(reverseOrder\) \? float\(i\) / \(lineCount - 1\.0\)"
        r" : 1\.0 - float\(i\) / \(lineCount - 1\.0\);",
        "float progress = lineCount == 1.0 ? (reverseOrder ? 0.0 : 1.0) : "
        "((reverseOrder) ? float(i) / (lineCount - 1.0) : 1.0 - float(i) / (lineCount - 1.0));",
    )
    return _sub(
        body, r"clamp\(duv/d, 0\., 1\.\)", "(d == 0.0 ? 0.0 : clamp(duv/d, 0., 1.))",
    )


PROFILES = {
    "5040711ecf3ab218ac4a54ed88c44f654217e6aa8268955e72e223dace92266d": (
        "Circle Warp.fs", _circle_warp,
        "Transparent outside the circle or at zero extent; defined axial angle and nonnegative squared base.", 0,
    ),
    "5b2737ce0f73505d716a9b87d26441fee805ee68461a180717ffadfd64c30616": (
        "Circle Wrap Distortion.fs", _circle_wrap,
        "Transparent for zero radius or invalid sample coordinates; define the angle on the polar axis.", 0,
    ),
    "617d2a317333e8ba3582f0d2ee21d05f23c282911fb8a11f5fa3486221881b74": (
        "Diagonal Blur.fs", _diagonal_blur,
        "Zero-initialize the sum; preserve the original sample coordinates, weights and 125-visit loop.", 125,
    ),
    "6c332f5e102662d3b7468e146f7e644cc4c18efd4218a1d945c6dcde17cc5357": (
        "Hatch Blur.fs", _hatch_blur,
        "Zero-initialize the sum and remove an unused shadowed iterator; two independent 75-visit loops.", 75,
    ),
    "68a98104c4f2418d556d4be066620db44cc0b0ebaff96a39ea3e1b6e88dac841": (
        "Line Group.fs", _line_group,
        "Preserve the authored node window; define empty, single-node and collapsed-axis cases. "
        "Index bounds are constrained by the declared 0–360 node control.", 360,
    ),
}
