"""Pinned still and CFR footage bindings for the ISF inputImage sampler."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

from .io import fields
from .sonic_club_footage import PreparedClubFootage

MAX_DIMENSION = 2048
MAX_PIXELS = 2_097_152
MAX_PNG_BYTES = 24 * 1024 * 1024


def check_size(size):
    if max(size) > MAX_DIMENSION or size[0] * size[1] > MAX_PIXELS:
        raise ValueError("ISF inputImage exceeds its 2048-side / 2 Mi-pixel texture budget")


class ISFImageInput:
    def __init__(self, project, settings):
        fields(settings, {"file", "footage"}, "ISF input_image")
        if len(settings) != 1:
            raise ValueError("ISF input_image needs exactly one local file or prepared footage binding")
        self.footage = None
        self.still = None
        if "file" in settings:
            ref = project.ref(settings["file"])
            with Path(ref["path"]).open("rb") as stream:
                raw = stream.read(MAX_PNG_BYTES + 1)
            if len(raw) > MAX_PNG_BYTES or sha256(raw).hexdigest() != ref["sha256"]:
                raise ValueError("ISF inputImage PNG is too large or changed after pinning")
            with Image.open(BytesIO(raw)) as png:
                check_size(png.size)
                if png.format != "PNG" or png.mode not in ("RGB", "RGBA") or getattr(png, "n_frames", 1) != 1:
                    raise ValueError("ISF inputImage still needs an RGB or RGBA single-frame PNG")
                self.size = png.size
                self.still = png.convert("RGBA")
            self.evidence = dict(kind="still", sha256=ref["sha256"], size=self.size)
        else:
            config = settings.get("footage")
            fields(config, {"manifest", "offset_seconds", "edge"}, "ISF prepared footage")
            if "manifest" not in config:
                raise ValueError("ISF footage needs the prepared frame manifest pin")
            self.footage = PreparedClubFootage(project, dict(config, fit="contain"))
            self.size = self.footage.width, self.footage.height
            check_size(self.size)
            if self.footage.edge == "error" and (
                float(project.slice_duration) + self.footage.offset
                > len(self.footage.refs) / float(self.footage.rate) + 1e-9
            ):
                raise ValueError("ISF inputImage prepared footage does not cover the source excerpt")
            self.evidence = dict(
                kind="footage",
                sha256=self.footage.evidence["manifest"]["sha256"],
                size=self.size,
                rate=str(self.footage.rate),
                edge=self.footage.edge,
                offset=self.footage.offset,
            )

    def frame_number(self, elapsed):
        return 0 if self.footage is None else self.footage.index(elapsed)

    def bytes(self, index):
        image = self.still if self.footage is None else self.footage._cached(index, self.size)
        # PNG row zero is the top; GL texture row zero is the bottom.
        return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()
