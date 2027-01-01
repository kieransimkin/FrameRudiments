"""Pinned and tracked source coverage, linked into the native matte graph."""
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

    def rgba(self,image=None,*,frame=0,seconds=None):
        self.check()
        with Image.frombytes("L", self.size, self.pixels) as alpha:
            matte = Image.new("RGBA", self.size)
            matte.putalpha(alpha)
            return matte


    def close(self):
        pass


class SegmentationMatte:
    """One existing SAM tracker per native source occurrence, loaded lazily."""
    dynamic=True

    def __init__(self, project, cfg, size):
        from copy import deepcopy
        from .sam_matte import FIELDS, SamMatte, validate
        fields(cfg, FIELDS|{"encoding","expand","feather","invert"}, "source segmentation matte")
        options={key:cfg[key] for key in FIELDS if key in cfg}
        validate(options,1)
        # Selecting the background in SAM preserves empty coverage on misses.
        # Inversion of an empty failed acquisition would expose the whole input.
        if cfg.get("invert",False) is not False:
            raise ValueError("Choose sam_region=background rather than inverting a segmentation matte")
        self.config=deepcopy(cfg)
        self.node={"matte_channel":"alpha","mask_combine":"multiply","alpha_source":"current",
                   **{k:cfg[k] for k in ("expand","feather") if k in cfg}}
        validate_matte(self.node,2)
        self.size=size
        self.tracker=SamMatte(options,project.base)

    def check(self):
        # Exact local model pins are verified by the existing tracker on use.
        pass

    def rgba(self,image=None,*,frame=0,seconds=None):
        from types import SimpleNamespace
        if image is None or image.size!=self.size or image.mode!="RGBA":
            raise ValueError("Segmentation matte requires its original source RGBA raster")
        # Ignore hidden colour and apply the actual input alpha exactly once,
        # in the downstream graph matte rather than multiplying it twice.
        if image.getbbox() is None:
            return self.tracker.render(image,SimpleNamespace(frame=frame,source_seconds=seconds))
        with Image.new("RGBA",image.size,(0,0,0,255)) as opaque:
            opaque.alpha_composite(image)
            return self.tracker.render(opaque,SimpleNamespace(frame=frame,source_seconds=seconds))

    def report(self):
        return self.tracker.report()

    def close(self):
        self.tracker.close()


def source_matte(project,cfg,size):
    if isinstance(cfg,dict) and cfg.get("encoding")=="sam":
        return SegmentationMatte(project,cfg,size)
    return SourceMatte(project,cfg,size)


def has_dynamic_source_matte(cfg):
    """Nested stateful trackers must not serve cached surfaces from other histories."""
    if not isinstance(cfg,dict):
        return False
    matte=cfg.get("source_matte")
    return ((isinstance(matte,dict) and matte.get("encoding")=="sam")
            or any(has_dynamic_source_matte(child) for child in cfg.get("layers",[])))
