"""Shared reference pixels for experimental backend qualification."""
from PIL import Image

SIZE = (19, 11)
PROGRESS = (0, .25, .5, .75, 1)


def sources():
    width, height = SIZE
    pixels = [[], []]
    for y in range(height):
        for x in range(width):
            pixels[0].append(((x * 41 + y * 3) % 256, (y * 43 + x) % 256, 239, [0, 64, 192, 255][x % 4]))
            pixels[1].append((18, (x * 29 + y) % 256, (y * 31 + x * 2) % 256, [0, 255, 128, 255][y % 4]))
    images = tuple(Image.new('RGBA', SIZE) for _ in pixels)
    for image, values in zip(images, pixels, strict=True):
        image.putdata(values)
    return images


def max_difference(a, b):
    return max(abs(x - y) for x, y in zip(a, b, strict=True))