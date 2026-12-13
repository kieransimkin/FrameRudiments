"""Compare native LUT and scalar grading on synthetic RGBA; no private inputs."""
from pathlib import Path
import argparse
import hashlib
import json
import statistics
import time
from unittest.mock import patch

from PIL import Image

from framerudiments.visual_style import VisualStyle


def benchmark(size, repeats):
    tile = Image.new("RGBA", (256, 256))
    tile.putdata([(value, value * 37 % 256, value * 97 % 256, alpha)
                  for alpha in range(256) for value in range(256)])
    source = tile.resize(size, Image.Resampling.NEAREST)
    times, hashes = {}, {}
    outputs = {}
    for route in ("scalar", "native_lut"):
        durations = []
        for _ in range(repeats):
            image = source.copy()
            style = VisualStyle({"brightness": .45})
            start = time.perf_counter()
            if route == "scalar":
                with patch("framerudiments.visual_style._channel_grade", return_value=None):
                    result = style.apply(image)
            else:
                result = style.apply(image)
            durations.append(time.perf_counter() - start)
        times[route] = durations
        hashes[route] = hashlib.sha256(result.tobytes()).hexdigest()
        outputs[route] = result
    assert hashes["scalar"] == hashes["native_lut"], "Grading output differs"
    return {"dimensions": size, "repeats": repeats, "seconds": times,
            "median_speedup": statistics.median(times["scalar"]) / statistics.median(times["native_lut"]),
            "pixel_sha256": hashes, "byte_equal": True,
            "scope": "synthetic colour grade; excludes transforms, composition and encoding"}, outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, default=3840)
    parser.add_argument("--height", type=int, default=2160)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not (1 <= args.width <= 7680 and 1 <= args.height <= 4320 and 1 <= args.repeats <= 10):
        parser.error("dimensions must be <=7680x4320; repeats must be 1..10")
    if args.output.exists():
        parser.error("preserve the existing evidence directory")
    args.output.mkdir(parents=True)
    result, outputs = benchmark((args.width, args.height), args.repeats)
    for name, image in outputs.items():
        image.thumbnail((960, 540))
        image.save(args.output / (name + ".png"))
    (args.output / "benchmark.json").write_text(json.dumps(result, indent=2) + "\n", "utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
