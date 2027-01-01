import hashlib
import shutil
import subprocess

import pytest
from PIL import Image, ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_downloaded_visual_plates import PLATES, inspect_visual_plate
from framerudiments.video_adapters import VideoInput


def make_plate(path):
    image = Image.new("RGBA", (64, 48), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((16, 12, 47, 35), fill=(220, 30, 70, 180))
    if path.suffix == ".png":
        image.save(path)
    else:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg or not shutil.which("ffprobe"):
            pytest.skip("FFmpeg tools unavailable")
        png = path.with_suffix(".png")
        image.save(png)
        cmd = [ffmpeg, "-v", "error", "-nostdin", "-loop", "1", "-framerate", "25", "-i", str(png),
               "-an", "-frames:v", "4", "-c:v", "libvpx-vp9", "-threads", "1", "-auto-alt-ref", "0",
               "-pix_fmt", "yuva420p", str(path)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)


@pytest.mark.parametrize("identity", PLATES)
def test_visual_plate(tmp_path, identity):
    pkg = tmp_path / "Package"
    folder = pkg / "Data"
    folder.mkdir(parents=True)
    typ, rid, slug = identity
    fname, layout = PLATES[identity]
    path = folder / fname
    make_plate(path)
    rec = inspect_visual_plate(folder, identity)
    row = {"key": "plate", "kind": f"resource-type-{typ}", "resource_type": typ, "resource_id": rid,
           "slug": slug, "availability": "downloaded-payload", "local_package": "Package",
           "visual_plate_recipe": {**rec, "data_directory": "Data"}}
    report = annotate_native_comparisons({"entries": [row]})
    assert row["output_parity"] == "unverified"
    ctl = {"native_pose": {"scale": .5}, "native_mix": 1, "native_blend": "normal"}
    graph = catalog_preview_graph(report, "plate", progress=.5, profile_root=tmp_path, visual_controls=ctl)
    base = Image.new("RGBA", (128, 96), (20, 40, 60, 255))
    out = EffectGraph(graph).render({"a": base})
    assert out.getpixel((0, 0)) == base.getpixel((0, 0))
    assert out.getpixel((64, 48)) != base.getpixel((64, 48))
    transparent = EffectGraph(graph).render({"a": Image.new("RGBA",base.size)})
    assert transparent.getpixel((0, 0))[3] == 0
    assert 150 <= transparent.getpixel((64, 48))[3] <= 200
    if layout == "rgba_video_vp9":
        source = VideoInput.open(path, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        assert source.codec == "vp9" and source.embedded_alpha
        with source.read(2, rgba=True) as frame:
            lo, hi = frame.getchannel("A").getextrema()
            assert lo == 0 and 160 <= hi <= 200
        assert graph["nodes"][-1]["overlay_frame"] == 2
        assert source.read(2).mode == "RGB"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="changed"):
        catalog_preview_graph(report, "plate", profile_root=tmp_path, visual_controls=ctl)
