"""Explicit candidate for the observed version-1 Filmora gain wheel."""
PROFILE = "three-zone-rgb-stops-hsl"


def wheel_candidate(effect):
    from .filmora_sharpen import WHEEL_ID, sharpen_candidate
    if not isinstance(effect, dict) or effect.get("id") != WHEEL_ID:
        raise ValueError("Expected an observed ColorWheel record")
    candidate = sharpen_candidate(effect, wheel_profile=PROFILE)
    return {**candidate, "profile": PROFILE}
