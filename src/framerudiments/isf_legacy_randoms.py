"""Desktop compatibility for the pinned random drawing and tile shaders."""

import re


def _as_authored(body):
    return body


def _replicate_random(body):
    # The legacy seed has no metadata bounds. It can be finite as a float
    # yet overflow the hash dot product. A neutral hash is deterministic in
    # that case; finite products keep the authored hash and layer ordering.
    return re.sub(
        r"return\s+fract\(sin\(dot\(co\.xy\s*,\s*vec2\(12\.9898,78\.233\)\)\)\s*\*\s*43758\.5453\);",
        "float hashInput = dot(co.xy, vec2(12.9898,78.233));\n"
        "    if (isnan(hashInput) || isinf(hashInput)) return 0.0;\n"
        "    return fract(sin(hashInput) * 43758.5453);",
        body,
        count=1,
    )


PROFILES = {
    "f75e24bb98b1d4123651d73fb8866f85bd83f9fc5d27148379324203d736e88b": (
        "Random Lines.fs", _as_authored,
        "Keeps the authored random stream, line construction and 60-iteration loop.", 60,
    ),
    "3c552c6a428072e0135ea95ef02d7733d195e94eec1efc7ffd2e9e1ae096d58c": (
        "Random Shape.fs", _as_authored,
        "Keeps the authored triangle construction, random stream and 90-iteration loop.", 90,
    ),
    "941b43992403c9c259a03ea41b8e51fa009294c27d9360be2ae7ab2eb191f406": (
        "Replicate Random.fs", _replicate_random,
        "Keeps the 15-copy loop; a seed whose hash input overflows draws with a neutral hash.", 15,
    ),
}
