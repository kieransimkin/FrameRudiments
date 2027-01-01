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


def test_real_wfp_guid_and_exact_clock_inventory(tmp_path):
    from framerudiments.project_importers.filmora_metadata import safe_timeline_member

    guid = "{01234567-89AB-4cde-8012-3456789ABCDE}"
    info = {"timeline_mediaId": guid, "project_timeline_duration": 3333334,
            "project_timeline_resolution": [3840, 2160], "project_timeline_framerate": [60, 1],
            "project_sample_rate": 44100, "project_editor_modify_version": "15.4.2.synthetic"}
    media = tmp_path / "source with spaces.mp4"
    media.write_bytes(b"fixture")
    clip = {"thisUId": "clip", "type": 1, "sourceUuid": "video-uuid", "streamId": 0,
            "tlBegin": 166667, "tlEnd": 500000, "inPoint": 1, "outPoint": 333334,
            "effectChainList": [{"name": "Basic", "effectList": [
                {"id": "video/effect/transform", "type": 3, "paramList": [{"name": "test"}]}]}],
            "postTransition": {"id": "transition-id", "tlBegin": 333333, "tlEnd": 500000}}
    audio = {"thisUId": "audio", "type": 2, "tlBegin": 10000, "tlEnd": 20000,
             "inPoint": 0, "outPoint": 10000, "effectChainList": []}
    child = {"timelineId": 8, "type": 8, "trackInfos": []}
    main = {"timelineId": 7, "type": 0, "frameRate": {"num": 60, "den": 1},
            "sampleRate": 44100, "trackInfos": [
                {"trackType": 1, "uuid": "video", "clipList": [clip, dict(clip, thisUId="nested", timelineId=8)]},
                {"trackType": 2, "uuid": "audio", "clipList": [audio]}]}
    doc = {"currentTimelineId": 7, "timelineInfos": [main, child], "resources": [
        {"sourceUuid": "video-uuid", "filename": media.as_uri(), "mediaLength": 1000000,
         "videoStreamCount": 1, "vidStreamInfo": [{"width": 3840, "height": 2160, "gpsLatitude": 123}]}]}
    path = tmp_path / "real-shaped.wfp"
    with ZipFile(path, "w") as archive:
        archive.writestr("ProjectFolder/project_info.json", json.dumps(info))
        archive.writestr(safe_timeline_member(guid), json.dumps(doc))
    plan = importer_for(path).inspect(path)
    inv = plan.inventory
    assert inv["current_timeline_id"] == 7
    assert [r["clip_count"] for r in inv["timelines"]] == [3, 0]
    assert inv["duration_clock"]["nearest_frame"] == 20
    assert inv["duration_clock"]["grid"] == "rounded_tick"
    assert inv["tracks"][0]["clips"][0]["clock"]["tlBegin"]["grid"] == "rounded_tick"
    assert inv["tracks"][1]["clips"][0]["clock"]["tlBegin"]["grid"] == "off_grid"
    assert inv["tracks"][1]["clips"][0]["timeline_sample_clock"]["tlBegin"]["frame_ratio"] == [441, 10]
    assert inv["effect_id_counts"] == {"video/effect/transform": 2}
    assert inv["transition_id_counts"] == {"transition-id": 2}
    assert inv["nested_references"][0]["child"] == 8
    assert inv["unresolved_nested_references"] == []
    assert inv["missing_resource_ids"] == []
    assert "gpsLatitude" not in inv["resources"]["video-uuid"]["vidStreamInfo"][0]
    blocked = importer_for(path).compile(path, {})
    assert blocked.project is None
    assert any("effect entries" in reason for reason in blocked.blockers)
    assert any("transition placements" in reason for reason in blocked.blockers)
    for unsafe in ("../bad", "{not-a-uuid}", "x/y", "x\\y", "..", "{01234567-89AB-4cde-8012-3456789ABCDE}/x"):
        with pytest.raises(ValueError, match="routing"):
            safe_timeline_member(unsafe)


def test_media_audit_requires_authorized_roots_and_reports_ambiguous_relocation(tmp_path):
    from framerudiments.project_importers.filmora_metadata import media_candidates

    a, b, outside = (tmp_path / name for name in ("a", "b", "outside"))
    for directory in (a, b, outside):
        directory.mkdir()
    (a / "clip name.mp4").write_bytes(b"first")
    (b / "clip name.mp4").write_bytes(b"second")
    (outside / "other.mp4").write_bytes(b"private")
    old = tmp_path / "old-project"
    inv = {"referenced_source_ids": ["a", "old", "other", "remote", "escape", "missing"], "resources": {
        "a": {"filename": (a / "clip name.mp4").as_uri()},
        "old": {"filename": (old / "clip name.mp4").as_uri()},
        "other": {"filename": (outside / "other.mp4").as_uri()},
        "remote": {"filename": "file://another-host/share/file.mp4"},
        "escape": {"filename": a.as_uri() + "/%2e%2e/outside/other.mp4"},
    }}
    report = media_candidates(inv, [a, b], [(old, a)])
    assert report["a"]["status"] == report["old"]["status"] == "candidate"
    assert report["old"]["candidate"] == str((a / "clip name.mp4").resolve())
    for uid in ("other", "remote", "escape", "missing"):
        assert report[uid]["status"] == "unresolved"
    assert media_candidates(inv, [a, b], [(old, a), (old, b)])["old"]["status"] == "ambiguous"
    with pytest.raises(ValueError, match="authorized"):
        media_candidates(inv, [a, b], [(old, outside)])


def test_reference_metadata_does_not_claim_decoded_parity():
    from framerudiments.project_importers.reference import audit_reference

    inv = {"fps": [60, 1], "resolution": [3840, 2160], "duration_ticks": 2836400000,
           "ticks_per_second": 10000000, "sample_rate": 44100}
    probe = {"streams": [
        {"codec_type": "video", "width": 3840, "height": 2160, "avg_frame_rate": "60/1",
         "time_base": "1/60", "duration_ts": "17018", "nb_frames": "17018"},
        {"codec_type": "audio", "sample_rate": "48000"}]}
    report = audit_reference(inv, probe)
    assert report["canvas_matches"] and report["average_fps_matches"]
    assert report["reference_declared_frame_count"] == 17018
    assert report["reference_duration_delta_seconds_ratio"] == [-1, 150]
    assert not report["audio_sample_rate_matches"]
    assert report["output_parity"] == "unverified"
    assert report["status"] == "metadata-only"
