"""Split a single generated join into registered, lossless overlapping tiles."""

import numpy as np
from PIL import Image


def split_shared_join(image: Image.Image, overlap: int) -> tuple[Image.Image, Image.Image]:
    """Split one result; never generate the two sides independently."""
    width, height = image.size
    if not isinstance(overlap, int) or not 0 < overlap < width or (width - overlap) % 2:
        raise ValueError("The overlap must be a positive, centred band inside the shared image.")
    edge = (width - overlap) // 2
    return image.crop((0, 0, edge + overlap, height)), image.crop((edge, 0, width, height))


def reunite_shared_join(left: Image.Image, right: Image.Image, overlap: int) -> Image.Image:
    """Join only if the overlap is pixel-identical; no cross-fade is necessary."""
    width, height = left.size
    if right.size != left.size or right.mode != left.mode or not 0 < overlap < width:
        raise ValueError("Shared join halves must have matching geometry, modes and overlap.")
    a = left.crop((width - overlap, 0, width, height))
    b = right.crop((0, 0, overlap, height))
    if not np.array_equal(np.asarray(a), np.asarray(b)):
        raise ValueError("Shared join overlap differs; rebuild both halves from one model pass.")
    image = Image.new(left.mode, (2 * width - overlap, height))
    image.paste(left)
    image.paste(right, (width - overlap, 0))
    return image
