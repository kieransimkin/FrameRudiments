"""Reviewed desktop morphology programs; keep each authored sample and pass."""


def _unchanged(body):
    return body


# The first tap initializes the colour and HSV value before either is read;
# authored radius uniforms are finite and bounded to [1, 15]. The reduced
# variants use radius 1 in their first pass. For each other sampling pass, an
# integral floating counter visits 0..floor(radius) inclusively; each positive
# index reads on both sides, for at most 31 texture samples per fragment.
PROFILES = {
    "704fa2c26b5d96afc7cc19705f5d9f5bc7d4d1959ed85843c5dff219151503cb": (
        "Dilate.fs", _unchanged, "Authored two-pass dark-channel propagation; no source edits.", 16,
    ),
    "4a668566fe78602f73c850a3e68a3d199ed0839e842197adc6859579106fdf8e": (
        "Erode.fs", _unchanged, "Authored two-pass bright-channel propagation; no source edits.", 16,
    ),
    "47a2b0b41d449e2231ad98b7a44e211101cb0001fd73bf38e0fbc7f321129002": (
        "Dilate-Fast.fs", _unchanged, "Authored downsampled passes and dark-channel blend; no source edits.", 16,
    ),
    "3c435bab89aa3817ba89bbd98e2f95e7eaaee281c2e0f5deeed895d95f9614ac": (
        "Erode-Fast.fs", _unchanged, "Authored downsampled passes and bright-channel blend; no source edits.", 16,
    ),
}
