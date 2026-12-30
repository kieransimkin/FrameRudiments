from hashlib import sha256

from PIL import Image
import pytest

from framerudiments.raster_depth_provenance import verify_parent_depth_chain


def test_registered_depth_provenance_rejects_insertions_and_wrong_crops(tmp_path):
    root = tmp_path / "root.png"
    child = tmp_path / "child.png"
    Image.new("RGB", (4, 4), "black").save(root)
    Image.new("RGB", (4, 4), "white").save(child)

    def crop(image):
        return image.crop((0, 0, 2, 2))

    row = {
        "zoom": 2,
        "parent_zoom": 1,
        "parent_sha256": sha256(root.read_bytes()).hexdigest(),
        "parent_crop_rgb_sha256": sha256(bytes(12)).hexdigest(),
        "source_kind": "generated_from_parent",
        "file": child.name,
        "sha256": sha256(child.read_bytes()).hexdigest(),
    }
    assert verify_parent_depth_chain(root, tmp_path, [row], crop) == 2
    with pytest.raises(ValueError, match="not generated from its parent"):
        verify_parent_depth_chain(root, tmp_path, [dict(row, source_kind="inserted_asset")], crop)
    with pytest.raises(ValueError, match="Incorrect generation crop"):
        verify_parent_depth_chain(root, tmp_path, [dict(row, parent_crop_rgb_sha256="wrong")], crop)
