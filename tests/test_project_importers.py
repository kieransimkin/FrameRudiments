import json
import wave
from zipfile import ZipFile

from PIL import Image
import pytest

from framerudiments.project_importers import importer_for, publish
from framerudiments.project_importers.parity import compare


def wav(path, sample=0):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        out.writeframes(sample.to_bytes(2, "little", signed=True) * 3840)


def fixture(tmp_path, *, effect=False, nested=False, duplicate=False):
    image, audio = tmp_path / "source.png", tmp_path / "source.wav"
    Image.new("RGB", (32, 32), "red").save(image)
    wav(audio)
    def clip(kind, uid):
        return {"thisUId": uid, "type": kind, "sourceUuid": uid,
                "filename": "/not-followed", "streamId": kind - 1, "tlBegin": 0,
                "tlEnd": 800000, "inPoint": 0, "outPoint": 800000,
                "effectChainList": [{"unknown": True}] if effect else []}
    info = {"timeline_mediaId": "MAIN", "project_timeline_duration": 800000,
            "project_timeline_resolution": [32, 32], "project_timeline_framerate": [25, 1],
            "project_editor_modify_version": "synthetic"}
    main = {"timelineId": 1, "type": 0, "trackInfos": [
        {"trackType": 1, "clipList": [clip(1, "image")]},
        {"trackType": 2, "clipList": [clip(2, "sound")]}]}
    doc = {"timelineInfos": [main, main] if nested else [main], "resources": []}
    path = tmp_path / "input.wfp"
    with ZipFile(path, "w") as archive:
        archive.writestr("ProjectFolder/project_info.json", json.dumps(info))
        archive.writestr("ProjectFolder/Medias/MAIN/timeline.wesproj", json.dumps(doc))
        if duplicate:
            with pytest.warns(UserWarning):
                archive.writestr("ProjectFolder/project_info.json", json.dumps(info))
    return path, {"image": image, "sound": audio}


def test_native_candidate_and_render(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    path, media = fixture(tmp_path)
    adapter = importer_for(path)
    inventory = adapter.inspect(path).inventory
    assert inventory["fps"] == [25, 1]
    plan = adapter.compile(path, media)
    assert not plan.blockers
    assert plan.project["audio"]["end_sample"] == 3840
    output = tmp_path / "native"
    assert publish(plan, output)["output_parity"] == "unverified"
    project = Project.load(output / "project.json")
    assert project.frame_count == 2
    compositor = Compositor(project)
    try:
        for i in range(2):
            image = compositor.frame(i)[0].convert("RGB")
            assert image.tobytes() == Image.new("RGB", (32, 32), "red").tobytes()
    finally:
        compositor.close()
    with pytest.raises(FileExistsError):
        publish(plan, output)


@pytest.mark.parametrize("option", ["effect", "nested"])
def test_unsupported_never_publishes(tmp_path, option):
    path, media = fixture(tmp_path, **{option: True})
    plan = importer_for(path).compile(path, media)
    assert plan.project is None and plan.blockers
    with pytest.raises(ValueError):
        publish(plan, tmp_path / "blocked")
    assert not (tmp_path / "blocked").exists()


def test_duplicate_archive_and_explicit_media(tmp_path):
    path, _ = fixture(tmp_path, duplicate=True)
    with pytest.raises(ValueError, match="duplicate"):
        importer_for(path).inspect(path)
    path, _ = fixture(tmp_path)
    assert importer_for(path).compile(path, {}).blockers


def test_decoded_parity_detects_pixel_sample_and_clock_changes(tmp_path):
    ref, cand = tmp_path / "reference", tmp_path / "candidate"
    ref.mkdir()
    cand.mkdir()
    for folder in (ref, cand):
        Image.new("RGB", (32, 32), "red").save(folder / "00000000.png")
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    wav(a)
    wav(b)
    def result(rate="25"):
        return compare(ref, cand, a, b, reference_fps="25", candidate_fps=rate)
    assert result()["status"] == "exact-decoded-match"
    assert result("24")["status"] == "different"
    Image.new("RGB", (32, 32), "blue").save(cand / "00000000.png")
    assert result()["first_difference"] == 0
    wav(b, 1)
    assert not result()["audio_equal"]
