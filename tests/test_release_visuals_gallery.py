"""The release gallery must not silently mix renders on different clocks."""

from hashlib import sha256
import importlib
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image
import pytest


@pytest.fixture
def gallery(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "integration"))
    return importlib.import_module("qualify_release_visuals")


def receipts(gallery, parent):
    parent.mkdir()
    source = dict.fromkeys(gallery.SOURCE_FIELDS, "demo")
    source.update(
        title="One < Mix", artist="A & B", source_seconds=[gallery.START, gallery.END], sample_rate=44100
    )
    for slug, *_ in gallery.PANELS:
        directory = parent / slug
        directory.mkdir()
        (directory / "evidence.json").write_text(
            json.dumps(
                dict(schema=f"framerudiments.{slug}-gallery.v1", status="passed", source=source, videos={})
            ),
            encoding="utf-8",
        )


@pytest.mark.parametrize("field", ["source_sha256", "source_seconds", "beat_grid_sha256", "analysis_sha256"])
def test_reject_mixed_receipts(gallery, tmp_path, field):
    site = tmp_path / "site"
    receipts(gallery, site)
    gallery.checked_receipts(site)
    path = site / "club-lens" / "evidence.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["source"][field] = "mismatch"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="club-lens: source or analysis provenance mismatch"):
        gallery.checked_receipts(site)


def test_page_links_and_cue_explanation(gallery):
    html = gallery.gallery_html({"title": "<Demo>", "artist": "A & B"})
    assert "&lt;Demo&gt;" in html and "A &amp; B" in html
    assert html.count("<video controls playsinline") == 2
    assert 'href="evidence.json"' in html
    assert "3.50s" in html and "20.50s in the song" in html
    for slug, *_ in gallery.PANELS:
        assert f'href="../{slug}/"' in html


def test_ffmpeg_four_up_preserves_sound_and_panel_order(gallery, tmp_path, monkeypatch):
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("Needs FFmpeg and ffprobe")
    site = tmp_path / "site"
    receipts(gallery, site)
    monkeypatch.setattr(gallery, "LAYOUTS", {"widescreen": (256, 144), "portrait": (144, 256)})
    colors = ("red", "lime", "blue", "white")
    for (slug, *_), color in zip(gallery.PANELS, colors, strict=True):
        base = site / slug
        row = json.loads((base / "evidence.json").read_text(encoding="utf-8"))
        for aspect, (w, h) in gallery.LAYOUTS.items():
            folder = base / aspect
            folder.mkdir()
            video = folder / "video.mp4"
            subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color={color}:s={w}x{h}:r=60:d=7",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:sample_rate=44100:duration=7",
                    "-ac",
                    "2",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
                    "-c:a",
                    "aac",
                    str(video),
                ],
                check=True,
            )
            row["videos"][aspect] = dict(
                sha256=sha256(video.read_bytes()).hexdigest(), pcm_sha256=gallery.audio_digest(ffmpeg, video)
            )
        (base / "evidence.json").write_text(json.dumps(row), encoding="utf-8")

    output = site / "release-visuals"
    gallery.qualify(site, output, ffmpeg, ffprobe)
    record = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
    assert record["input_native_videos_verified"] == 8
    assert [row["frame"] for row in record["cue_frames"]] == [60, 141, 210, 270]
    assert len({video["pcm_sha256"] for video in record["videos"].values()}) == 1
    for aspect, (w, h) in gallery.LAYOUTS.items():
        with Image.open(output / f"{aspect}.png") as image:
            x2, y2 = w + gallery.GAP, h + gallery.LABEL + gallery.GAP
            points = [
                (w // 2 + x, gallery.LABEL + h // 2 + y) for x, y in ((0, 0), (x2, 0), (0, y2), (x2, y2))
            ]
            for point, ref in zip(
                points, [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)], strict=True
            ):
                assert max(abs(a - b) for a, b in zip(image.getpixel(point), ref, strict=True)) < 25

    corrupted = site / "club-lens" / "portrait" / "video.mp4"
    corrupted.write_bytes(corrupted.read_bytes() + b"changed")
    rejected = site / "rejected"
    with pytest.raises(ValueError, match="receipt hash mismatch"):
        gallery.qualify(site, rejected, ffmpeg, ffprobe)
    assert not rejected.exists()
