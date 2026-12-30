"""Provenance checks before composing parent-derived continuous zooms."""

from hashlib import sha256
from pathlib import Path

from PIL import Image


def _file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_parent_depth_chain(root, directory, rows, crop_parent):
    """Verify ordered doublings and the actual RGB crop that fed each child.

    Callers supply the same registered crop function as the generator. This
    checks provenance, not visual continuity; the encoded reveal still needs review.
    A separately authored image is not a parent-derived depth.
    """
    prior_path = Path(root)
    directory = Path(directory).resolve()
    expected_zoom = 2
    prior_digest = _file_hash(prior_path)
    with Image.open(prior_path) as image:
        size = image.size
    for row in rows:
        if row.get("source_kind") != "generated_from_parent":
            raise ValueError(f"Depth {expected_zoom}× is not generated from its parent")
        if row.get("zoom") != expected_zoom or row.get("parent_zoom") != expected_zoom // 2:
            raise ValueError(f"Missing or out-of-order depth at {expected_zoom}×")
        if row.get("parent_sha256") != prior_digest:
            raise ValueError(f"Incorrect parent image at {expected_zoom}×")
        with Image.open(prior_path) as prior:
            crop = crop_parent(prior.convert("RGB"))
        crop_digest = sha256(crop.convert("RGB").tobytes()).hexdigest()
        if row.get("parent_crop_rgb_sha256") != crop_digest:
            raise ValueError(f"Incorrect generation crop at {expected_zoom}×")
        path = (directory / row["file"]).resolve()
        if path.parent != directory:
            raise ValueError("Depth files must be local to the declared directory")
        prior_digest = _file_hash(path)
        if row.get("sha256") != prior_digest:
            raise ValueError(f"Depth image changed at {expected_zoom}×")
        with Image.open(path) as image:
            if image.size != size:
                raise ValueError(f"Depth image dimensions changed at {expected_zoom}×")
        prior_path = path
        expected_zoom *= 2
    return expected_zoom // 2
