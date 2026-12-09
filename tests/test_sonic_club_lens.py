"""Source-timed Club Lens passes preserve protected picture pixels."""

from contextlib import closing
from hashlib import sha256
import json

from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.video_adapters import MANIFEST_SCHEMA
import test_sonic_visualisers as shared

fixture = shared.fixture


def pin(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def prepare(fixture, *, clean=False, repeats=1, edge="loop"):
    p = shared.build(fixture, "club-lens", repeats=repeats)
    root = fixture[3]
    frames = []
    for i, color in enumerate(("#405063", "#5a5266", "#765e52")):
        path = root / f"shot-{i}.png"
        Image.new("RGB", (40, 32), color).save(path)
        frames.append(pin(path))
    manifest = root / "movie.json"
    manifest.write_text(json.dumps(dict(schema=MANIFEST_SCHEMA, width=40, height=32, fps=4, frames=frames)))
    cue = root / "club.lrc"
    cue.write_text("[00:00.515]Drop\n", encoding="utf-8")
    grade = 0 if clean else 0.4
    beam = 0 if clean else 0.85
    cfg = p.data["layers"][0]
    cfg.update(
        bounds=[0, 0, 240, 150],
        club_lens=dict(
            footage=dict(manifest=pin(manifest), edge=edge),
            protected=[[0.38, 0.30, 0.62, 0.68]],
            feather=0.04,
            trigger="both",
            sweep_seconds=0.65,
        ),
        stage_track=dict(
            default=dict(grade=grade, beam=beam),
            cues=dict(Drop=dict(state=dict(hue=1.0, grade=grade, beam=beam))),
        ),
    )
    return Project(dict(p.data, cues=pin(cue)), root)


def test_native_mask_keeps_faces_titles_and_input_sound_untouched(fixture):
    active, clean = prepare(fixture), prepare(fixture, clean=True)
    with (
        closing(Compositor(active, layer_cache=False)) as a,
        closing(Compositor(clean, layer_cache=False)) as b,
    ):
        f0 = a.frame(0)[0]
        x = a.frame(18)[0]
        y = b.frame(18)[0]
        assert active.audio_ref["sha256"] == clean.audio_ref["sha256"]
        assert f0.getpixel((120, 75)) != x.getpixel((120, 75)), "Footage advances in the protected rectangle"
        safe = (92, 45, 148, 101)
        assert x.crop(safe).tobytes() == y.crop(safe).tobytes()
        assert x.tobytes() != y.tobytes()
        assert a.frame_reports()["sonic"]["club_lens"]["footage_frame"] == 2


def test_cues_beats_peaks_and_repeats_use_source_seconds(fixture):
    with closing(Compositor(prepare(fixture, repeats=2), layer_cache=False)) as c:
        c.frame(14)
        early = c.frame_reports()["sonic"]["club_lens"]
        assert not any(x["trigger"] == "peak" for x in early["active_sweeps"])
        current = c.frame(15)[0].tobytes()
        report = c.frame_reports()["sonic"]["club_lens"]
        assert report["stage"]["name"] == "Default"
        assert {(round(x["source_seconds"], 6), x["trigger"]) for x in report["active_sweeps"]} >= {
            (0.5, "beat"),
            (0.5, "peak"),
        }
        c.frame(16)
        assert c.frame_reports()["sonic"]["club_lens"]["stage"]["cue_seconds"] == 0.515
        assert c.frame(135)[0].tobytes() == current


def test_prepared_footage_boundary_and_pin_failures(fixture):
    p = prepare(fixture, edge="error")
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(22)
        with pytest.raises(ValueError, match="outside the prepared"):
            c.frame(23)
    altered = fixture[3] / "shot-1.png"
    altered.write_bytes(b"modified")
    with pytest.raises(ValueError, match="Input hash mismatch"):
        Compositor(p)


def test_beat_only_overlay_requires_no_peak_recording(fixture):
    p = prepare(fixture)
    cfg = p.data["layers"][0]
    cfg.pop("peaks")
    cfg["club_lens"] = dict(trigger="beats", protected=[[0.4, 0.3, 0.6, 0.7]])
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(15)
        assert all(
            row["trigger"] == "beat" for row in c.frame_reports()["sonic"]["club_lens"]["active_sweeps"]
        )


def test_preparation_pins_sequential_rgb_frames_and_exact_rational(tmp_path):
    from framerudiments.sonic_club_footage import write_footage_manifest

    for i in [1, 3]:
        Image.new("RGB", (40, 32), "#5a5266").save(tmp_path / f"{i:08}.png")
    with pytest.raises(ValueError, match="missing frame"):
        write_footage_manifest(tmp_path, "30000/1001")
    Image.new("RGB", (40, 32), "#405063").save(tmp_path / "00000002.png")
    result = write_footage_manifest(tmp_path, "30000/1001")
    manifest = tmp_path / "frames.json"
    data = json.loads(manifest.read_text())
    assert data["fps"] == "30000/1001"
    assert [row["path"] for row in data["frames"]] == ["00000001.png", "00000002.png", "00000003.png"]
    assert result["sha256"] == sha256(manifest.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        write_footage_manifest(tmp_path, 30)


def test_rectangle_feather_starts_outside_the_exact_core(fixture):
    p = prepare(fixture)
    cfg = p.data["layers"][0]["club_lens"]
    cfg["feather"] = 0.1
    with closing(Compositor(p, layer_cache=False)) as c:
        permitted = c.layers[0].club_lens._coverage((240, 150))
        values = [permitted.getpixel((x, 75)) for x in (96, 91, 90, 86, 80, 74)]
        assert values[:2] == [0, 0]
        assert 0 < values[2] < 30 and values == sorted(values) and values[-1] == 255
