"""Pinned still-source coverage, linked into the native matte graph."""
from hashlib import sha256
from pathlib import Path
from PIL import Image
from .io import fields
from .effect_graph_mattes import validate_matte


def _identity(path):
    st = Path(path).stat()
    return st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_dev, st.st_ino


class SourceMatte:
    def __init__(self, project, cfg, size):
        fields(cfg, {"asset", "encoding", "member", "member_sha256", "alpha_sha256", "expand", "feather", "invert"},
               "source matte")
        self.asset = project.ref(cfg["asset"])
        self.identity = _identity(self.asset["path"])
        self.config = {**cfg, "asset": {"path": self.asset["path"], "sha256": self.asset["sha256"]}}
        self.node = {"matte_channel": "alpha", "mask_combine": "multiply", "alpha_source": "current",
                     **{k: cfg[k] for k in ("expand", "feather", "invert") if k in cfg}}
        validate_matte(self.node, 2)
        encoding = cfg.get("encoding")
        if encoding == "filmora-ivos-v5":
            from .project_importers.filmora_ivos import decode_ivos
            pixels, receipt = decode_ivos(self.asset["path"], cfg.get("member"))
            if (receipt["flag"] != 1 or receipt["member_sha256"] != cfg.get("member_sha256")
                    or (receipt["width"], receipt["height"]) != size):
                raise ValueError("Pinned IVOS mask identity or source raster differs")
        elif encoding == "png-luma":
            if "member" in cfg or "member_sha256" in cfg:
                raise ValueError("PNG matte cannot reference archive members")
            if size[0]*size[1] > 32*1024*1024 or self.asset["bytes"] > 32*1024*1024:
                raise ValueError("PNG matte exceeds bounded raster or file size")
            with Image.open(self.asset["path"]) as image:
                if image.format != "PNG" or image.mode != "L" or image.size != size or getattr(image, "n_frames", 1) != 1:
                    raise ValueError("PNG matte requires same-sized single-frame L coverage")
                pixels = image.tobytes()
        else:
            raise ValueError("Unknown still source matte encoding")
        if sha256(pixels).hexdigest() != cfg.get("alpha_sha256"):
            raise ValueError("Pinned matte decoded alpha checksum differs")
        self.check()
        self.pixels, self.size = pixels, size

    def check(self):
        if _identity(self.asset["path"]) != self.identity:
            raise ValueError("Pinned source matte asset changed")

    def rgba(self):
        self.check()
        with Image.frombytes("L", self.size, self.pixels) as alpha:
            matte = Image.new("RGBA", self.size)
            matte.putalpha(alpha)
            return matte
