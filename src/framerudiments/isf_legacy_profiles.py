"""Exact-file compatibility for reviewed upstream ISF programs.

These hashes are a code allowlist, not a preset-name allowlist. A modified
file, however small the change, goes through the normal structural checker.
"""

from functools import lru_cache
from hashlib import sha256
from types import MappingProxyType
import re

from .gl_shader_guard import _strip_comments

CITY_FRAGMENT_SHA256 = "9a5cf9ad9dd48d780021bc5938b7c84a93c6b59f27f46b440726f1bf0f76d77d"
CITY_VERTEX_SHA256 = "53f73500fdfcc163eb836fcd129113a8d8f780cd17b93c29cb008fa785ad2696"
CITY_VERTEX_PROFILE = "reviewed-city-lights-quad"


@lru_cache(maxsize=1)
def reviewed_profiles():
    from . import (
        isf_legacy_city, isf_legacy_color_film, isf_legacy_geometry,
        isf_legacy_glitches, isf_legacy_morphology, isf_legacy_randoms,
    )

    profiles = {}
    for group in (
        isf_legacy_city, isf_legacy_color_film, isf_legacy_geometry,
        isf_legacy_glitches, isf_legacy_morphology, isf_legacy_randoms,
    ):
        if profiles.keys() & group.PROFILES.keys():
            raise RuntimeError("Duplicate exact ISF compatibility identity")
        for key, (name, adapt, notes, trips) in group.PROFILES.items():
            if not re.fullmatch(r"[0-9a-f]{64}", key) or not callable(adapt) or type(trips) is not int or trips < 0:
                raise RuntimeError(f"Invalid reviewed ISF profile: {name}")
        profiles.update(group.PROFILES)
    return MappingProxyType(profiles)


def clean_city_metadata(header):
    from .isf_legacy_city import clean_header

    return clean_header(header)


def city_vertex(raw, expected_sha256=None):
    from .isf_legacy_city import vertex_source

    digest = sha256(raw).hexdigest()
    if digest != CITY_VERTEX_SHA256 or (expected_sha256 is not None and digest != expected_sha256):
        raise ValueError("City Lights requires the exact reviewed vertex companion")
    return vertex_source(raw)


def compile_reviewed(raw, scopes, *, fragment_result, library, vertex):
    digest = sha256(raw).hexdigest()
    # All other shaders continue through the independent structural checker.
    profile = reviewed_profiles().get(digest)
    if profile is None:
        return None
    name, adapt, notes, max_trips = profile
    required_vertex = CITY_VERTEX_PROFILE if digest == CITY_FRAGMENT_SHA256 else None
    if vertex != required_vertex:
        raise ValueError(f"{name} requires its reviewed vertex configuration")
    text = raw.decode("utf-8-sig").lstrip()
    body = _strip_comments(text[text.index("*/") + 2:], allow_directives=True)
    body = adapt(body)
    # No includes, compiler extensions, while/do loops, direct data access,
    # or extra entry points are introduced by a compatibility adapter.
    if (
        len(body.encode("ascii")) > 64 * 1024
        or "#" in body
        or re.search(r"\b(?:while|do|layout|subroutine|atomicCounter|imageStore|imageLoad|barrier)\b", body)
        or len(re.findall(r"\bvoid\s+main\s*\(", body)) != 1
        or re.search(rf"\b{fragment_result}\b", body)
    ):
        raise ValueError(f"{name} does not match the reviewed desktop ABI")
    uniforms = "\n".join(
        f"uniform {ty} {key};" for key, ty in scopes.items()
        if key not in {"isf_FragNormCoord", "gl_FragCoord"}
    )
    body = re.sub(r"\bgl_FragColor\b", fragment_result, body)
    fragment = (
        f"#version 330\nin vec2 isf_FragNormCoord;\nout vec4 {fragment_result};\n"
        + uniforms + "\n" + library + "\n" + body
    )
    report = dict(
        policy="trusted-isf-exact-legacy-v1",
        legacy_profile=dict(file=name, source_sha256=digest, notes=notes, reviewed_max_loop_trips=max_trips),
        requires_date_start_utc=bool(re.search(r"\bDATE\b", body)),
        image_rects={},
        uniform_aliases={},
        varyings={},
        vertex_profile=vertex,
        # Do not infer aliasing opportunities from native source. Distinct
        # buffers retain their independent, conservative ping-pong slots.
        pass_reads=None,
    )
    return fragment, report
