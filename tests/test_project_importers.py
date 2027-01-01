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


def test_exact_clip_clock_preserves_off_grid_and_rate_curves():
    from fractions import Fraction
    from framerudiments.project_importers.filmora_metadata import speed_kind, unit_clip_clock
    from framerudiments.video_clip import ClipClock

    clock = ClipClock(10_000_000, 512200123, 552533456, 0, 40333333)
    assert clock.frame_interval(60) == (3074, 3316)
    assert clock.source_time(3073, 60) is None
    assert clock.source_time(3074, 60) == Fraction(3074, 60) - Fraction(512200123, 10000000)
    assert clock.source_time(3316, 60) is None
    clip = {"tlBegin": 512200123, "tlEnd": 552533456, "inPoint": 0, "outPoint": 40333333,
            "speed": {"reverse": False, "offset": 0.0, "offsetEnd": 4.0333333,
                      "speedParam": json.dumps({"Version": 3, "ParameterType": 0,
                          "keyframeSets": [{"_time": 0, "Interpolation": 6, "_value": 1},
                                           {"_time": 4, "Interpolation": 6, "_value": 1}]})}}
    assert speed_kind(clip) == "explicit_unit_candidate"
    assert unit_clip_clock(clip, 10_000_000) == clock
    clip["speed"]["reverse"] = True
    assert speed_kind(clip) == "reverse"
    with pytest.raises(ValueError, match="unit-speed"):
        unit_clip_clock(clip, 10_000_000)
    clip["speed"]["reverse"] = False
    clip["speed"]["offsetEnd"] = 3.5
    with pytest.raises(ValueError, match="offsets"):
        unit_clip_clock(clip, 10_000_000)
    curve = json.loads(clip["speed"]["speedParam"])
    curve["keyframeSets"][0]["_value"] = 0.97
    clip["speed"]["speedParam"] = json.dumps(curve)
    assert speed_kind(clip) == "retimed"


def test_native_trimmed_video_candidate_uses_actual_decoded_frames(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.video_adapters import VideoInput
    from framerudiments.project_importers import digest

    try:
        ffmpeg, ffprobe = binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe are required for native clip decoding")
    video = tmp_path / "source.mkv"
    rgb = b"".join(Image.new("RGB", (32, 32), color).tobytes()
                   for color in ("red", "green", "blue", "white"))
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "32x32", "-r", "25", "-i", "pipe:0", "-c:v", "ffv1",
                    "-threads", "1", str(video)], input=rgb, check=True, timeout=30)
    original, media = fixture(tmp_path)
    new = tmp_path / "video.wfp"
    with ZipFile(original) as src, ZipFile(new, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(
                    inPoint=400000, outPoint=1200000)
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    media["image"] = video
    plan = importer_for(new).compile(new, media)
    assert not plan.blockers
    assert plan.project["layers"][0]["type"] == "video-clip"
    assert plan.project["layers"][0]["source_in"] == 400000
    output = tmp_path / "native-video"
    assert publish(plan, output)["output_parity"] == "unverified"
    project = Project.load(output / "project.json")
    source = VideoInput.open(video, sha256=digest(video), ffprobe=ffprobe)
    # Disable the native surface cache to exercise the decoder's actual seek;
    # the adjacent-layer test below deliberately leaves caching enabled.
    compositor = Compositor(project, layer_cache=False)
    try:
        for n, index in ((0, 1), (1, 2), (0, 1)):
            actual = compositor.frame(n)[0].convert("RGB")
            with source.read(index, ffmpeg=ffmpeg) as expected:
                assert actual.tobytes() == expected.tobytes()
            assert compositor.frame_reports()["filmora-clip-0"]["source_frame"] == index
        project.verify_inputs()
        assert compositor.layers[0].reader.stats["launches"] == 2
    finally:
        compositor.close()
    assert not compositor.layers[0].reader.stats["active"]
    # Two adjacent clips share a pinned source but never retain two decoders
    # after crossing their half-open boundary, including native layer caching.
    config = plan.project.copy()
    base = plan.project["layers"][0]
    config["layers"] = [dict(base, id="first", timeline_start=0, timeline_end=400000,
                             source_in=0, source_out=400000),
                        dict(base, id="second", timeline_start=400000, timeline_end=800000,
                             source_in=400000, source_out=800000)]
    two = tmp_path / "two-clips.json"
    two.write_text(json.dumps(config), encoding="utf-8")
    compositor = Compositor(Project.load(two))
    try:
        compositor.frame(0)[0].close()
        assert compositor.layers[0].reader.stats["active"]
        compositor.frame(1)[0].close()
        assert not compositor.layers[0].reader.stats["active"]
        assert compositor.layers[1].reader.stats["active"]
        compositor.frame(0)[0].close()
        assert not compositor.layers[1].reader.stats["active"]
    finally:
        compositor.close()
    assert not any(layer.reader.stats["active"] for layer in compositor.layers)


def test_native_offgrid_video_keeps_exact_ticks(tmp_path):
    from framerudiments.project_importers.filmora import FilmoraImporter
    from framerudiments.video_clip import ClipClock

    original, media = fixture(tmp_path)
    # Metadata-only compile proves no float rounding or frame-grid snapping;
    # the native publisher is separately required to validate actual media.
    video = tmp_path / "source.mp4"
    video.write_bytes(b"placeholder not a valid video")
    media["image"] = video
    new = tmp_path / "offgrid.wfp"
    with ZipFile(original) as src, ZipFile(new, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(
                    tlBegin=200000, tlEnd=800000, inPoint=400000, outPoint=1000000)
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    plan = FilmoraImporter().compile(new, media)
    assert not plan.blockers
    layer = plan.project["layers"][0]
    assert layer["timeline_start"] == 200000 and layer["source_in"] == 400000
    assert ClipClock(10000000, 200000, 800000, 400000, 1000000).frame_interval(25) == (1, 2)
    # Invalid video bytes cannot be published as a playable native project.
    with pytest.raises((ValueError, OSError)):
        publish(plan, tmp_path / "must-not-exist")
    assert not (tmp_path / "must-not-exist").exists()


def test_filmora_neutral_multiclip_audio_materializes_pinned_native_mix(tmp_path):
    import struct
    from pathlib import Path
    from framerudiments.project import Project

    original, media = fixture(tmp_path)
    first, second, muted = tmp_path / "trim.wav", tmp_path / "next.wav", tmp_path / "mute.wav"
    for path, value, length in ((first, 100, 3840), (second, 200, 1920), (muted, 300, 3840)):
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 48000, length, "NONE", "not compressed"))
            wav.writeframes(struct.pack("<h", value) * length)
    media.update({"first": first, "second": second, "muted": muted})
    new = tmp_path / "mixed.wfp"
    with ZipFile(original) as src, ZipFile(new, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                document = json.loads(raw)
                timeline = document["timelineInfos"][0]
                audio_track = timeline["trackInfos"][1]
                seed = audio_track["clipList"][0]
                audio_track["clipList"] = [dict(seed, thisUId="trim", sourceUuid="first", streamId=0,
                                               tlBegin=0, tlEnd=400000, inPoint=400000, outPoint=800000),
                                          dict(seed, thisUId="next", sourceUuid="second", streamId=0,
                                               tlBegin=400000, tlEnd=800000, inPoint=0, outPoint=400000)]
                timeline["trackInfos"].append({"trackType": 2, "mute": True,
                                              "clipList": [dict(seed, thisUId="muted", sourceUuid="muted", streamId=0)]})
                raw = json.dumps(document)
            dst.writestr(name, raw)
    plan = importer_for(new).compile(new, media)
    assert not plan.blockers and plan.audio_mix is not None
    output = tmp_path / "mixed-native"
    receipt = publish(plan, output)
    assert receipt["audio_mix_preparation"] and receipt["output_parity"] == "unverified"
    project = Project.load(output / "project.json")
    assert project.audio_mix_ref and project.frame_count == 2
    assert project.audio_ref["path"].endswith("audio-mix.wav")
    originals = {first.resolve(), second.resolve(), muted.resolve()}
    assert originals.issubset({Path(row["path"]).resolve() for row in project.provenance_inputs})
    assert not originals.intersection({Path(row["path"]).resolve() for row in project.inputs})
    with wave.open(project.audio_ref["path"], "rb") as wav:
        assert wav.getnframes() == 3840 and wav.getsampwidth() == 4
        combined = struct.unpack("<3840i", wav.readframes(3840))
        assert combined == (100 << 16,) * 1920 + (200 << 16,) * 1920
    project.verify_inputs()
    from framerudiments.work_cache import stage_project_inputs
    cache = stage_project_inputs(project, tmp_path / "runtime-cache")
    assert not originals.intersection({Path(row["source_path"]).resolve() for row in cache["entries"]})
    assert project.summary()["provenance_inputs"]
    first.write_bytes(first.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="changed"):
        project.verify_inputs()


@pytest.mark.parametrize("fit,expected", [("contain", (0, 8, 32, 24)), ("cover", (0, 0, 32, 32)),
                                         ("stretch", (0, 0, 32, 32))])
def test_native_video_fit_uses_explicit_geometry_and_actual_bounds(tmp_path, fit, expected):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    try:
        ffmpeg, _ = binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe are required for native clip decoding")
    video = tmp_path / "wide.mkv"
    rgb = Image.new("RGB", (32, 16), "red").tobytes() * 3
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "32x16", "-r", "25", "-i", "pipe:0", "-c:v", "ffv1",
                    "-threads", "1", str(video)], input=rgb, check=True, timeout=30)
    original, media = fixture(tmp_path)
    media["image"] = video
    plan = importer_for(original).compile(original, media)
    assert not plan.blockers
    plan.project["layers"][0]["geometry"] = {"fit": fit}
    out = tmp_path / "fit"
    publish(plan, out)
    comp = Compositor(Project.load(out / "project.json"), layer_cache=False)
    try:
        image = comp.frame(0)[0]
        report = comp.frame_reports()["filmora-clip-0"]
        assert report["visible_bounds"] == expected
        assert image.getpixel((16, 16))[:3] == (255, 0, 0)
        assert image.getpixel((0, 0))[:3] == ((0, 0, 0) if fit == "contain" else (255, 0, 0))
        image.close()
        comp.frame(0)[0].close()
        assert comp.layers[0].reader.stats["launches"] == 1
    finally:
        comp.close()


def test_native_geometry_static_transform_and_safe_clipping():
    from framerudiments.video_clip import VideoPlacement, fit_scales
    from fractions import Fraction
    from framerudiments.effects import transformed_bounds

    with pytest.raises(ValueError, match="full-canvas"):
        fit_scales((32, 16), (32, 32), "exact")
    assert fit_scales((1280, 720), (3840, 2160), "contain") == (Fraction(3), Fraction(3))
    with Image.new("RGBA", (8, 8), (255, 0, 0, 255)) as image:
        placement = VideoPlacement.from_spec({"fit": "exact", "offset": [1, -1], "opacity": .5}, (8, 8), (8, 8))
        tile, origin = placement.sample(image, (8, 8))
        assert transformed_bounds(tile, *origin) == (1, 0, 8, 7)
        assert tile.getpixel((2, 2)) == (255, 0, 0, 128)
        tile.close()
        placement = VideoPlacement.from_spec({"fit": "exact", "scale": [1024, 1024]}, (8, 8), (8, 8))
        tile, origin = placement.sample(image, (8, 8))
        assert tile.size == (8, 8) and origin == (0, 0)
        tile.close()
        placement = VideoPlacement.from_spec({"fit": "exact", "offset": [999, 999]}, (8, 8), (8, 8))
        assert placement.sample(image, (8, 8)) is None
    with pytest.raises(ValueError, match="Invalid bounded"):
        VideoPlacement.from_spec({"fit": "exact", "scale": [0, 1]}, (8, 8), (8, 8))
    with pytest.raises(ValueError, match="Unknown video geometry fields"):
        VideoPlacement.from_spec({"fit": "exact", "mystery": 1}, (8, 8), (8, 8))


def test_geometry_audit_preserves_observed_tokens_without_mapping():
    from framerudiments.project_importers.filmora_metadata import geometry_evidence

    key = {"_time": 0.0166667, "Interpolation": 1, "_value": 72.5, "_rightDerivative": 44.5}
    clip = {"pipBuf": json.dumps({"Algorithm": "Bilinear", "BlendMode": "Darken",
                                "Opacity": 100, "OpacityKeyFrame": ""}),
            "effectChainList": [{"effectList": [{"id": "video/effect/transform",
                "paramList": [{"name": "Scale_x", "fxParam": {"unValue": 72.5}}],
                "paramMapList": [{"name": "Scale_x", "keyFrame": {"parameter": json.dumps({
                    "Version": 3, "ParameterType": 0, "keyframeSets": [key]})}}]}]}]}
    audit = geometry_evidence(clip, (1280, 720), (3840, 2160), {"sample_aspect_ratio": "1:1"})
    assert audit["native_fit_candidates"]["contain"] == ["3", "3"]
    assert audit["pip"]["BlendMode"] == "Darken"
    assert audit["transforms"][0]["curves"][0]["keys"] == [key]
    assert audit["status"] == "raw-observation-not-qualified-editor-render-mapping"


def test_neutral_same_aspect_fit_candidate_is_bound_to_declared_source_size(tmp_path):
    original, media = fixture(tmp_path)
    media["image"] = tmp_path / "placeholder.mp4"
    media["image"].write_bytes(b"placeholder; publish must check real decoded geometry")
    new = tmp_path / "scaled.wfp"
    with ZipFile(original) as src, ZipFile(new, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["resources"] = [{"sourceUuid": "image", "vidStreamInfo": [
                    {"vidStreamId": 0, "width": 16, "height": 16}]}]
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    plan = importer_for(new).compile(new, media)
    assert not plan.blockers
    assert plan.project["layers"][0]["geometry"] == {"fit": "contain", "expected_source_size": [16, 16]}
    from framerudiments.video_clip import VideoPlacement
    with pytest.raises(ValueError, match="declared import evidence"):
        VideoPlacement.from_spec(plan.project["layers"][0]["geometry"], (32, 32), (32, 32))


def test_exact_video_curve_hermite_and_original_clock():
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.keyframes import ExactEnvelope, exact_rational
    from framerudiments.video_clip import VideoGeometryAnimation, VideoPlacement, ClipClock

    spec = {"keys": [{"time": "1/60", "value": "3/4", "ease": "hermite", "out_tangent": "1/2"},
                     {"time": "61/60", "value": "5/4", "in_tangent": "1/2"}]}
    curve = ExactEnvelope.from_spec(spec, minimum=0, maximum=2)
    assert curve.sample(Fraction(31, 60)) == 1
    assert curve.sample(Fraction(0)) == Fraction(3, 4)
    assert curve.sample(Fraction(2)) == Fraction(5, 4)
    assert curve.document()["keys"][0]["time"] == "1/60"
    assert exact_rational(1e-7, "beat") == Fraction(1, 10**7)
    animation = VideoGeometryAnimation.from_spec({"clock": "clip", "channels": {"scale_x": spec}})
    clock = ClipClock(10_000_000, 23, 20_000_023, 500, 20_000_500)
    media_time = clock.source_begin + Fraction(31, 60)
    ctx = SimpleNamespace(beat=2.5)
    assert animation.sample_time(clock, media_time, ctx) == Fraction(31, 60)
    for basis, expected in (("source", media_time), ("timeline", clock.begin + Fraction(31, 60)),
                            ("beat", Fraction(5, 2))):
        other = VideoGeometryAnimation.from_spec({"clock": basis, "channels": {"scale_x": spec}})
        assert other.sample_time(clock, media_time, ctx) == expected
    base = VideoPlacement.from_spec({"fit": "exact", "scale": [2, 3]}, (16, 16), (16, 16))
    assert animation.sample(base, Fraction(31, 60)).scale == (1, 3)


def test_exact_curve_rejects_unsafe_or_ambiguous_segments():
    from framerudiments.keyframes import ExactEnvelope, exact_rational

    for spec in (
        {"keys": [{"time": 0, "value": 0, "ease": "hermite"}, {"time": 1, "value": 1}]},
        {"keys": [{"time": 0, "value": 0, "ease": "hermite", "out_tangent": -3},
                  {"time": 1, "value": 1, "in_tangent": 0}]},
        {"keys": [{"time": 0, "value": 0, "out_tangent": 1}, {"time": 1, "value": 1}]},
        {"keys": [{"time": 0, "value": 0}, {"time": 0, "value": 1}]},
    ):
        with pytest.raises(ValueError):
            ExactEnvelope.from_spec(spec, minimum=0, maximum=1)
    with pytest.raises(ValueError):
        exact_rational("1e500000000", "time")


def test_video_animation_changes_geometry_on_repeated_source_frame(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers import pin

    try:
        ffmpeg, _ = binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe are required for native clip decoding")
    video = tmp_path / "slow.mkv"
    rgb = Image.new("RGB", (32, 32), "red").tobytes() * 3
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "32x32", "-r", "5", "-i", "pipe:0", "-c:v", "ffv1",
                    "-threads", "1", str(video)], input=rgb, check=True, timeout=30)
    original, media = fixture(tmp_path)
    plan = importer_for(original).compile(original, media)
    plan.project["layers"] = [{"id": "animated", "type": "video-clip", "asset": pin(video),
                               "ticks_per_second": 10_000_000, "timeline_start": 0, "timeline_end": 800000,
                               "source_in": 0, "source_out": 800000,
                               "geometry": {"fit": "exact", "animation": {"clock": "clip", "channels": {
                                   "offset_x": {"keys": [{"time": "0", "value": 0}, {"time": "1/25", "value": 8}]}}}}}]
    output = tmp_path / "animated"
    publish(plan, output)
    for cache in (False, None):
        comp = Compositor(Project.load(output / "project.json"), layer_cache=cache)
        try:
            for index, expected in ((0, (0, 0, 32, 32)), (1, (8, 0, 32, 32)), (0, (0, 0, 32, 32))):
                image = comp.frame(index)[0]
                assert image.getpixel((0, 0))[:3] == ((0, 0, 0) if index else (255, 0, 0))
                image.close()
                report = comp.frame_reports()["animated"]
                assert report["source_frame"] == 0 and tuple(report["visible_bounds"]) == expected
                assert report["animation_time"] == ("1/25" if index else "0")
            assert comp.layers[0].reader.stats["launches"] == 1
        finally:
            comp.close()


def test_audit_retains_decimal_keyframe_tokens():
    from framerudiments.project_importers.filmora_metadata import geometry_evidence

    parameter = '{"Version":3,"keyframeSets":[{"_time":0.01666670,"_value":72.51000214,"_rightDerivative":44.35774592}]}'
    clip = {"effectChainList": [{"effectList": [{"id": "video/effect/transform", "paramMapList": [
        {"name": "Scale_x", "keyFrame": {"parameter": parameter}}]}]}]}
    audit = geometry_evidence(clip, (1280, 720), (3840, 2160), {})
    curve = audit["transforms"][0]["curves"][0]
    assert curve["exact_numeric_keys"] == [
        {"_time": "0.01666670", "_value": "72.51000214", "_rightDerivative": "44.35774592"}]


@pytest.mark.parametrize("blend,expected", [
    ("Darken", "darken"), ("Linear Dodge", "linear_dodge"), ("Normal", "normal"),
    ("Color Burn", "color_burn"), (0, None), ("Not A Blend", None)])
def test_named_static_filmora_pip_candidate(tmp_path, blend, expected):
    original, media = fixture(tmp_path)
    media["image"] = tmp_path / "placeholder.mp4"
    media["image"].write_bytes(b"placeholder; native publish will verify")
    new = tmp_path / "blend.wfp"
    pip = json.dumps({"Algorithm": "Bilinear", "BlendMode": blend, "BlenderName": "video/blender/simple-pip",
                      "Enable": True, "Opacity": 50, "OpacityKeyFrame": ""})
    with ZipFile(original) as src, ZipFile(new, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(pipBuf=pip, pipBufSize=len(pip))
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    plan = importer_for(new).compile(new, media)
    if expected is None:
        assert plan.project is None and "Unqualified numeric or unknown PIP blend token" in plan.blockers[0]
    else:
        assert not plan.blockers
        assert plan.project["layers"][0]["blend_mode"] == expected
        assert plan.project["layers"][0]["geometry"]["opacity"] == .5


def test_pip_animated_unknown_and_malformed_payloads_block():
    from framerudiments.project_importers.filmora_metadata import native_pip_candidate

    base = {"Algorithm": "Bilinear", "BlendMode": "Darken", "BlenderName": "video/blender/simple-pip",
            "Enable": True, "Opacity": 100}
    for data in (dict(base, OpacityKeyFrame="keys"), dict(base, Mystery=True),
                 dict(base, Algorithm="Unknown"), dict(base, Enable=False)):
        with pytest.raises(ValueError, match="Unmapped PIP"):
            native_pip_candidate({"pipBuf": json.dumps(data)})
    payload = json.dumps(base)
    assert native_pip_candidate({"pipBuf": payload, "pipBufSize": len(payload) + 1}) == {
        "blend_mode": "darken", "opacity": 1}
    with pytest.raises(ValueError, match="buffer size"):
        native_pip_candidate({"pipBuf": payload, "pipBufSize": len(payload) + 2})


def test_empty_muted_paired_audio_track_zero_userdata():
    from framerudiments.project_importers.filmora_project import track_candidate

    bus = "11111111-2222-4333-8444-555555555555"
    track = {"busUuids": [bus], "mute": True, "trackTag": 10, "trackType": 2,
             "userData": [{"data": "AAAAAAAAAAA=", "key": 19, "size": 8},
                          {"data": "CwAAAA==", "key": 20, "size": 4}],
             "uuid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "clipList": []}
    assert track_candidate(track, 10, bus, paired_visual=True)["mute"] is True
    for changed in (dict(track, mute=False), dict(track, clipList=[{}]),
                    dict(track, userData=[dict(track["userData"][0], data="AQAAAAAAAAA="),
                                          track["userData"][1]])):
        with pytest.raises(ValueError, match="Unmapped track userdata keys"):
            track_candidate(changed, 10, bus, paired_visual=True)
    with pytest.raises(ValueError, match="Unmapped track userdata keys"):
        track_candidate(track, 10, bus)


def test_pip_exact_empty_v3_opacity_container():
    from framerudiments.project_importers.filmora_metadata import native_pip_candidate

    base = {"Algorithm": "Bilinear", "BlendMode": "Linear Dodge", "BlenderName": "video/blender/simple-pip",
            "Enable": True, "Opacity": 97}
    empty = {"Version": 3, "ParameterType": 0, "keyframeSets": [],
             "MD5": "d41d8cd98f00b204e9800998ecf8427e"}
    def candidate(keys):
        payload = json.dumps(dict(base, OpacityKeyFrame=json.dumps(keys)))
        return native_pip_candidate({"pipBuf": payload, "pipBufSize": len(payload)+1})
    assert candidate(empty) == {"blend_mode": "linear_dodge", "opacity": .97}
    for invalid in (dict(empty, Version=3.0), dict(empty, ParameterType=False),
                    dict(empty, keyframeSets=[{}]), dict(empty, MD5="bad"),
                    dict(empty, unknown=True), dict(empty, keyframeSets=None)):
        with pytest.raises(ValueError, match="Unmapped PIP"):
            candidate(invalid)


def test_native_video_source_key_blend_and_animation(tmp_path, monkeypatch):
    import subprocess
    import framerudiments.effect_graph as module
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers import pin

    try:
        ffmpeg, _ = binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe are required for native clip decoding")
    video = tmp_path / "key.mkv"
    image = Image.new("RGB", (32, 32), (0, 255, 0))
    image.paste((255, 0, 0), (16, 0, 32, 32))
    rgb = image.tobytes() * 3
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "32x32", "-r", "5", "-i", "pipe:0", "-c:v", "ffv1",
                    "-threads", "1", str(video)], input=rgb, check=True, timeout=30)
    original, media = fixture(tmp_path)
    Image.new("RGB", (32, 32), (100, 200, 150)).save(media["image"])
    plan = importer_for(original).compile(original, media)
    plan.project["layers"].append({"id": "keyed", "type": "video-clip", "asset": pin(video),
        "ticks_per_second": 10_000_000, "timeline_start": 0, "timeline_end": 800000,
        "source_in": 0, "source_out": 800000, "blend_mode": "darken",
        "chroma_key": {"key_color": "#00ff00", "tolerance": 0, "softness": 0},
        "geometry": {"fit": "exact", "opacity": .5, "animation": {"clock": "clip", "channels": {
            "offset_x": {"keys": [{"time": 0, "value": 0}, {"time": "1/25", "value": 2}]}}}}})
    out = tmp_path / "blend-native"
    publish(plan, out)
    original_key = module.chroma_key
    calls = []
    def counted(image, config, **kwargs):
        calls.append(image.size)
        return original_key(image, config, **kwargs)
    monkeypatch.setattr(module, "chroma_key", counted)
    for cache in (False, None):
        calls.clear()
        comp = Compositor(Project.load(out / "project.json"), layer_cache=cache)
        try:
            for n in (0, 1, 0):
                with comp.frame(n)[0] as actual:
                    assert actual.getpixel((4, 16))[:3] == (100, 200, 150)
                    assert actual.getpixel((24, 16))[:3] == (100, 100, 75)
                    assert actual.getpixel((17, 16))[:3] == ((100, 200, 150) if n else (100, 100, 75))
                report = comp.frame_reports()["keyed"]
                assert report["source_frame"] == 0 and report["blend_mode"] == "darken"
            assert comp.layers[1].reader.stats["launches"] == 1
            assert calls == [(32, 32)]
        finally:
            layer = comp.layers[1]
            comp.close()
            assert layer._keyed_image is None


def test_source_key_rejects_unknown_and_nonopaque_keys():
    from framerudiments.video_clip import validate_source_key

    for spec in ({"key_colors": None, "tolerance": 0, "softness": 0},
                 {"key_color": "#00ff0080", "tolerance": 0, "softness": 0},
                 {"key_color": "#00ff00", "tolerance": 0},
                 {"key_color": "#00ff00", "tolerance": 0, "softness": 0, "magic": True}):
        with pytest.raises(ValueError):
            validate_source_key(spec, (32, 32))
    with pytest.raises(ValueError, match="bounded source raster"):
        validate_source_key({"key_color": "#00ff00", "tolerance": 0, "softness": 0}, (8192, 8192))


def test_visual_overlap_diagnostics_do_not_assume_layer_order():
    from framerudiments.project_importers.filmora_metadata import visual_overlap_counts

    assert visual_overlap_counts([(0, 0, 4), (1, 1, 3), (2, 1, 4), (4, 0, 5)]) == {
        "clips": 4, "any_overlap": 2, "same_track": 1, "different_track": 2}


def layered_fixture(tmp_path, *, within_track=False):
    original, media = fixture(tmp_path)
    blue = tmp_path / "blue.png"
    Image.new("RGB", (32, 32), "blue").save(blue)
    media["blue"] = blue
    project = tmp_path / "layered.wfp"
    with ZipFile(original) as src, ZipFile(project, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                tracks = doc["timelineInfos"][0]["trackInfos"]
                seed = tracks[0]["clipList"][0]
                overlay = dict(seed, thisUId="blue", sourceUuid="blue", tlBegin=400000,
                               tlEnd=800000, inPoint=0, outPoint=400000)
                if within_track:
                    tracks[0]["clipList"].append(overlay)
                else:
                    tracks.append({"trackType": 1, "clipList": [overlay]})
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    return project, media


@pytest.mark.parametrize("order,expected", [("file-forward", (0, 0, 255)), ("file-reverse", (255, 0, 0)),
                                           ([0, 2], (0, 0, 255)), ([2, 0], (255, 0, 0))])
def test_explicit_native_track_stacking(tmp_path, order, expected):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    source, media = layered_fixture(tmp_path)
    adapter = importer_for(source)
    blocked = adapter.compile(source, media)
    assert blocked.project is None and "explicit bottom-to-top" in blocked.blockers[0]
    plan = adapter.compile(source, media, visual_track_order=order)
    assert not plan.blockers
    output = tmp_path / "stacked"
    receipt = publish(plan, output)
    provenance = receipt["inventory"]["composition_candidate"]
    assert provenance["track_order_bottom_to_top"] == ([0, 2] if expected == (0, 0, 255) else [2, 0])
    assert [r["track_index"] for r in provenance["layer_sources"]] == provenance["track_order_bottom_to_top"]
    assert receipt["output_parity"] == "unverified"
    comp = Compositor(Project.load(output / "project.json"))
    try:
        for n, color in ((0, (255, 0, 0)), (1, expected), (0, (255, 0, 0))):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16, 16))[:3] == color
    finally:
        comp.close()


def test_explicit_order_does_not_waive_same_track_overlap_or_missing_tracks(tmp_path):
    source, media = layered_fixture(tmp_path)
    adapter = importer_for(source)
    for order in ([0], [2, 2], [0, 1, 2], [0, 2, 999], "unknown"):
        assert adapter.compile(source, media, visual_track_order=order).project is None
    source, media = layered_fixture(tmp_path, within_track=True)
    plan = adapter.compile(source, media, visual_track_order="file-reverse")
    assert plan.project is None and "Within-track overlapping" in plan.blockers[0]


def test_stack_audit_cli_half_open_exact_frame_selection(tmp_path, capsys):
    from framerudiments.project_importers.__main__ import main

    source, _ = layered_fixture(tmp_path)
    assert main(["audit-stack", str(source), "--timeline-id", "1", "--frame", "1"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["time"] == "1/25" and report["tick_ratio"] == "400000"
    assert report["bottom_to_top_hypotheses"] == {"file-forward": [0, 2], "file-reverse": [2, 0]}
    assert not report["same_track_conflict"] and report["output_parity"] == "unverified"
    assert [r["raw_unit_source_time"] for r in report["active_visual_clips"]] == ["1/25", "0"]
    adapter = importer_for(source)
    assert len(adapter.audit_stack(source, 1, 0)["active_visual_clips"]) == 1
    assert not adapter.audit_stack(source, 1, 2)["active_visual_clips"]
    assert adapter.inspect(source).inventory["timelines"][0]["visual_track_file_order"] == [0, 2]


def test_track_order_convert_cli_and_stable_media_pin(tmp_path, capsys, monkeypatch):
    import framerudiments.project_importers.filmora as module
    from framerudiments.project_importers.__main__ import main

    source, media = layered_fixture(tmp_path)
    # Reuse a source UUID at two nonoverlapping instants on another track.
    # Each UUID is hashed once per compile, not once per timeline occurrence.
    reused = tmp_path / "reused.wfp"
    with ZipFile(source) as src, ZipFile(reused, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                clips = doc["timelineInfos"][0]["trackInfos"][2]["clipList"]
                clips.insert(0, dict(clips[0], thisUId="blue-earlier", tlBegin=0, tlEnd=400000))
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    original_pin = module.pin
    pins = []
    def counted(path):
        pins.append(path)
        return original_pin(path)
    monkeypatch.setattr(module, "pin", counted)
    media_map = tmp_path / "map.json"
    media_map.write_text(json.dumps({k: str(v) for k, v in media.items()}), encoding="utf-8")
    output = tmp_path / "cli-native"
    assert main(["convert", str(reused), "--media-map", str(media_map), "--output", str(output),
                 "--visual-track-order", "file-reverse"]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["inventory"]["composition_candidate"]["track_order_bottom_to_top"] == [2, 0]
    assert len(pins) == len(media) == 3


def still_fixture(tmp_path, *, declared=True):
    original, media = fixture(tmp_path)
    Image.new("RGBA", (16, 8), (255, 0, 0, 128)).save(media["image"])
    source = tmp_path / "virtual-still.wfp"
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                clip = doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]
                clip.update(tlBegin=200000, tlEnd=600000, inPoint=36000000000, outPoint=36000400000,
                            picSequence=False)
                if declared:
                    doc["resources"] = [{"sourceUuid": "image", "streamType": 5, "mediaLength": 0,
                                         "videoStreamCount": 1, "audioStreamCount": 0,
                                         "vidStreamInfo": [{"vidStreamId": 0, "width": 16, "height": 8,
                                                            "totalFrames": 0, "streamLength": 0, "rotation": 0}]}]
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    return source, media


@pytest.mark.parametrize("fit,edge,center", [
    ("contain-transparent", (0, 255, 0), (64, 191, 0)),
    ("contain-black", (0, 127, 0), (64, 127, 0)),
])
def test_exact_clock_native_still_alpha_letterbox_and_virtual_trim(tmp_path, fit, edge, center):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    source, media = still_fixture(tmp_path)
    adapter = importer_for(source)
    assert adapter.compile(source, media).project is None
    plan = adapter.compile(source, media, still_fit=fit)
    assert not plan.blockers
    assert plan.project["layers"][0]["type"] == "image-clip"
    assert plan.project["layers"][0]["source_in"] == 36000000000
    plan.project["background"] = {"colour": "#00ff00"}
    plan.project["layers"][0]["geometry"]["opacity"] = .5
    output = tmp_path / "native-still"
    publish(plan, output)
    for cache in (False, None):
        comp = Compositor(Project.load(output / "project.json"), layer_cache=cache)
        layer = comp.layers[0]
        assert layer._source is None
        try:
            with comp.frame(0)[0] as image:
                assert image.getpixel((16, 16))[:3] == (0, 255, 0)
            with comp.frame(1)[0] as image:
                assert image.getpixel((0, 0))[:3] == edge
                assert image.getpixel((16, 16))[:3] == center
            report = comp.frame_reports()["filmora-clip-0"]
            assert report["source_time"] == "180001/50" and report["source_frame"] == 0
            with comp.frame(0)[0] as image:
                assert image.getpixel((16, 16))[:3] == (0, 255, 0)
            assert layer._source is None and layer._tile is None
        finally:
            comp.close()


def test_still_audit_and_undeclared_virtual_trim(tmp_path, capsys):
    from framerudiments.project_importers.__main__ import main

    source, media = still_fixture(tmp_path)
    assert main(["audit-still", str(source), "--timeline-id", "1", "--track-index", "0",
                 "--clip-index", "0", "--media", str(media["image"])]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["virtual_still_clock"] and report["source_mode"] == "RGBA"
    assert report["output_frame_interval"] == [1, 2]
    assert report["clock_ticks"] == [200000, 600000, 36000000000, 36000400000]
    source, media = still_fixture(tmp_path, declared=False)
    plan = importer_for(source).compile(source, media, still_fit="contain-black")
    assert plan.project is None and "declared constant-still" in plan.blockers[0]


def test_still_cli_explicit_fit_and_named_static_pip(tmp_path, capsys):
    from framerudiments.project_importers.__main__ import main

    original, media = still_fixture(tmp_path)
    source = tmp_path / "still-pip.wfp"
    pip = json.dumps({"Algorithm": "Bilinear", "BlendMode": "Darken", "BlenderName": "video/blender/simple-pip",
                      "Enable": True, "Opacity": 75, "OpacityKeyFrame": json.dumps({
                          "Version": 3, "ParameterType": 0, "keyframeSets": [],
                          "MD5": "d41d8cd98f00b204e9800998ecf8427e"})})
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(pipBuf=pip, pipBufSize=len(pip)+1)
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    media_map = tmp_path / "map.json"
    media_map.write_text(json.dumps({k: str(v) for k, v in media.items()}), encoding="utf-8")
    output = tmp_path / "cli-still"
    assert main(["convert", str(source), "--media-map", str(media_map), "--output", str(output),
                 "--still-fit", "contain-black"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["inventory"]["still_fit_candidate"] == "contain-black"
    layer = json.loads((output / "project.json").read_text())["layers"][0]
    assert layer["canvas_fill"] == "#000000" and layer["blend_mode"] == "darken"
    assert layer["geometry"]["opacity"] == .75


def test_explicit_still_source_alpha_interpretation(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    source, media = still_fixture(tmp_path)
    plan = importer_for(source).compile(source, media, still_fit="contain-black")
    plan.project["layers"][0]["source_alpha"] = "opaque_rgb"
    out = tmp_path / "opaque"
    publish(plan, out)
    comp = Compositor(Project.load(out / "project.json"))
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((16, 16))[:3] == (255, 0, 0)
            assert image.getpixel((0, 0))[:3] == (0, 0, 0)
        assert comp.frame_reports()["filmora-clip-0"]["source_alpha"] == "opaque_rgb"
    finally:
        comp.close()


def default_basic_clip_fields(timeline_id=1):
    import base64

    guid = "12345678-1234-1234-1234-123456789abc"
    brace = ("{" + guid + "}").encode()
    padded = brace + b"\0" * 26
    def entry(key, data):
        return {"key": key, "size": len(data), "data": base64.b64encode(data).decode()}
    def effect(name, data, **params):
        return {"display": name, "id": "video/effect/" + name, "type": 3,
                "placeholder": False, "placeholderStatus": 0, "thisUId": guid, "userData": data, **params}
    crop = effect("crop-pan-zoom", [entry(3, padded), entry(7, b"\x01"), entry(130, b"{}")])
    transform = effect("transform", [entry(3, padded), entry(7, b"\x01"), entry(15005, b"1.0"),
                                     entry(36878, b"1\0")], paramList=[
        {"name": "dwValue", "fxParam": {"paramType": 5, "unValue": 1186339}},
        {"name": "EnableTransform", "fxParam": {"paramType": 5, "unValue": 1}}])
    def ai(names, enabled=False):
        return json.dumps({"effectList": [{"id": "video/effect/"+name, "enable": enabled,
                            "paramList": [{"name": "OriginPath", "fxParam": {
                                "paramType": 6, "unValue": "/not-accessed", "valid": True}}],
                            "userData": []} for name in names]}).encode()
    return {
        "effectChainList": [{"name": "Basic", "effectList": [crop, transform]},
                            {"name": "Effect", "effectList": []}, {"name": "_wes_hold_effectchain_", "effectList": []}],
        "placeholder": False, "placeholderStatus": 0, "backgroundFillBluredness": 20,
        "image_denoise": {"cache_mode": 0, "sigma": 20.0, "status": 0, "version": 1.0},
        "stabilization": {"cache_mode": 0, "smooth": 5.0, "status": 0, "version": 1.0},
        "stabilizeAnalysisData": None, "video_cloud_algorithm": {"info": [{"type": "video"}], "version": 1},
        "userData": [entry(1, (4).to_bytes(4, "little")), entry(2, b"\0"*4), entry(3, padded),
                     entry(6, timeline_id.to_bytes(4, "little")), entry(10, brace), entry(50, b"Example"),
                     entry(73, ai(["ai_image_stylizer"])),
                     entry(74, ai(["ai_image_video_stylizer", "ai_template_generate"])),
                     entry(102, b"\0"*4), entry(103, (3).to_bytes(4, "little"))],
    }


def test_observed_exact_basic_defaults_and_guarded_numeric_zero(tmp_path):
    original, media = fixture(tmp_path)
    source = tmp_path / "basic.wfp"
    pip = json.dumps({"Algorithm": "Bilinear", "BlendMode": 0, "BlenderName": "video/blender/simple-pip",
                      "Enable": True, "Opacity": 100})
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                clip = doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]
                clip.update(default_basic_clip_fields(), pipBuf=pip, pipBufSize=len(pip)+1)
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    adapter = importer_for(source)
    plan = adapter.compile(source, media)
    assert plan.project is None and "Unqualified numeric" in plan.blockers[0]
    plan = adapter.compile(source, media, numeric_zero_normal=True)
    assert not plan.blockers
    detail = plan.inventory["composition_candidate"]["layer_sources"][0]["visual_profile"]
    assert detail["basic_effects"]["profile"] == "observed-explicit-basic-default-candidate"
    assert detail["metadata"]["profile"] == "observed-default-visual-metadata-candidate"
    assert plan.inventory["observed_visual_profile_counts"]["both:candidate"] == 1
    assert plan.inventory["pip_candidate_counts"]["explicit_zero_normal_candidate"] == 1
    assert plan.inventory["numeric_zero_normal_candidate"] is True
    output = tmp_path / "basic-native"
    receipt = publish(plan, output)
    assert receipt["output_parity"] == "unverified"
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    comp = Compositor(Project.load(output / "project.json"))
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((16, 16))[:3] == (255, 0, 0)
    finally:
        comp.close()


def test_basic_effect_active_parameters_and_unknown_userdata_rejected():
    from copy import deepcopy
    from framerudiments.project_importers.filmora_basic import default_basic_candidate

    clean = default_basic_clip_fields()
    assert default_basic_candidate(clean)["effect_ids"] == ["video/effect/crop-pan-zoom", "video/effect/transform"]
    for variant in ("transform_value", "crop_param", "other_effect", "opaque_bytes", "unknown_effect_field"):
        clip = deepcopy(clean)
        crop, transform = clip["effectChainList"][0]["effectList"]
        if variant == "transform_value":
            transform["paramList"][0]["fxParam"]["unValue"] = 1186340
        elif variant == "crop_param":
            crop["paramList"] = [{"name": "Crop", "fxParam": {"paramType": 3, "unValue": .5}}]
        elif variant == "other_effect":
            clip["effectChainList"][1]["effectList"] = [{"id": "Unknown"}]
        elif variant == "opaque_bytes":
            crop["userData"][2]["data"] = "W10="  # [] rather than the observed empty object
        else:
            crop["unknown"] = True
        with pytest.raises(ValueError):
            default_basic_candidate(clip)


def test_visual_metadata_does_not_ignore_active_or_unknown_payloads():
    from copy import deepcopy
    import base64
    from framerudiments.project_importers.filmora_basic import visual_metadata_candidate

    clean = default_basic_clip_fields()
    assert visual_metadata_candidate(clean, 1)["profile"] == "observed-default-visual-metadata-candidate"
    for variant in ("denoise_enabled", "timeline_mismatch", "ai_enabled", "unknown_userdata", "wrong_size"):
        clip = deepcopy(clean)
        timeline_id = 1
        if variant == "denoise_enabled":
            clip["image_denoise"]["status"] = 1
        elif variant == "timeline_mismatch":
            timeline_id = 2
        elif variant == "ai_enabled":
            item = next(x for x in clip["userData"] if x["key"] == 73)
            payload = json.loads(base64.b64decode(item["data"]))
            payload["effectList"][0]["enable"] = True
            raw = json.dumps(payload).encode()
            item.update(data=base64.b64encode(raw).decode(), size=len(raw))
        elif variant == "unknown_userdata":
            clip["userData"].append({"key": 9999, "size": 0, "data": ""})
        else:
            clip["userData"][0]["size"] = 7
        with pytest.raises(ValueError):
            visual_metadata_candidate(clip, timeline_id)


def observed_project_fixture(tmp_path, variant=None):
    import base64
    original, media = fixture(tmp_path)
    guid = "12345678-1234-1234-1234-123456789abc"
    brace = ("{" + guid + "}").encode()
    pad = brace + b"\0" * 26
    def u(key, data):
        return {"key": key, "size": len(data), "data": base64.b64encode(data).decode()}
    def n(key, value):
        return u(key, value.to_bytes(4, "little"))
    tab = json.dumps([{"index": 0, "isActive": True, "pageIndex": 1, "timelineId": brace.decode()}]).encode()
    envelope = {"parameter": json.dumps({"Version": 3, "ParameterType": 0, "keyframeSets": [],
                                         "MD5": "d41d8cd98f00b204e9800998ecf8427e"})}
    effects = []
    for name in ("clip_volume", "change_channel", "volume", "ducking", "fade", "equalizer"):
        e = {"id": "audio/effect/"+name, "display": name, "type": 3, "thisUId": guid,
             "placeholder": False, "placeholderStatus": 0, "userData": [u(3, pad), u(7, b"\x01")]}
        if name == "ducking":
            e["enable"] = variant == "ducking"
        effects.append(e)
    if variant == "neutral-subset":
        effects.pop()  # Observed audio default chain without an equalizer.
    if variant in ("authored-audio","unknown-audio-param","mixed-layout"):
        effects[2]["paramList"]=[{"name":"VolumeGain","fxParam":{"paramType":2,"unValue":-20.0}}]
        if variant!="mixed-layout":
            effects[4]["paramList"]=[{"name":"FadeOutTime","fxParam":{"paramType":2,"unValue":0.01}}]
        if variant=="unknown-audio-param":
            effects[2]["paramList"][0]["name"]="UnknownGain"
    audio_fields = {"effectChainList": [{"name": "Basic", "effectList": []},
                    {"name": "BasicFollow", "effectList": effects}, {"name": "Effect", "effectList": []},
                    {"name": "_wes_hold_effectchain_", "effectList": []}],
                    "placeholder": False, "placeholderStatus": 0, "denoiseV3Strength": 50.0,
                    "volumeKeyframe": envelope, "audioDuckingframe": envelope,
                    "audio_cloud_algorithm": {"info": [{"type": "audio"}], "version": 1},
                    "userData": [n(1, 2), n(2, 0), u(3, brace), n(6, 1), u(10, brace), n(102, 0), n(103, 4)]}
    if variant in ("authored-audio","zero107","nonzero107"):
        audio_fields["userData"].append(u(107,b"\0"*8 if variant!="nonzero107" else b"\1"+b"\0"*7))
    source = tmp_path / f"observed-{variant}.wfp"
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc.update(currentTimelineId=1, productName="Filmora", projectName="Synthetic",
                           projectVersion="6, 11, 101, 21", serialNumber=1, serializationVersion="28")
                t = doc["timelineInfos"][0]
                t.update(aspectRatioX=1, aspectRatioY=1, resolutionWidth=32, resolutionHeight=32,
                         frameRate={"num":25,"den":1}, sampleRate=48000, channels=1, format="f32",
                         hdrMode=0, hdrMode_force_16bit=0, audioBusInfos=[{"busUid":guid,"gain":0.0,"balance":.5}],
                         userData=[u(3,pad), u(50,b"Timeline\0"),u(140,b"a"*32),u(11000,pad),
                                   n(11003,1),u(30306,tab),u(30309,brace)])
                visual, audio = t["trackInfos"]
                visual.update(uuid=guid, userData=[n(21,1),n(12000,32)])
                audio.update(uuid=guid, userData=[n(12000,32)], busUuids=[guid])
                audio["clipList"][0].update(audio_fields)
                if variant=="mixed-layout":
                    from copy import deepcopy
                    t["channels"]=2
                    other=deepcopy(audio["clipList"][0])
                    other.update(thisUId="stereo",sourceUuid="stereo")
                    other["effectChainList"][1]["effectList"][2].pop("paramList")
                    audio["clipList"].append(other)
                hidden = {"trackType": 1, "uuid": guid, "visible": False, "userData": [n(21,1), n(12000,32)],
                          "clipList": [dict(visual["clipList"][0], thisUId="hidden", sourceUuid="not-mapped")]}
                t["trackInfos"].append(hidden)
                if variant == "hdr":
                    t["hdrMode"] = 1
                if variant == "bus":
                    t["audioBusInfos"][0]["gain"] = .5
                if variant == "route":
                    audio["busUuids"] = []
                if variant == "unknown-track":
                    audio["userData"].append(u(19,b"12345678"))
                if variant == "unknown-root":
                    doc["serializationVersion"] = "999"
                if variant == "active-envelope":
                    audio["clipList"][0]["volumeKeyframe"] = {"parameter": '{"Version":3,"keyframeSets":[1]}'}
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    return source, media


def test_observed_neutral_audio_subset_imports(tmp_path):
    source, media = observed_project_fixture(tmp_path, "neutral-subset")
    plan = importer_for(source).compile(source, media)
    assert not plan.blockers
    assert plan.audio_mix is None


def test_explicit_authored_audio_graph_materializes_actual_pcm(tmp_path,capsys):
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project_importers.filmora_audio_effects import PROFILE
    from test_audio_mix import read32
    source,media=observed_project_fixture(tmp_path,"authored-audio")
    wav(media["sound"],1000)
    strict=importer_for(source).compile(source,media)
    assert strict.blockers and strict.project is None
    plan=importer_for(source).compile(source,media,audio_effects_profile=PROFILE)
    assert not plan.blockers
    fx=plan.audio_mix["clips"][0]["effect_graph"]
    assert [n["type"] for n in fx["nodes"]]==["gain_db","gain"]
    assert plan.inventory["project_profile_candidate"]["audio_effects"][0]["controls"][1]["samples"]==480
    media_map=tmp_path/"media.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"mapped"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),
                 "--audio-effects-profile",PROFILE])==0
    capsys.readouterr()
    pcm=read32(out/"audio-mix.wav")
    assert pcm[0]==100<<16 and pcm[-1]==0 and pcm[3359]==100<<16
    assert pcm[3599]==50<<16


@pytest.mark.parametrize("variant,accepted", [("zero107",True),("nonzero107",False),("unknown-audio-param",False)])
def test_audio_userdata_and_unknown_controls_are_bounded(tmp_path,variant,accepted):
    from framerudiments.project_importers.filmora_audio_effects import PROFILE
    source,media=observed_project_fixture(tmp_path,variant)
    plan=importer_for(source).compile(source,media,audio_effects_profile=PROFILE)
    assert (not plan.blockers)==accepted


def test_filmora_native_float_mono_and_stereo_pcm_layout(tmp_path,capsys):
    import struct
    from test_audio_mix import float32_wav
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project_importers.filmora_audio_layout import PROFILE as LAYOUT
    from framerudiments.project_importers.filmora_audio_effects import PROFILE as EFFECTS
    source,media=observed_project_fixture(tmp_path,"mixed-layout")
    float32_wav(media["sound"],[1.25,-.25]*1920,rate=48000)
    stereo=tmp_path/"stereo.wav"
    with wave.open(str(stereo),"wb") as stream:
        stream.setparams((2,2,48000,0,"NONE","not compressed"))
        stream.writeframes(struct.pack("<hh",100,-100)*3840)
    media["stereo"]=stereo
    strict=importer_for(source).compile(source,media,audio_effects_profile=EFFECTS)
    assert strict.blockers and strict.project is None
    plan=importer_for(source).compile(source,media,audio_effects_profile=EFFECTS,audio_layout_profile=LAYOUT)
    assert not plan.blockers
    assert plan.audio_mix["channels"]==2
    first,second=plan.audio_mix["clips"]
    assert first["channel_mapping"]=="mono_duplicate" and first["float_quantization"]=="pcm32_nearest_away"
    assert second["channel_mapping"]=="identity" and second["float_quantization"]=="none"
    assert len(plan.inventory["project_profile_candidate"]["audio_source_layouts"])==2
    mapping=tmp_path/"map.json"
    mapping.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"mixed"
    assert main(["convert",str(source),"--media-map",str(mapping),"--output",str(out),
                 "--audio-effects-profile",EFFECTS,"--audio-layout-profile",LAYOUT])==0
    capsys.readouterr()
    with wave.open(str(out/"audio-mix.wav"),"rb") as stream:
        assert stream.getparams()[:4]==(2,4,48000,3840)
        pcm=struct.unpack("<4i",stream.readframes(2))
    positive=2**28
    negative=-53687091
    assert pcm==(positive+(100<<16),positive-(100<<16),negative+(100<<16),negative-(100<<16))
    # Same explicit source, wrong rate must never be silently resampled.
    float32_wav(media["sound"],[.125]*3840,rate=44100)
    bad=importer_for(source).compile(source,media,audio_effects_profile=EFFECTS,audio_layout_profile=LAYOUT)
    assert bad.blockers and "sample rate" in bad.blockers[0]


def test_filmora_declared_rate_conversion_cli(tmp_path,capsys):
    import struct
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project_importers.filmora_audio_layout import PROFILE,RATE_PROFILE
    source,media=observed_project_fixture(tmp_path)
    # Authored timeline is 48k; input PCM is 44.1k, same 80 ms duration.
    with wave.open(str(media["sound"]),"wb") as stream:
        stream.setparams((1,2,44100,0,"NONE","not compressed"))
        stream.writeframes(struct.pack("<h",1200)*3528)
    strict=importer_for(source).compile(source,media,audio_layout_profile=PROFILE)
    assert strict.blockers
    plan=importer_for(source).compile(source,media,audio_layout_profile=PROFILE,audio_rate_profile=RATE_PROFILE)
    assert not plan.blockers
    assert plan.audio_mix["clips"][0]["retime"]=={"mode":"sample-rate-conversion","direction":"forward",
                          "source_start":"0","source_end":"3528","source_rate":44100}
    mapping=tmp_path/"map.json"
    mapping.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"rate"
    assert main(["convert",str(source),"--media-map",str(mapping),"--output",str(out),
                 "--audio-layout-profile",PROFILE,"--audio-rate-profile",RATE_PROFILE])==0
    capsys.readouterr()
    from test_audio_mix import read32
    assert read32(out/"audio-mix.wav")==tuple([1200<<16]*3840)


def test_observed_project_audio_defaults_and_hidden_tracks(tmp_path):
    source, media = observed_project_fixture(tmp_path)
    adapter = importer_for(source)
    plan = adapter.compile(source, media)
    assert not plan.blockers
    evidence = plan.inventory["project_profile_candidate"]
    assert evidence["root"]["profile"] == "observed-root-identification-candidate"
    assert evidence["timeline"]["profile"] == "observed-single-sdr-timeline-candidate"
    assert evidence["excluded_tracks"] == [{"track_index": 2, "reason": "explicit-hidden-visual-track", "clip_count": 1}]
    assert evidence["audio_clips"][0]["profile"] == "observed-neutral-audio-default-candidate"
    assert len(plan.project["layers"]) == 1
    assert plan.audio_mix is None  # Full original PCM extent needs no duplicate.
    out = tmp_path / "project-profile"
    receipt = publish(plan, out)
    assert receipt["output_parity"] == "unverified"
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    comp = Compositor(Project.load(out / "project.json"))
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((16,16))[:3] == (255,0,0)
    finally:
        comp.close()


@pytest.mark.parametrize("variant,reason", [("hdr","Timeline geometry"),("bus","Non-neutral"),
    ("route","audio bus route"),("unknown-track","Unmapped track userdata"),("unknown-root","root version"),
    ("active-envelope","audio envelope"),("ducking","Audio effect has an active")])
def test_project_profile_never_silently_discards_active_settings(tmp_path, variant, reason):
    source, media = observed_project_fixture(tmp_path, variant)
    plan = importer_for(source).compile(source, media)
    assert plan.project is None
    assert reason.lower() in plan.blockers[0].lower()


def audio_policy_fixture(tmp_path, *, offset=.075, reverse=False, muted=False, active=False, frames=3600):
    original, media = observed_project_fixture(tmp_path)
    with wave.open(str(media["sound"]), "wb") as out:
        out.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        out.writeframes((123).to_bytes(2, "little", signed=True) * frames)
    source = tmp_path / "audio-policy.wfp"
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                tracks = doc["timelineInfos"][0]["trackInfos"]
                audio = tracks[1]["clipList"][0]
                audio["speed"] = {"offset": 0.0, "offsetEnd": offset, "reverse": reverse,
                                  "speedParam": json.dumps({"Version": 3, "ParameterType": 0,
                                      "keyframeSets": [{"_time": 0, "_value": 1, "Interpolation": 6}]})}
                if muted:
                    from copy import deepcopy
                    extra = deepcopy(tracks[1])
                    extra["mute"] = True
                    extra["clipList"][0]["sourceUuid"] = "unavailable-muted-media"
                    extra["clipList"][0].pop("speed")
                    if active:
                        extra["clipList"][0]["effectChainList"][1]["effectList"][3]["enable"] = True
                    tracks.append(extra)
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    return source, media


def test_verified_short_audio_tail_and_muted_missing_media(tmp_path, capsys):
    import struct
    from framerudiments.project_importers.__main__ import main

    source, media = audio_policy_fixture(tmp_path, muted=True)
    adapter = importer_for(source)
    assert adapter.compile(source, media, omit_muted_audio=True).blockers
    assert adapter.compile(source, media, audio_tail_silence=True).blockers
    plan = adapter.compile(source, media, audio_tail_silence=True, omit_muted_audio=True)
    assert not plan.blockers
    evidence = plan.inventory["project_profile_candidate"]
    assert evidence["audio_tail_silence"][0]["silence_samples"] == 240
    assert evidence["audio_tail_silence"][0]["actual_source_samples"] == 3600
    assert evidence["excluded_audio_clips"] == [{"track_index": 3, "clip_index": 0,
        "source_uuid": "unavailable-muted-media", "reason": "explicit-muted-neutral-audio-track"}]
    assert len(plan.audio_mix["clips"]) == 1
    assert plan.audio_mix["clips"][0]["source_tail_silence"]
    media_map = tmp_path / "media-map.json"
    media_map.write_text(json.dumps({k: str(v) for k, v in media.items()}), encoding="utf-8")
    output = tmp_path / "policy-output"
    assert main(["convert", str(source), "--media-map", str(media_map), "--output", str(output),
                 "--audio-tail-silence", "--omit-muted-audio"]) == 0
    assert json.loads(capsys.readouterr().out)["output_parity"] == "unverified"
    project = json.loads((output / "project.json").read_text(encoding="utf-8"))
    with wave.open(str(output / project["audio"]["source"]["path"]), "rb") as stream:
        assert stream.getnframes() == 3840
        assert struct.unpack("<3840i", stream.readframes(3840)) == (123 << 16,) * 3600 + (0,) * 240


@pytest.mark.parametrize("kwargs", [{"offset": .070}, {"reverse": True}, {"frames": 3840},
                                    {"muted": True, "active": True}, {"frames": 0}])
def test_audio_policy_rejects_unexplained_offsets_and_active_muted_effects(tmp_path, kwargs):
    source, media = audio_policy_fixture(tmp_path, **kwargs)
    plan = importer_for(source).compile(source, media, audio_tail_silence=True, omit_muted_audio=True)
    assert plan.project is None and plan.blockers


def test_verified_pcm_tail_does_not_relax_start_or_long_tail():
    from fractions import Fraction
    from framerudiments.project_importers.filmora_metadata import unit_clip_clock

    clip = {"tlBegin": 0, "tlEnd": 2000000, "inPoint": 0, "outPoint": 2000000,
            "speed": {"offset": 0.0, "offsetEnd": .05, "reverse": False,
                      "speedParam": json.dumps({"Version": 3, "ParameterType": 0,
                          "keyframeSets": [{"_time": 0, "_value": 1, "Interpolation": 6}]})}}
    with pytest.raises(ValueError, match="offsets"):
        unit_clip_clock(clip, 10000000, pcm_tail_end=Fraction(1, 20))
    clip["speed"].update(offset=.001, offsetEnd=.15)
    with pytest.raises(ValueError, match="offsets"):
        unit_clip_clock(clip, 10000000, pcm_tail_end=Fraction(3, 20))


def affine_transform_fields():
    fields = default_basic_clip_fields()
    transform = fields["effectChainList"][0]["effectList"][1]
    for name, value in (("Scale_x", 50.0), ("Scale_y", 50.0), ("Position_x", .625),
                        ("Position_y", .5), ("Rotation", 0.0)):
        transform["paramList"].append({"name": name, "fxParam": {"paramType": 3, "unValue": value}})
    raw = '{"Version":3,"ParameterType":0,"keyframeSets":[{"_time":0.0,"Interpolation":1,'           '"_value":50.0,"_rightDerivative":1250.0},{"_time":0.04000000,"Interpolation":1,'           '"_value":100.0,"_leftDerivative":1250.0}],"MD5":"0123456789abcdef0123456789abcdef"}'
    transform["paramMapList"] = [{"key":3,"name":name,"keyFrame":{"parameter":raw}}
                                for name in ("Scale_x", "Scale_y")]
    return fields


def test_filmora_affine_transform_cli_and_native_frames(tmp_path, capsys):
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.video_clip import VideoGeometryAnimation
    from fractions import Fraction

    original, media = fixture(tmp_path)
    source = tmp_path / "affine.wfp"
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(affine_transform_fields())
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    adapter = importer_for(source)
    assert adapter.compile(source, media).blockers
    plan = adapter.compile(source, media, transform_profile="canvas-clip-hermite")
    assert not plan.blockers
    geometry = plan.project["layers"][0]["geometry"]
    assert geometry["offset"] == [4, 0]
    animation = VideoGeometryAnimation.from_spec(geometry["animation"])
    assert dict(animation.curves)["scale_x"].sample(Fraction(1,50)) == Fraction(3,4)
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({k:str(v) for k,v in media.items()}), encoding="utf-8")
    output = tmp_path / "affine-native"
    assert main(["convert", str(source), "--media-map", str(mapping), "--output", str(output),
                 "--transform-profile", "canvas-clip-hermite"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["output_parity"] == "unverified"
    comp = Compositor(Project.load(output / "project.json"))
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((5,16))[:3] == (0,0,0)
            assert image.getpixel((20,16))[:3] == (255,0,0)
            assert comp.frame_reports()["filmora-clip-0"]["geometry"]["scale"] == [.5,.5]
        with comp.frame(1)[0] as image:
            assert image.getpixel((5,16))[:3] == (255,0,0)
            assert comp.frame_reports()["filmora-clip-0"]["geometry"]["scale"] == [1,1]
    finally:
        comp.close()


@pytest.mark.parametrize("variant", ["anchor", "flag", "duplicate", "interpolation", "missing-tangent",
                                     "unknown-key", "overshoot", "active-effect", "userdata"])
def test_affine_candidate_rejects_unmapped_settings(variant):
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    clip = affine_transform_fields()
    effect = clip["effectChainList"][0]["effectList"][1]
    if variant == "anchor":
        effect["paramList"][-1]["name"] = "_Unknown_anchor"
    elif variant == "flag":
        effect["paramList"][0]["fxParam"]["unValue"] = 1186340
    elif variant == "duplicate":
        effect["paramMapList"].append(effect["paramMapList"][0])
    elif variant == "active-effect":
        clip["effectChainList"][1]["effectList"].append({"id":"unmapped"})
    elif variant == "userdata":
        effect["userData"][1]["data"] = "Ag=="
    else:
        row = effect["paramMapList"][0]["keyFrame"]
        data = json.loads(row["parameter"])
        first = data["keyframeSets"][0]
        if variant == "interpolation":
            first["Interpolation"] = 7
        elif variant == "missing-tangent":
            first.pop("_rightDerivative")
        elif variant == "unknown-key":
            first["_hidden"] = 1
        else:
            first["_rightDerivative"] = -100000000
        row["parameter"] = json.dumps(data)
    with pytest.raises(ValueError):
        default_basic_candidate(clip, transform_profile="canvas-clip-hermite", canvas=(32,32))


def test_affine_position_and_rotation_curve_conversion():
    from fractions import Fraction
    from framerudiments.project_importers.filmora_transform import affine_candidate
    from framerudiments.video_clip import VideoGeometryAnimation

    effect = affine_transform_fields()["effectChainList"][0]["effectList"][1]
    rows = []
    for name, start, end, tangent in (("Position_x", .5, .75, .25),
                                       ("Position_y", .5, .25, -.25), ("Rotation", 0, 90, 90)):
        raw = json.dumps({"Version":3,"ParameterType":0,"MD5":"0123456789abcdef0123456789abcdef",
                          "keyframeSets":[{"_time":0,"Interpolation":1,"_value":start,
                                           "_rightDerivative":tangent},
                                          {"_time":1,"Interpolation":1,"_value":end,
                                           "_leftDerivative":tangent}]})
        rows.append({"key":3,"name":name,"keyFrame":{"parameter":raw}})
    effect["paramMapList"] = rows
    candidate = affine_candidate(effect, (320,180))
    animation = dict(VideoGeometryAnimation.from_spec(candidate["geometry"]["animation"]).curves)
    assert animation["offset_x"].sample(Fraction(1,2)) == 40
    assert animation["offset_y"].sample(Fraction(1,2)) == Fraction(-45,2)
    assert animation["rotation"].sample(Fraction(1,2)) == -45


@pytest.mark.parametrize("kind", ["image", "video"])
def test_native_source_crop_and_anchor_through_compositor(tmp_path, kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    source, media = fixture(tmp_path)
    with Image.new("RGB", (32,32), "blue") as raster:
        raster.paste((255,0,0), (0,0,16,32))
        if kind == "image":
            raster.save(media["image"])
        else:
            try:
                ffmpeg, _ = binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe are required")
            media["image"] = tmp_path / "crop.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",
                            str(media["image"])], input=raster.tobytes()*3, check=True, timeout=30)
    plan = importer_for(source).compile(source, media)
    assert not plan.blockers
    plan.project["layers"][0]["geometry"] = {"fit":"contain","expected_source_size":[32,32],
                                            "source_crop":[0,0,16,32],"anchor":[0,.5]}
    output = tmp_path / "crop-native"
    publish(plan, output)
    comp = Compositor(Project.load(output / "project.json"), layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                expected = Image.new("RGB",(32,32),"black")
                try:
                    expected.paste((255,0,0),(16,0,32,32))
                    assert image.convert("RGB").tobytes() == expected.tobytes()
                finally:
                    expected.close()
                report = comp.frame_reports()["filmora-clip-0"]
                assert report["visible_bounds"] == (16,0,32,32)
                assert report["geometry"]["anchor"] == [0,.5]
                assert report["geometry"]["source_crop"] == [0,0,16,32]
    finally:
        comp.close()


@pytest.mark.parametrize("geometry", [{"anchor":[-1,.5]}, {"anchor":[.5,1.1]}, {"anchor":[True,0]},
    {"source_crop":[0,0,33,32]}, {"source_crop":[0,0,0,32]}, {"source_crop":[.5,0,16,32]}, {"source_crop":None}])
def test_native_anchor_and_crop_validate_source_bounds(geometry):
    from framerudiments.video_clip import VideoPlacement

    with pytest.raises(ValueError):
        VideoPlacement.from_spec(dict(geometry, fit="contain"), (32,32), (32,32))


def test_filmora_static_anchor_candidate_and_crop_audit(tmp_path):
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    from framerudiments.project_importers.filmora_metadata import geometry_evidence

    fields = affine_transform_fields()
    effect = fields["effectChainList"][0]["effectList"][1]
    effect["paramList"].append({"name":"_Anchor_y","fxParam":{"paramType":3,"unValue":.25}})
    candidate = default_basic_candidate(fields, transform_profile="canvas-clip-hermite", canvas=(32,32))
    assert candidate["transform"]["geometry"]["anchor"] == [.5,.25]
    audit = geometry_evidence(fields,(32,32),(32,32),{})
    assert audit["crop_pan_zoom"][0]["status"] == "observed-neutral-crop-candidate"
    crop = fields["effectChainList"][0]["effectList"][0]
    crop["paramList"] = [{"name":"CropLeft","fxParam":{"paramType":3,"unValue":.2}}]
    assert geometry_evidence(fields,(32,32),(32,32),{})["crop_pan_zoom"][0]["parameter_names"] == ["CropLeft"]
    with pytest.raises(ValueError, match="authored parameters"):
        default_basic_candidate(fields, transform_profile="canvas-clip-hermite", canvas=(32,32))
    crop["paramList"] = []
    effect["paramMapList"][0]["name"] = "_Anchor_y"
    with pytest.raises(ValueError, match="curve"):
        default_basic_candidate(fields, transform_profile="canvas-clip-hermite", canvas=(32,32))


def test_native_rotation_about_noncentral_anchor():
    from framerudiments.video_clip import VideoPlacement
    from framerudiments.effects import transformed_bounds

    with Image.new("RGBA",(8,8),(255,0,0,255)) as image:
        placement = VideoPlacement.from_spec({"rotation":90,"anchor":[0,0]}, (8,8),(8,8))
        tile, origin = placement.sample(image,(8,8))
        with tile:
            assert transformed_bounds(tile,*origin) == (4,0,8,4)


def chroma_clip_fields(*, enabled=True):
    fields = default_basic_clip_fields()
    base = fields["effectChainList"][0]["effectList"][0]
    from copy import deepcopy
    effect = {**deepcopy(base), "id":"A7B7429B-0DDA-46C0-8574-6FD16233F896",
              "display":"ChromeKeyV2"}
    values = {"color":0x123456,"tolerance":0,"pedestal":0,"feather":0,
              "thickness":0,"spill_suppression":0}
    effect["paramList"] = [{"name":k,"fxParam":{"paramType":5,"unValue":v}} for k,v in values.items()]
    if not enabled:
        effect["enable"] = False
    fields["effectChainList"].insert(1,{"name":"BasicFollow","effectList":[effect]})
    return fields


@pytest.mark.parametrize("kind", ["image", "video"])
def test_filmora_chroma_profile_through_native_compositor(tmp_path, kind, capsys):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.__main__ import main

    original, media = fixture(tmp_path)
    with Image.new("RGB", (32,32), (0x56,0x34,0x12)) as image:
        image.paste((0x12,0x34,0x56),(0,0,16,32))
        if kind == "image":
            image.save(media["image"])
        else:
            try:
                ffmpeg, _ = binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"] = tmp_path / "key.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",
                            str(media["image"])], input=image.tobytes()*3, check=True, timeout=30)
    source = tmp_path / "key.wfp"
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(chroma_clip_fields())
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    adapter = importer_for(source)
    assert adapter.compile(source, media).blockers
    media_map = tmp_path / "media-map.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}), encoding="utf-8")
    output = tmp_path / "chroma-native"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(output),
                 "--chroma-profile","rgb24-rms-edge"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["output_parity"] == "unverified"
    comp = Compositor(Project.load(output / "project.json"), layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((5,5))[:3] == (0,0,0)
                assert image.getpixel((20,5))[:3] == (0x56,0x34,0x12)
                assert comp.frame_reports()["filmora-clip-0"]["source_chroma_key"]["key_color"] == "#123456"
    finally:
        comp.close()


def test_filmora_basicfollow_zero_auto_enhance_and_source_graph_order():
    from copy import deepcopy
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    from framerudiments.project_importers.filmora_chroma import AUTO_ENHANCE_ID
    from framerudiments.video_clip import source_color_graph, source_effect_order

    clip = chroma_clip_fields()
    auto = deepcopy(clip["effectChainList"][1]["effectList"][0])
    auto.update(id=AUTO_ENHANCE_ID, display="AutoEnhance", paramList=[
        {"name": "amount", "fxParam": {"paramType": 3, "unValue": 0.0}}])
    auto["userData"] = [row for row in auto["userData"] if row["key"] in (3, 7)]
    clip["effectChainList"][1]["effectList"].append(auto)
    candidate = default_basic_candidate(clip, chroma_profile="rgb24-rms-edge")
    assert candidate["source_effect_order"] == ["chroma_key"]
    assert candidate["inactive_basicfollow"][0]["native"] is None
    auto["paramList"][0]["fxParam"]["unValue"] = .5
    with pytest.raises(ValueError, match="AutoEnhance"):
        default_basic_candidate(clip,chroma_profile="rgb24-rms-edge")
    key = {"key_color": "#123456", "tolerance": 0, "softness": 0}
    color = {"brightness": .5}
    cfg = {"chroma_key": key, "color_correction": color}
    first = source_color_graph(key,color,None,order=source_effect_order(cfg))
    reverse = source_color_graph(key,color,None,order=source_effect_order({**cfg,
        "source_effect_order": ["color_correction", "chroma_key"]}))
    assert tuple(first.order)==("source", "chroma_key", "color_correction")
    assert tuple(reverse.order)==("source", "color_correction", "chroma_key")
    with Image.new("RGBA",(16,16),(18,52,86,255)) as image:
        with first.render({"source":image}) as a, reverse.render({"source":image}) as b:
            assert a.getpixel((8,8))[3]==0 and b.getpixel((8,8))[3]==255
            assert image.getpixel((8,8))==(18,52,86,255)
    with pytest.raises(ValueError,match="exactly once"):
        source_effect_order({**cfg,"source_effect_order":["chroma_key"]})


def test_filmora_chroma_defaults_disabled_and_color_audit():
    from framerudiments.project_importers.filmora_chroma import chroma_candidate
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    from framerudiments.project_importers.filmora_metadata import geometry_evidence

    clip = chroma_clip_fields()
    effect = clip["effectChainList"][1]["effectList"][0]
    effect["paramList"] = effect["paramList"][:1]
    result = chroma_candidate(effect)
    assert result["native"]["key_color"] == "#123456"
    assert result["hypothesized_defaults"] == {"tolerance":32,"pedestal":0,"feather":0,
                                               "thickness":0,"spill_suppression":9}
    disabled = chroma_clip_fields(enabled=False)
    effect = disabled["effectChainList"][1]["effectList"][0]
    effect.pop("paramList")
    assert default_basic_candidate(disabled,chroma_profile="rgb24-rms-edge")["chroma"]["native"] is None
    disabled["effectChainList"].append({"name":"Color","effectList":[{"id":"arbitrary","display":"Example",
                        "paramList":[{"name":"change","fxParam":{"paramType":3,"unValue":.5}}]}]})
    evidence = geometry_evidence(disabled,(32,32),(32,32),{})
    assert evidence["color_effects"][0]["parameters"] == [{"name":"change","type":3}]
    assert evidence["chroma_key"][0]["native_candidate"]["candidate"]["native"] is None
    with pytest.raises(ValueError,match="Nonempty other effect"):
        default_basic_candidate(disabled,chroma_profile="rgb24-rms-edge")


@pytest.mark.parametrize("variant", ["pedestal","unknown","duplicate","color-range","animation","userdata","enable"])
def test_filmora_chroma_candidate_refuses_unmapped_payload(variant):
    from framerudiments.project_importers.filmora_chroma import chroma_candidate

    effect = chroma_clip_fields()["effectChainList"][1]["effectList"][0]
    if variant == "pedestal":
        effect["paramList"][2]["fxParam"]["unValue"] = 1
    elif variant == "unknown":
        effect["paramList"][-1]["name"] = "unknown"
    elif variant == "duplicate":
        effect["paramList"][-1] = effect["paramList"][0]
    elif variant == "color-range":
        effect["paramList"][0]["fxParam"]["unValue"] = 0x1000000
    elif variant == "animation":
        effect["paramMapList"] = [{"name":"tolerance"}]
    elif variant == "userdata":
        effect["userData"][1]["data"] = "Ag=="
    else:
        effect["enable"] = 0
    with pytest.raises(ValueError):
        chroma_candidate(effect)


def test_filmora_pedestal_candidate_through_native_clip(tmp_path):
    from framerudiments.project_importers.filmora_chroma import chroma_candidate, PEDESTAL_PROFILE
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    fields = chroma_clip_fields()
    effect = fields["effectChainList"][1]["effectList"][0]
    values = {r["name"]:r["fxParam"] for r in effect["paramList"]}
    values["color"]["unValue"] = 0
    values["pedestal"]["unValue"] = 50
    with pytest.raises(ValueError,match="Nonzero"):
        chroma_candidate(effect)
    candidate = chroma_candidate(effect,profile=PEDESTAL_PROFILE)
    assert candidate["native"]["matte_pedestal"] == .5
    assert candidate["native"]["softness"] == .1
    original, media = fixture(tmp_path)
    with Image.new("RGB",(32,32),(20,20,20)) as image:
        image.paste((255,255,255),(16,0,32,32))
        image.save(media["image"])
    source = tmp_path / "pedestal.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw = json.dumps(doc)
            dst.writestr(name,raw)
    plan = importer_for(source).compile(source,media,chroma_profile=PEDESTAL_PROFILE)
    assert not plan.blockers
    out = tmp_path / "pedestal-native"
    publish(plan,out)
    comp = Compositor(Project.load(out/"project.json"))
    try:
        with comp.frame(0)[0] as image:
            assert 0 < image.getpixel((5,5))[0] < 20
            assert image.getpixel((20,5))[:3] == (255,255,255)
            assert comp.frame_reports()["filmora-clip-0"]["source_chroma_key"]["matte_pedestal"] == .5
    finally:
        comp.close()


def global_color_fields():
    from copy import deepcopy
    fields = default_basic_clip_fields()
    effect = deepcopy(fields["effectChainList"][0]["effectList"][0])
    effect.update(id="662E16ED-4524-4D13-AAE9-11DBA0C63E17", display="AdjustColor")
    flags = ("bEnableNewColor", "bEnableNewLight", "bEnableColor", "bEnableWB", "bEnableHSL", "bEnableAutoColor")
    effect["paramList"] = [{"name":"bEnableNewHSL", "fxParam":{"paramType":5,"unValue":2}}]
    effect["paramList"] += [{"name":name,"fxParam":{"paramType":5,"unValue":1}} for name in flags]
    effect["paramList"].append({"name":"u_brightness","fxParam":{"paramType":3,"unValue":50}})
    fields["effectChainList"].insert(1,{"name":"Color","effectList":[effect]})
    return fields


@pytest.mark.parametrize("kind", ["image", "video"])
def test_filmora_global_color_profile_native_clip(tmp_path, kind, capsys):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.__main__ import main

    original, media = fixture(tmp_path)
    with Image.new("RGB",(32,32),(100,100,100)) as image:
        if kind == "image":
            image.save(media["image"])
        else:
            try:
                ffmpeg, _ = binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"] = tmp_path / "grade.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",
                            str(media["image"])], input=image.tobytes()*3, check=True, timeout=30)
    source = tmp_path / "grade.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(global_color_fields())
                raw = json.dumps(doc)
            dst.writestr(name,raw)
    assert importer_for(source).compile(source,media).blockers
    media_map = tmp_path/"media-map.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out = tmp_path/"native-grade"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),
                 "--color-profile","global-sdr-controls"]) == 0
    assert json.loads(capsys.readouterr().out)["output_parity"] == "unverified"
    comp = Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((5,5))[:3] == (178,178,178)
                assert comp.frame_reports()["filmora-clip-0"]["source_color_correction"] == {"brightness":.5}
    finally:
        comp.close()


@pytest.mark.parametrize("variant", ["selective","curve","unknown_flag","range","duplicate","second_effect"])
def test_filmora_global_color_rejects_unmapped_semantics(variant):
    from framerudiments.project_importers.filmora_basic import default_basic_candidate

    clip = global_color_fields()
    effect = clip["effectChainList"][1]["effectList"][0]
    if variant == "selective":
        effect["paramList"][-1]["name"] = "Red_hueVal"
    elif variant == "curve":
        effect["paramMapList"] = [{"name":"u_brightness"}]
    elif variant == "unknown_flag":
        effect["paramList"][0]["fxParam"]["unValue"] = 1
    elif variant == "range":
        effect["paramList"][-1]["fxParam"]["unValue"] = 101
    elif variant == "duplicate":
        effect["paramList"].append(effect["paramList"][-1])
    else:
        clip["effectChainList"][1]["effectList"].append({"id":"other"})
    with pytest.raises(ValueError):
        default_basic_candidate(clip,color_profile="global-sdr-controls")


def test_filmora_selective_color_profile_native_clip(tmp_path):
    from framerudiments.project_importers.filmora_color import color_candidate, SELECTIVE_PROFILE
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    fields = global_color_fields()
    effect = fields["effectChainList"][1]["effectList"][0]
    effect["paramList"][-1] = {"name":"Red_hueVal","fxParam":{"paramType":3,"unValue":100}}
    effect["paramList"].append({"name":"Blue_satVal","fxParam":{"paramType":3,"unValue":-100}})
    with pytest.raises(ValueError):
        color_candidate(effect)
    result = color_candidate(effect,profile=SELECTIVE_PROFILE)
    assert result["native"] == {"red_hue":1,"blue_saturation":-1}
    original, media = fixture(tmp_path)
    with Image.new("RGB",(32,32),(255,0,0)) as image:
        image.paste((0,0,255),(16,0,32,32))
        image.save(media["image"])
    source = tmp_path/"selective.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,color_profile=SELECTIVE_PROFILE)
    assert not plan.blockers
    out=tmp_path/"selective-native"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"))
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((5,5))[:3] == (255,255,0)
            assert image.getpixel((20,5))[:3] == (128,128,128)
    finally:
        comp.close()
    effect["paramMapList"]=[{"name":"Red_hueVal"}]
    with pytest.raises(ValueError,match="animated"):
        color_candidate(effect,profile=SELECTIVE_PROFILE)


@pytest.mark.parametrize("kind", ["image","video"])
def test_filmora_color_animation_over_repeated_source_frame(tmp_path, kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_color import ANIMATED_PROFILE, SELECTIVE_PROFILE

    fields = global_color_fields()
    effect = fields["effectChainList"][1]["effectList"][0]
    effect["paramList"][-1]["fxParam"]["unValue"]=0
    raw = '{"Version":3,"ParameterType":0,"keyframeSets":[{"_time":0.0,"Interpolation":1,'           '"_value":0.0,"_rightDerivative":1250.0},{"_time":0.04000000,"Interpolation":1,'           '"_value":50.0,"_leftDerivative":1250.0}],"MD5":"0123456789abcdef0123456789abcdef"}'
    effect["paramMapList"]=[{"key":3,"name":"u_brightness","keyFrame":{"parameter":raw}}]
    original,media=fixture(tmp_path)
    with Image.new("RGB",(32,32),(100,100,100)) as image:
        if kind=="image":
            image.save(media["image"])
        else:
            try:
                ffmpeg,_=binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"]=tmp_path/"slow-color.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
                            "-r","5","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*3,check=True,timeout=30)
    source=tmp_path/"animated-color.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            content=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(content)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                content=json.dumps(doc)
            dst.writestr(name,content)
    adapter=importer_for(source)
    assert adapter.compile(source,media,color_profile=SELECTIVE_PROFILE).blockers
    plan=adapter.compile(source,media,color_profile=ANIMATED_PROFILE)
    assert not plan.blockers
    assert plan.project["layers"][0]["color_animation"]["channels"]["brightness"]["keys"][1]["time"]=="1/25"
    out=tmp_path/"native-animation"
    publish(plan,out)
    for cache in (False,None):
        comp=Compositor(Project.load(out/"project.json"),layer_cache=cache)
        try:
            for n,expected in ((0,100),(1,178),(0,100)):
                with comp.frame(n)[0] as image:
                    assert image.getpixel((5,5))[:3]==(expected,expected,expected)
                report=comp.frame_reports()["filmora-clip-0"]
                assert report["source_frame"]==0
                assert report["color_animation_time"]==("1/25" if n else "0")
                assert report["source_color_correction"]["brightness"]==(.5 if n else 0)
            if kind=="video":
                assert comp.layers[0].reader.stats["launches"]==1
        finally:
            comp.close()


@pytest.mark.parametrize("variant", ["unbound","unknown","interpolation","missing-tangent","outside"])
def test_filmora_color_curve_rejects_unmapped_values(variant):
    from framerudiments.project_importers.filmora_color import color_candidate, ANIMATED_PROFILE
    effect=global_color_fields()["effectChainList"][1]["effectList"][0]
    keys=[{"_time":0,"Interpolation":1,"_value":0,"_rightDerivative":50},
          {"_time":1,"Interpolation":1,"_value":50,"_leftDerivative":50}]
    row={"key":3,"name":"u_brightness","keyFrame":{}}
    if variant=="unbound":
        row["name"]="Red_hueVal"
    elif variant=="unknown":
        row["name"]="unknown"
    elif variant=="interpolation":
        keys[0]["Interpolation"]=7
    elif variant=="missing-tangent":
        keys[0].pop("_rightDerivative")
    else:
        keys[1]["_value"]=101
    row["keyFrame"]["parameter"]=json.dumps({"Version":3,"ParameterType":0,"keyframeSets":keys,
                                              "MD5":"0123456789abcdef0123456789abcdef"})
    effect["paramMapList"]=[row]
    with pytest.raises(ValueError):
        color_candidate(effect,profile=ANIMATED_PROFILE)


def rgb_curve_fields():
    from copy import deepcopy
    fields = global_color_fields()
    effect=deepcopy(fields["effectChainList"][0]["effectList"][0])
    effect.update(id="0FDB786D-A9A9-4ED7-9964-AC6954FB441A",display="rgbcurve")
    params=[]
    for prefix in "rgby":
        end=.5 if prefix=="r" else 1
        for suffix,points in (("Knots",[(0,0),(1,end)]),
                              ("Knot_First_Controls",[(1/3,end/3)]),
                              ("Knot_Second_Controls",[(2/3,end*2/3)])):
            params.append({"name":prefix+suffix,"fxParam":{"paramType":6,"unValue":json.dumps(
                [{"_time":x,"_value":y} for x,y in points])}})
    effect["paramList"]=params
    fields["effectChainList"][1]["effectList"].append(effect)
    return fields


@pytest.mark.parametrize("kind",["image","video"])
def test_filmora_rgb_curve_order_through_native_clip(tmp_path,kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    original,media=fixture(tmp_path)
    with Image.new("RGB",(32,32),(100,100,100)) as image:
        if kind=="image":
            image.save(media["image"])
        else:
            try:
                ffmpeg,_=binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"]=tmp_path/"rgbcurve.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
                            "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*3,check=True,timeout=30)
    source=tmp_path/"curve.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(rgb_curve_fields())
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,color_profile="global-sdr-controls").blockers
    plan=adapter.compile(source,media,color_profile="global-sdr-controls",tone_curve_profile="rgby-bezier-luma")
    assert not plan.blockers
    out=tmp_path/"curve-native"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((5,5))[:3]==(89,178,178)
                assert "red" in comp.frame_reports()["filmora-clip-0"]["source_tone_curves"]["channels"]
    finally:
        comp.close()


def test_filmora_bezier_curve_preserves_order_and_rejects_bad_parameters():
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    from framerudiments.project_importers.filmora_rgbcurve import rgb_curve_candidate
    fields=rgb_curve_fields()
    effects=fields["effectChainList"][1]["effectList"]
    effects.reverse()
    assert default_basic_candidate(fields,color_profile="global-sdr-controls",tone_curve_profile="rgby-bezier-luma")["source_effect_order"] == ["tone_curves", "color_correction"]
    effects.append(effects[-1])
    with pytest.raises(ValueError,match="order"):
        default_basic_candidate(fields,color_profile="global-sdr-controls",tone_curve_profile="rgby-bezier-luma")
    effects.pop()
    curve=effects[0]
    curve["paramList"][0]["fxParam"]["unValue"]='[{"_time":0,"_value":0},{"_time":0,"_value":1}]'
    with pytest.raises(ValueError,match="monotone"):
        rgb_curve_candidate(curve)


def hue_curve_fields():
    from copy import deepcopy
    fields=default_basic_clip_fields()
    effect=deepcopy(fields["effectChainList"][0]["effectList"][0])
    effect.update(id="video/effect/curvecolor",display="CurveColor")
    effect["paramList"]=[{"name":"ICurveColor","fxParam":{"paramType":0}} for _ in range(4)]
    effect["paramList"].append({"name":"ICurveColor","fxParam":{"paramType":15,"unValue":"curve_color"}})
    data=[]
    for name in ("Hue2Hue","Hue2Sat","Hue2Lum","Lum2Sat","Sat2Sat","Sat2Lum"):
        span=360 if name.startswith("Hue") else 1 if name.startswith("Lum") else .5
        ymin,ymax=(-180,180) if name=="Hue2Hue" else (0,2)
        curve={"curveType":1,"xLBound":0,"xUBound":span,"xStep":1,"yLBound":ymin,"yUBound":ymax,
               "yStep":1,"selectedPointIdx":-1,"points":[],"leftCtrlPoints":[],"rightCtrlPoints":[]}
        if name=="Hue2Hue":
            curve.update(points=[{"pos":0,"val":60},{"pos":180,"val":60}],
                         leftCtrlPoints=[{"pos":-90,"val":60},{"pos":90,"val":60}],
                         rightCtrlPoints=[{"pos":90,"val":60},{"pos":270,"val":60}])
        elif not name.startswith("Hue"):
            curve.update(points=[{"pos":0,"val":1},{"pos":span,"val":1}],
                         leftCtrlPoints=[{"pos":-span/2,"val":1},{"pos":span/2,"val":1}],
                         rightCtrlPoints=[{"pos":span/2,"val":1},{"pos":span,"val":1}])
        data.append({"ICurveColor::"+name:json.dumps(curve)+"\0"})
    effect["curve_color"]=data
    fields["effectChainList"].insert(1,{"name":"Color","effectList":[effect]})
    return fields


@pytest.mark.parametrize("kind",["image","video"])
def test_filmora_hue_curve_through_native_clip(tmp_path,kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    original,media=fixture(tmp_path)
    with Image.new("RGB",(32,32),(255,0,0)) as image:
        if kind=="image":
            image.save(media["image"])
        else:
            try:
                ffmpeg,_=binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"]=tmp_path/"hue.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
                            "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*3,check=True,timeout=30)
    source=tmp_path/"hue.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(hue_curve_fields())
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,hue_curve_profile="six-cross-hsl-bezier")
    assert not plan.blockers
    out=tmp_path/"native-hue"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((5,5))[:3]==(255,255,0)
                assert "hue_hue" in comp.frame_reports()["filmora-clip-0"]["source_hue_curves"]["channels"]
    finally:
        comp.close()


def test_filmora_hue_curve_metadata_preserves_order_and_rejects_bad_payload():
    from framerudiments.project_importers.filmora_huecurve import hue_curve_candidate
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    fields=hue_curve_fields()
    effect=fields["effectChainList"][1]["effectList"][0]
    assert len(hue_curve_candidate(effect)["curve_sha256"])==6
    fields["effectChainList"][1]["effectList"].insert(0,rgb_curve_fields()["effectChainList"][1]["effectList"][-1])
    assert default_basic_candidate(fields,hue_curve_profile="six-cross-hsl-bezier",tone_curve_profile="rgby-bezier-luma")["source_effect_order"] == ["tone_curves", "hue_curves"]
    row=effect["curve_color"][0]
    key=next(iter(row))
    row[key]=row[key][:-1]
    with pytest.raises(ValueError,match="null-terminated"):
        hue_curve_candidate(effect)



def sharpen_fields(amount=-100):
    from copy import deepcopy
    from framerudiments.project_importers.filmora_sharpen import SHARPEN_ID, WHEEL_ID, MATCH_ID
    fields = default_basic_clip_fields()
    effect = deepcopy(fields["effectChainList"][0]["effectList"][0])
    effect.update(id=SHARPEN_ID, display="Sharpen",
                  paramList=[{"name": "amount", "fxParam": {"paramType": 3, "unValue": amount}}])
    wheel = deepcopy(effect)
    wheel.update(id=WHEEL_ID, display="ColorWheel",
                 paramList=[{"name": "version", "fxParam": {"paramType": 5, "unValue": 1}}])
    match = deepcopy(effect)
    match.update(id=MATCH_ID, display="matchcolorV2", enable=False,
                 paramList=[{"name": f"f{i}", "fxParam": {"paramType": 3, "unValue": i/3}} for i in range(9)])
    fields["effectChainList"].insert(1, {"name": "Color", "effectList": [effect, wheel, match]})
    return fields


@pytest.mark.parametrize("kind", ["image", "video"])
def test_filmora_sharpen_through_native_clip(tmp_path, kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor

    original, media = fixture(tmp_path)
    with Image.new("RGB", (32, 32), (80, 80, 80)) as image:
        image.putpixel((15, 15), (100, 100, 100))
        if kind == "image":
            image.save(media["image"])
        else:
            try:
                ffmpeg, _ = binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"] = tmp_path/"sharpen.mkv"
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", "32x32", "-r", "25", "-i", "pipe:0", "-c:v", "ffv1", "-threads", "1",
                            str(media["image"])], input=image.tobytes()*3, check=True, timeout=30)
    source = tmp_path/"sharpen.wfp"
    with ZipFile(original) as src, ZipFile(source, "w") as dst:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("timeline.wesproj"):
                doc = json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(sharpen_fields())
                raw = json.dumps(doc)
            dst.writestr(name, raw)
    adapter = importer_for(source)
    assert adapter.compile(source, media).blockers
    plan = adapter.compile(source, media, sharpen_profile="signed-binomial-sharpen")
    assert not plan.blockers
    out = tmp_path/"native-sharpen"
    publish(plan, out)
    comp = Compositor(Project.load(out/"project.json"), layer_cache=False)
    try:
        for n in (0, 1, 0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((15, 15))[:3] == (85, 85, 85)
                assert comp.frame_reports()["filmora-clip-0"]["source_sharpen"] == {"strength": -1}
    finally:
        comp.close()


def test_sharpen_candidate_rejects_unmapped_and_preserves_source_order():
    from framerudiments.project_importers.filmora_sharpen import sharpen_candidate
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    fields = sharpen_fields(1)
    effects = fields["effectChainList"][1]["effectList"]
    candidate = default_basic_candidate(fields, sharpen_profile="signed-binomial-sharpen")
    assert candidate["sharpen"]["native"] == {"strength": .01}
    assert len(candidate["inactive_color"]) == 2
    effects[0]["enable"] = False
    assert sharpen_candidate(effects[0])["native"] == {"strength": 0}
    effects[2]["enable"] = True
    with pytest.raises(ValueError, match="match parameters"):
        sharpen_candidate(effects[2])
    effects[2]["enable"] = False
    effects[1]["paramList"].append({"name": "gain_red", "fxParam": {"paramType": 3, "unValue": 1}})
    with pytest.raises(ValueError, match="wheel parameters"):
        sharpen_candidate(effects[1])
    effects[1]["paramList"].pop()
    effects[:] = [effects[1], effects[0], effects[2]]
    assert default_basic_candidate(fields, sharpen_profile="signed-binomial-sharpen")["source_effect_order"] == ["source_sharpen"]



def wheel_fields():
    fields = sharpen_fields(0)
    wheel = fields["effectChainList"][1]["effectList"][1]
    for name, value in {"lightness": -1, "red": -1.77, "green": -.67, "blue": -.56,
                        "hue": 184.6, "saturation": .773}.items():
        wheel["paramList"].append({"name": "gain_"+name, "fxParam": {"paramType":3, "unValue":value}})
    return fields


@pytest.mark.parametrize("kind", ["image","video"])
def test_filmora_wheel_through_native_clip(tmp_path, kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.color_wheels import color_wheels
    from framerudiments.project_importers.filmora_wheels import wheel_candidate, PROFILE

    original, media = fixture(tmp_path)
    fields = wheel_fields()
    wheel = wheel_candidate(fields["effectChainList"][1]["effectList"][1])
    assert wheel["native"]["gain"]["exposure"] == -1
    with Image.new("RGB",(32,32),(202,221,230)) as image:
        with image.convert("RGBA") as rgba, color_wheels(rgba,wheel["native"]) as graded:
            expect = graded.getpixel((15,15))[:3]
        assert expect != image.getpixel((15,15))
        if kind == "image":
            image.save(media["image"])
        else:
            try:
                ffmpeg, _ = binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"] = tmp_path/"wheel.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*3,check=True,timeout=30)
    source=tmp_path/"wheel.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,sharpen_profile="signed-binomial-sharpen").blockers
    plan=adapter.compile(source,media,sharpen_profile="signed-binomial-sharpen",wheel_profile=PROFILE)
    assert not plan.blockers
    out=tmp_path/"native-wheel"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((15,15))[:3]==expect
                assert comp.frame_reports()["filmora-clip-0"]["source_color_wheels"]==wheel["native"]
    finally:
        comp.close()


def test_wheel_candidate_strict():
    from framerudiments.project_importers.filmora_wheels import wheel_candidate
    effect=wheel_fields()["effectChainList"][1]["effectList"][1]
    effect["enable"]=False
    assert wheel_candidate(effect)["native"]=={}
    effect["paramList"][1]["fxParam"]["unValue"]=99
    with pytest.raises(ValueError,match="outside"):
        wheel_candidate(effect)
    effect["paramList"].pop()
    with pytest.raises(ValueError,match="wheel parameters"):
        wheel_candidate(effect)



def hdr_fields():
    from copy import deepcopy
    from framerudiments.project_importers.filmora_hdr import HDR_ID, PRIMARY, DEFAULT_THRESHOLDS, DEFAULT_DIRECTIONS
    fields=sharpen_fields(0)
    tail=deepcopy(fields["effectChainList"][1]["effectList"][0])
    tail.pop("paramList")
    glob={"exposure":0,"saturation":1,"colorAngle":0,"colorStrength":0}
    zones=[]
    lows=(-6,-2.5,-1,-6,-1,1.5)
    highs=(-1.5,1,6,1.5,4,6)
    for i,(lo,hi,threshold,direction) in enumerate(zip(lows,highs,DEFAULT_THRESHOLDS,DEFAULT_DIRECTIONS)):
        zones.append({"zoneId":i,"defaultLumUpperLimit":threshold,"defaultCurveDirection":direction,
                      "doShow":False,"lumLow":lo,"lumHigh":hi,"lumUpperLimit":threshold,"falloff":.2,
                      "curveDirection":direction,**glob})
    zones[3].update(exposure=1,colorAngle=105,colorStrength=.5,saturation=1.4)
    tail.update(id=HDR_ID,display="HDRColor",hdr_color=json.dumps({"primaryColorAdjust":PRIMARY,
                "globalColorWheel":glob,"zoneGraph":zones})+"\0")
    fields["effectChainList"][1]["effectList"].append(tail)
    return fields


@pytest.mark.parametrize("kind",["image","video"])
def test_filmora_hdr_through_native_clip(tmp_path,kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.zone_grade import zone_grade
    from framerudiments.project_importers.filmora_hdr import hdr_candidate, PROFILE
    original,media=fixture(tmp_path)
    fields=hdr_fields()
    grade=hdr_candidate(fields["effectChainList"][1]["effectList"][-1])
    assert len(grade["native"]["zones"])==6
    with Image.new("RGB",(32,32),(120,145,170)) as image:
        with image.convert("RGBA") as rgba, zone_grade(rgba,grade["native"]) as graded:
            expect=graded.getpixel((15,15))[:3]
        assert expect!=image.getpixel((15,15))
        if kind=="image":
            image.save(media["image"])
        else:
            try:
                ffmpeg,_=binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"]=tmp_path/"hdr.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*3,check=True,timeout=30)
    source=tmp_path/"hdr.wfp"
    with ZipFile(original) as src, ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,sharpen_profile="signed-binomial-sharpen").blockers
    plan=adapter.compile(source,media,sharpen_profile="signed-binomial-sharpen",hdr_profile=PROFILE)
    assert not plan.blockers
    out=tmp_path/"native-hdr"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((15,15))[:3]==expect
                assert comp.frame_reports()["filmora-clip-0"]["source_zone_grade"]==grade["native"]
    finally:
        comp.close()


def test_hdr_schema_strict():
    from framerudiments.project_importers.filmora_hdr import hdr_candidate
    effect=hdr_fields()["effectChainList"][1]["effectList"][-1]
    original=effect["hdr_color"]
    effect["hdr_color"]=original[:-1]
    with pytest.raises(ValueError,match="NUL"):
        hdr_candidate(effect)
    decoded=json.loads(original[:-1])
    decoded["primaryColorAdjust"]["hue"]=1
    effect["hdr_color"]=json.dumps(decoded)+"\0"
    with pytest.raises(ValueError,match="primary"):
        hdr_candidate(effect)
    decoded["primaryColorAdjust"]["hue"]=0
    decoded["zoneGraph"][0]["doShow"]=True
    effect["hdr_color"]=json.dumps(decoded)+"\0"
    with pytest.raises(ValueError,match="zone schema"):
        hdr_candidate(effect)



def clip_optics_fields():
    import base64
    from copy import deepcopy
    from framerudiments.project_importers.filmora_effects import HUE_ID,RGB_ID
    fields=default_basic_clip_fields()
    effect=deepcopy(fields["effectChainList"][0]["effectList"][0])
    def plugin(eid,display,rid,name,params):
        e=deepcopy(effect)
        e.update(id=eid,display=display,paramList=params)
        def ud(key,data):
            return {"key":key,"size":len(data),"data":base64.b64encode(data).decode()}
        e["userData"]=[v for v in e["userData"] if v["key"]==3]
        e["userData"] += [ud(7,b"\0"),ud(12,json.dumps({"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,
                        "res_type":3,"name":name,"user_string":{}}).encode()),ud(50,display.encode())]
        return e
    def param(name,kind,value):
        return {"name":name,"fxParam":{"paramType":kind,"unValue":value}}
    hue=plugin(HUE_ID,"HueShift",38919,"Hue_Shift",[param("Hue",5,50)])
    offset=plugin(RGB_ID,"RGB Split",1872806,"RGB_Split",
                  [param("Red_Offset",3,25),param("Green_Offset",3,0),param("Blue_Offset",3,0)])
    disabled=deepcopy(offset)
    disabled["enable"]=False
    disabled["id"]="test-unknown-disabled"
    fields["effectChainList"]=[c for c in fields["effectChainList"] if c["name"]!="Effect"]
    fields["effectChainList"].append({"name":"Effect","effectList":[offset,disabled,hue]})
    return fields


@pytest.mark.parametrize("kind",["image","video"])
def test_filmora_static_optics_through_native_clip(tmp_path,kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_effects import PROFILE, effect_candidate
    from framerudiments.optics import render
    original,media=fixture(tmp_path)
    fields=clip_optics_fields()
    effects=fields["effectChainList"][-1]["effectList"]
    stages=[c["native"] for e in effects if (c:=effect_candidate(e,(32,32)))["native"]]
    assert len(stages)==2
    with Image.new("RGB",(32,32),(80,80,80)) as image:
        image.putpixel((6,15),(200,30,20))
        with image.convert("RGBA") as rgba, render(rgba,stages[0]) as a,render(a,stages[1]) as b:
            expect=b.getpixel((14,15))[:3]
        if kind=="image":
            image.save(media["image"])
        else:
            try:
                ffmpeg,_=binaries()
            except ValueError:
                pytest.skip("FFmpeg and FFprobe required")
            media["image"]=tmp_path/"optics.mkv"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*3,check=True,timeout=30)
    source=tmp_path/"optics.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,effects_profile=PROFILE)
    assert not plan.blockers
    out=tmp_path/"native-optics"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((14,15))[:3]==expect
                assert comp.frame_reports()["filmora-clip-0"]["clip_optics"]==stages
    finally:
        comp.close()


def test_effect_unknown_active_or_animation_remains_blocked():
    from framerudiments.project_importers.filmora_effects import effect_candidate
    effects=clip_optics_fields()["effectChainList"][-1]["effectList"]
    disabled=effects[1]
    assert effect_candidate(disabled,(32,32))["native"] is None
    disabled["enable"]=True
    with pytest.raises(ValueError,match="requires mapping"):
        effect_candidate(disabled,(32,32))
    hue=effects[-1]
    hue["paramMapList"]=[{"key":5,"name":"Hue","keyFrame":{"parameter":"{}"}}]
    with pytest.raises(ValueError,match="animated"):
        effect_candidate(hue,(32,32))



def animated_optics_fields():
    fields=clip_optics_fields()
    hue=fields["effectChainList"][-1]["effectList"][-1]
    hue["paramList"]=[{"name":"Hue","fxParam":{"paramType":5,"unValue":0}}]
    payload={"Version":3,"ParameterType":1,"_minVal":-100,"_maxVal":100,"_baseRatio":1,
        "keyframeSets":[{"_time":0,"_value":0,"Interpolation":1,"_rightDerivative":1250},
                           {"_time":.04,"_value":50,"Interpolation":1,"_leftDerivative":1250},
                           {"_time":.08,"_value":50,"Interpolation":1}],"MD5":"a"*32}
    hue["paramMapList"]=[{"key":5,"name":"Hue","keyFrame":{"parameter":json.dumps(payload)}}]
    # Only the hue effect here: exact frame differences must not be caused
    # by a second static operator.
    fields["effectChainList"][-1]["effectList"]=[hue]
    return fields


@pytest.mark.parametrize("kind",["image","video"])
def test_filmora_animated_optics_seek_and_cache(tmp_path,kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_effects import ANIMATED_PROFILE,PROFILE
    original,media=fixture(tmp_path)
    fields=animated_optics_fields()
    if kind=="video":
        try:
            ffmpeg,_=binaries()
        except ValueError:
            pytest.skip("FFmpeg and FFprobe required")
        media["image"]=tmp_path/"animated-optics.mkv"
        # One decoded frame spans both output samples, so the source-frame
        # cache cannot accidentally stand in for the changed optical state.
        with Image.new("RGB",(32,32),"red") as image:
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","10","-i","pipe:0","-c:v","ffv1","-threads","1",
                            str(media["image"])],input=image.tobytes()*2,check=True,timeout=30)
    source=tmp_path/"animated-optics.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,effects_profile=PROFILE).blockers
    plan=adapter.compile(source,media,effects_profile=ANIMATED_PROFILE)
    assert not plan.blockers
    out=tmp_path/"native-animated-optics"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n,expected in [(0,(255,0,0)),(1,(0,252,255)),(0,(255,0,0))]:
            with comp.frame(n)[0] as image:
                assert image.getpixel((15,15))[:3]==expected
                report=comp.frame_reports()["filmora-clip-0"]
                assert report["source_frame"]==0
                assert report["sampled_clip_optics"][0]["optic_hue_turns"]==n*.5
                assert report["clip_optics_times"]==["0" if n==0 else "1/25"]
    finally:
        comp.close()


def test_optical_curve_missing_nonflat_tangent_rejected():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE
    effect=animated_optics_fields()["effectChainList"][-1]["effectList"][0]
    row=effect["paramMapList"][0]["keyFrame"]
    payload=json.loads(row["parameter"])
    payload["keyframeSets"][2]["_value"]=25
    row["parameter"]=json.dumps(payload)
    with pytest.raises(ValueError,match="Missing optical tangent"):
        effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)
    payload["keyframeSets"][2]["_value"]=50
    payload["keyframeSets"][2]["Interpolation"]=15
    row["parameter"]=json.dumps(payload)
    with pytest.raises(ValueError,match="interpolation"):
        effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)



def grid_probe(count=2,fps=25,width=32,height=32):
    return {"streams":[{"codec_type":"video","width":width,"height":height,
        "r_frame_rate":f"{fps}/1","avg_frame_rate":f"{fps}/1","start_pts":0,
        "time_base":f"1/{fps*1000}","duration_ts":count*1000,"nb_frames":str(count)}]}


@pytest.mark.parametrize("ticks,count",[(2836400000,17018),(2599833334,15600)])
def test_observed_reference_frame_grid_counts(ticks,count):
    from framerudiments.project_importers.reference import frame_grid_candidate
    inventory={"duration_ticks":ticks,"ticks_per_second":10000000,"fps":[60,1],"resolution":[3840,2160]}
    grid=frame_grid_candidate(inventory,grid_probe(count,60,3840,2160))
    assert grid["reference_frame_count"]==count
    assert grid["authored_duration_ticks"]==ticks
    assert grid["status"]=="metadata-only-output-parity-unverified"


@pytest.mark.parametrize("changes",[{"nb_frames":"4"},{"nb_frames":True},{"nb_frames":2.5},
    {"duration_ts":1999},{"start_pts":1},{"avg_frame_rate":"24/1"},{"r_frame_rate":"50/1"},{"width":64}])
def test_reference_grid_rejects_unrelated_or_inexact_video(changes):
    from framerudiments.project_importers.reference import frame_grid_candidate
    inv={"duration_ticks":1000000,"ticks_per_second":10000000,"fps":[25,1],"resolution":[32,32]}
    probe=grid_probe()
    probe["streams"][0].update(changes)
    with pytest.raises(ValueError,match="Reference"):
        frame_grid_candidate(inv,probe)


@pytest.mark.parametrize("kind",["image","video"])
def test_reference_floor_grid_preserves_authored_clock(tmp_path,monkeypatch,kind):
    import subprocess
    from fractions import Fraction
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers import reference as refmod
    # Programme is 2.5 frames, reference is exactly 2. Audio stays 4800 samples.
    original,media=fixture(tmp_path)
    with wave.open(str(media["sound"]),"wb") as stream:
        stream.setparams((1,2,48000,0,"NONE","not compressed"))
        stream.writeframes(bytes(2*4800))
    if kind=="video":
        try:
            ffmpeg,_=binaries()
        except ValueError:
            pytest.skip("FFmpeg and FFprobe required")
        media["image"]=tmp_path/"grid.mkv"
        with Image.new("RGB",(32,32),"red") as image:
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                            "-s","32x32","-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
                           input=image.tobytes()*4,check=True,timeout=30)
    source=tmp_path/"grid.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("project_info.json"):
                d=json.loads(raw)
                d["project_timeline_duration"]=1000000
                raw=json.dumps(d)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                for track in d["timelineInfos"][0]["trackInfos"]:
                    track["clipList"][0].update(tlEnd=1000000,outPoint=1000000)
                raw=json.dumps(d)
            dst.writestr(name,raw)
    reference=tmp_path/"reference.mp4"
    reference.write_bytes(b"synthetic-metadata-fixture")
    monkeypatch.setattr(refmod,"reference_metadata",lambda p,ffprobe:grid_probe())
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,frame_grid_reference=reference)
    assert not plan.blockers
    assert plan.project["output_frame_count"]==2
    assert plan.project["audio"]["end_sample"]==4800
    assert plan.project["layers"][0]["timeline_end"]==1000000
    out=tmp_path/"native-grid"
    receipt=publish(plan,out)
    assert receipt["inventory"]["frame_grid_candidate"]["reference_frame_count"]==2
    project=Project.load(out/"project.json")
    assert project.frame_count==2 and project.duration==Fraction(1,10)
    comp=Compositor(project,layer_cache=False)
    try:
        for frame in (0,1):
            with comp.frame(frame)[0] as image:
                assert image.getpixel((15,15))[:3]==(255,0,0)
                assert comp.frame_reports()["filmora-clip-0"]["source_time"]==str(Fraction(frame,25))
        with pytest.raises(ValueError):
            comp.frame(2)
    finally:
        comp.close()


def test_native_explicit_output_frame_count_is_bounded(tmp_path):
    from framerudiments.project import Project
    source,media=fixture(tmp_path)
    plan=importer_for(source).compile(source,media)
    assert not plan.blockers
    document=plan.project
    assert Project(document,tmp_path).frame_count==2
    for count,reason in [(4,"test"),(1,""),(True,"test")]:
        with pytest.raises(ValueError):
            Project({**document,"output_frame_count":count,"output_frame_count_reason":reason},tmp_path)
    project=Project({**document,"output_frame_count":3,"output_frame_count_reason":"reference"},tmp_path)
    assert project.frame_count==3
    assert project.end_sample==3840



@pytest.mark.parametrize("count",[1,3])
def test_native_explicit_grid_encoding_preserves_audio(tmp_path,count):
    import subprocess
    from fractions import Fraction
    from framerudiments.encoding import binaries,command,verify
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    try:
        ffmpeg,ffprobe=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    source,media=fixture(tmp_path)
    plan=importer_for(source).compile(source,media)
    assert not plan.blockers
    project=Project({**plan.project,"output_frame_count":count,
                     "output_frame_count_reason":"synthetic reference frame grid"},tmp_path)
    assert project.duration==Fraction(2,25)
    comp=Compositor(project,layer_cache=False)
    frames=[]
    try:
        for frame in range(count):
            with comp.frame(frame)[0] as image,image.convert("RGB") as rgb:
                frames.append(rgb.tobytes())
    finally:
        comp.close()
    target=tmp_path/"encoded-grid.mp4"
    subprocess.run(command(project,target,ffmpeg,preset="ultrafast"),input=b"".join(frames),
                   check=True,timeout=30,capture_output=True)
    receipt=verify(target,project,ffmpeg,ffprobe)
    assert receipt["full_decode"]=="passed"
    audio=next(x for x in receipt["probe"]["streams"] if x["codec_type"]=="audio")
    assert int(audio["duration_ts"])*Fraction(audio["time_base"])==project.duration



def test_explicit_grid_temporal_supersampling_preserves_video_domain(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.super_sampling import output_sample_count
    source,media=fixture(tmp_path)
    plan=importer_for(source).compile(source,media)
    assert not plan.blockers
    for count in (1,3):
        project=Project({**plan.project,"output_frame_count":count,"output_frame_count_reason":"synthetic",
                         "render_quality":{"enabled":True,"spatial_scale":1,"temporal_samples":2,"antialias":0}},tmp_path)
        assert output_sample_count(project,2)==2*count
        comp=Compositor(project,layer_cache=False)
        try:
            with comp.frame(count-1)[0] as image:
                assert image.getpixel((15,15))[:3]==((255,0,0) if count==1 else (0,0,0))
        finally:
            comp.close()



def compound_fixture(tmp_path,*,bad_speed=False,bad_effect=False,parent_chain=None,parent_fill=None,parent_speed=None,nested_audio_speed=None,parent_audio_speed=None,middle_audio_speed=None):
    original,media=fixture(tmp_path)
    import struct
    for name,color in (("red","red"),("blue","blue")):
        path=tmp_path/(name+".png")
        Image.new("RGB",(32,32),color).save(path)
        media[name]=path
    path=tmp_path/"nested.wav"
    with wave.open(str(path),"wb") as stream:
        stream.setparams((1,2,48000,0,"NONE","not compressed"))
        stream.writeframes(struct.pack("<h",1000)*5760)
    media["nested-audio"]=path
    def media_clip(kind,uid,begin,end):
        return {"thisUId":uid,"type":kind,"sourceUuid":uid,"filename":"/not-followed",
            "streamId":kind-1,"tlBegin":begin,"tlEnd":end,"inPoint":0,"outPoint":end-begin,"effectChainList":[]}
    def compound(role,target,begin,end,trim,out):
        return {"thisUId":f"compound-{target}-{role}","type":6 if role==1 else 16,"timelineId":target,
            "tlBegin":begin,"tlEnd":end,"inPoint":trim,"outPoint":out,"effectChainList":[],
            **({"isSourceMode":True,"isAudio":0} if role==1 else {"streamId":1})}
    source=tmp_path/"compound.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                root=d["timelineInfos"][0]
                parent=compound(1,2,200000,800000,200000,800000)
                if parent_chain is not None:
                    parent["effectChainList"]=parent_chain
                if parent_fill is not None:
                    parent.update(parent_fill)
                if parent_speed is not None:
                    parent["speed"]=parent_speed
                if bad_speed:
                    parent["speed"]={"reverse":True}
                if bad_effect:
                    parent["effectChainList"]=[{"name":"Effect","effectList":[{"id":"unknown"}]}]
                root["trackInfos"][0]["clipList"]=[parent]
                parent_audio=compound(2,2,200000,800000,200000,800000)
                if parent_audio_speed is not None:
                    parent_audio["speed"]=parent_audio_speed
                root["trackInfos"][1]["clipList"].append(parent_audio)
                # Second sequence wraps a third, keeping local clip clocks.
                middle={"timelineId":2,"type":0,"trackInfos":[
                    {"trackType":1,"clipList":[compound(1,3,0,1200000,0,1200000)]},
                    {"trackType":2,"clipList":[compound(2,3,0,1200000,0,1200000)]}]}
                if middle_audio_speed is not None:
                    middle["trackInfos"][1]["clipList"][0]["speed"]=middle_audio_speed
                child={"timelineId":3,"type":0,"trackInfos":[
                    {"trackType":1,"clipList":[media_clip(1,"red",0,400000),media_clip(1,"blue",400000,1200000)]},
                    {"trackType":2,"clipList":[media_clip(2,"nested-audio",0,1200000)]}]}
                if nested_audio_speed is not None:
                    child["trackInfos"][1]["clipList"][0]["speed"]=nested_audio_speed
                d["timelineInfos"]=[root,middle,child]
                d.update(currentTimelineId=1,productName="Filmora",projectName="synthetic compound",
                         projectVersion="6, 11, 101, 21",serializationVersion="28",serialNumber=1)
                raw=json.dumps(d)
            dst.writestr(name,raw)
    return source,media


def test_compound_importer_native_visual_and_neutral_audio(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_compound import PROFILE
    source,media=compound_fixture(tmp_path)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,nested_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    layer=plan.project["layers"][0]
    assert layer["type"]=="timeline-group"
    assert layer["source_in"]==200000 and layer["layers"][0]["type"]=="timeline-group"
    entries=plan.audio_mix["clips"]
    assert len(entries)==2
    nested=next(c for c in entries if c["timeline_start_sample"]==960)
    assert nested["source_start_sample"]==960 and nested["sample_count"]==2880
    assert len(plan.inventory["project_profile_candidate"]["compound_occurrences"])==4
    out=tmp_path/"native-compound"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for frame,expected in [(0,(0,0,0)),(1,(0,0,255)),(0,(0,0,0))]:
            with comp.frame(frame)[0] as image:
                assert image.getpixel((15,15))[:3]==expected
                if frame:
                    assert comp.frame_reports()["filmora-clip-0"]["source_time"]=="1/25"
    finally:
        comp.close()
    # The native PCM mix receipt independently preserves exact sample placement.
    assert (out/"audio-mix.wav").is_file()


@pytest.mark.parametrize("options,reason",[({"bad_speed":True},"speed"),({"bad_effect":True},"effect")])
def test_compound_importer_blocks_unknown_parent(tmp_path,options,reason):
    from framerudiments.project_importers.filmora_compound import PROFILE
    source,media=compound_fixture(tmp_path,**options)
    plan=importer_for(source).compile(source,media,nested_profile=PROFILE)
    assert plan.project is None and any(reason.lower() in b.lower() for b in plan.blockers)

@pytest.mark.parametrize("animated",[False,True])
def test_compound_importer_maps_explicit_parent_grade(tmp_path,animated):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_compound import PROFILE
    from framerudiments.project_importers.filmora_color import ANIMATED_PROFILE
    chains=global_color_fields()["effectChainList"]
    if animated:
        effect=chains[1]["effectList"][0]
        effect["paramList"][-1]["fxParam"]["unValue"]=0
        raw='{"Version":3,"ParameterType":0,"keyframeSets":[{"_time":0.0,"Interpolation":1,'             '"_value":0.0,"_rightDerivative":2500.0},{"_time":0.02000000,"Interpolation":1,'             '"_value":50.0,"_leftDerivative":2500.0}],"MD5":"0123456789abcdef0123456789abcdef"}'
        effect["paramMapList"]=[{"key":3,"name":"u_brightness","keyFrame":{"parameter":raw}}]
    source,media=compound_fixture(tmp_path,parent_chain=chains)
    for name in ("red","blue"):
        with Image.new("RGB",(32,32),(100,100,100)) as image:
            image.save(media[name])
    adapter=importer_for(source)
    assert adapter.compile(source,media,nested_profile=PROFILE).blockers
    plan=adapter.compile(source,media,nested_profile=PROFILE,
                         color_profile=ANIMATED_PROFILE if animated else "global-sdr-controls")
    assert not plan.blockers,plan.blockers
    layer=plan.project["layers"][0]
    assert layer["type"]=="timeline-group"
    assert ("color_animation" in layer)==animated
    out=tmp_path/"native-graded-compound"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((15,15))[:3]==(178,178,178)
            report=comp.frame_reports()["filmora-clip-0"]
            assert report["source_color_correction"]=={"brightness":.5}
            assert report["color_animation_time"]==("1/50" if animated else None)
    finally:
        comp.close()

def test_compound_importer_explicit_background_candidate(tmp_path,capsys):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_compound import PROFILE,BACKGROUND_PROFILE
    source,media=compound_fixture(tmp_path,parent_fill={"backgroundFillEnable":True,
        "backgroundFillType":2,"backgroundFillBluredness":20})
    adapter=importer_for(source)
    assert adapter.compile(source,media,nested_profile=PROFILE).blockers
    assert adapter.compile(source,media,compound_background_profile=BACKGROUND_PROFILE).blockers
    plan=adapter.compile(source,media,nested_profile=PROFILE,compound_background_profile=BACKGROUND_PROFILE)
    assert not plan.blockers,plan.blockers
    layer=plan.project["layers"][0]
    assert layer["canvas_fill"]=={"mode":"source-blur","radius":20,"matte":"#000000"}
    receipt=next(r for r in plan.inventory["project_profile_candidate"]["compound_occurrences"]
                 if r["parent"]==1 and r["role"]=="visual")
    assert receipt["parent_profile"]["background_fill"]["output_parity"]=="unverified"
    out=tmp_path/"native-background-compound"
    from framerudiments.project_importers.__main__ import main
    media_map=tmp_path/"compound-media-map.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),
                 "--nested-profile",PROFILE,"--compound-background-profile",BACKGROUND_PROFILE])==0
    assert json.loads(capsys.readouterr().out)["output_parity"]=="unverified"
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((15,15))[:3]==(0,0,255)
            assert comp.frame_reports()["filmora-clip-0"]["canvas_fill"]["radius"]==20
    finally:
        comp.close()


@pytest.mark.parametrize("change",[{"backgroundFillType":1},{"backgroundFillBluredness":21},
    {"backgroundFillEnable":1},{"backgroundFillEnable":False},{"backgroundFillType":2.0}])
def test_compound_background_candidate_refuses_other_payloads(change):
    from framerudiments.project_importers.filmora_compound import compound_background_candidate,BACKGROUND_PROFILE
    payload={"backgroundFillEnable":True,"backgroundFillType":2,"backgroundFillBluredness":20,**change}
    with pytest.raises(ValueError):
        compound_background_candidate(payload,BACKGROUND_PROFILE)

def halation_effect():
    import base64
    from framerudiments.project_importers.filmora_effects import HALATION_ID
    effect=clip_optics_fields()["effectChainList"][-1]["effectList"][0]
    effect.update(id=HALATION_ID,display="Halation",paramList=[
        {"name":name,"fxParam":{"paramType":5,"unValue":value}}
        for name,value in (("Radius",4),("Color",-16711936),("Glow",100),("Intensity",0))])
    def ud(key,data):
        return {"key":key,"size":len(data),"data":base64.b64encode(data).decode()}
    effect["userData"]=[v for v in effect["userData"] if v["key"] in (3,7)]
    effect["userData"] += [ud(12,json.dumps({"id":34845674,"infoType":7,"is_custom":0,"smart_resource":0,
        "res_type":3,"name":"Halation","user_string":{}}).encode()),ud(50,b"Halation")]
    payload={"Version":3,"ParameterType":1,"_minVal":-100,"_maxVal":100,"_baseRatio":1,
        "keyframeSets":[{"_time":0,"_value":0,"Interpolation":1,"_rightDerivative":2500},
                         {"_time":.04,"_value":100,"Interpolation":1,"_leftDerivative":2500}],"MD5":"a"*32}
    effect["paramMapList"]=[{"key":5,"name":"Intensity","keyFrame":{"parameter":json.dumps(payload)}}]
    return effect


def test_filmora_halation_native_candidate(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_effects import ANIMATED_PROFILE,PROFILE
    original,media=fixture(tmp_path)
    with Image.new("RGB",(32,32),"black") as image:
        image.paste("white",(12,12,20,20))
        image.save(media["image"])
    fields=clip_optics_fields()
    fields["effectChainList"][-1]["effectList"]=[halation_effect()]
    source=tmp_path/"halation.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,effects_profile=PROFILE).blockers
    plan=adapter.compile(source,media,effects_profile=ANIMATED_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"native-halation"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                r,g,b=image.getpixel((10,16))[:3]
                assert r==b==0
                assert (g>0)==bool(n)
                report=comp.frame_reports()["filmora-clip-0"]
                stage=report["sampled_clip_optics"][0]
                assert stage["optic_tint_green"]==1 and stage["optic_radius_px"]==4
                assert stage["optic_amount"]==n
                assert report["clip_optics_times"]==["1/25" if n else "0"]
    finally:
        comp.close()


def test_filmora_halation_refuses_nonopaque_packed_color():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE
    effect=halation_effect()
    next(p for p in effect["paramList"] if p["name"]=="Color")["fxParam"]["unValue"]=0x7fff0000
    with pytest.raises(ValueError,match="opaque"):
        effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)


def test_filmora_rgb_channel_exact_curve():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    effect=clip_optics_fields()["effectChainList"][-1]["effectList"][0]
    payload={"Version":3,"ParameterType":0,"keyframeSets":[
        {"_time":0,"_value":0,"Interpolation":1,"_rightDerivative":500},
        {"_time":.04,"_value":20,"Interpolation":1,"_leftDerivative":500}],"MD5":"b"*32}
    effect["paramMapList"]=[{"key":3,"name":"Red_Offset","keyFrame":{"parameter":json.dumps(payload)}}]
    native=effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)["native"]
    stack=ClipOpticalStack([native],(32,32))
    sampled,times=stack.sample(ClipClock(1000,0,80,0,80),Fraction(1,50),SimpleNamespace())
    assert times==["1/50"]
    assert sampled[0]["optic_red_offset"]==.1 and sampled[0]["optic_green_offset"]==0


def test_filmora_chromatic_fade_exact_curve():
    import base64
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,CHROMA_ID
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    effect=halation_effect()
    effect.update(id=CHROMA_ID,display="Chromatic Aberration",
                  paramList=[{"name":"Fade","fxParam":{"paramType":3,"unValue":0}}])
    resource=json.dumps({"id":38888,"infoType":7,"is_custom":0,"smart_resource":0,
        "res_type":3,"name":"Chromatic_Aberration","user_string":{}}).encode()
    effect["userData"]=[r for r in effect["userData"] if r["key"] in (3,7)]
    effect["userData"] += [{"key":k,"size":len(v),"data":base64.b64encode(v).decode()}
                          for k,v in ((12,resource),(50,b"Chromatic Aberration"))]
    payload={"Version":3,"ParameterType":0,"keyframeSets":[
        {"_time":0,"_value":0,"Interpolation":1,"_rightDerivative":25},
        {"_time":.04,"_value":1,"Interpolation":1,"_leftDerivative":25}],"MD5":"b"*32}
    effect["paramMapList"]=[{"key":3,"name":"Fade","keyFrame":{"parameter":json.dumps(payload)}}]
    native=effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)["native"]
    stack=ClipOpticalStack([native],(32,32))
    sampled,times=stack.sample(ClipClock(1000,0,80,0,80),Fraction(1,50),SimpleNamespace())
    assert times==["1/50"] and sampled[0]["optic_mix"]==.5

def subtitle_clip():
    source={"Version":1,"Start":0,"End":1000000,"Layout":{"Angle":0},
        "Templates":{"Base":{"Text":"sample style","TextData":[{"Basic":{"FontName":"Explicit font"}}]}},
        "AniTemplates":{"Base":{"effectList":[]}},"Items":[
            {"Start":0,"End":200000,"Content":"before trim","Layer":0,"Template":"Base","AniTemplate":"Base","UserData":"same"},
            {"Start":100000,"End":500000,"Content":"  exact  text\nline 2  ","Layer":0,"Template":"Base","AniTemplate":"Base","UserData":"same"},
            {"Start":400000,"End":1000000,"Content":"second lane","Layer":1,"Template":"Base","AniTemplate":"Base","UserData":"same"},
            {"Start":900000,"End":1000000,"Content":"after trim","Layer":0,"Template":"Base","AniTemplate":"Base","UserData":"same"}]}
    return {"type":22,"thisUId":"subtitle-fixture","tlBegin":100000,"tlEnd":700000,
        "inPoint":200000,"outPoint":800000,"subtitleSource":json.dumps(source),"effectChainList":[]}


def test_filmora_subtitle_exact_trim_and_text_privacy(tmp_path,capsys):
    from framerudiments.project_importers.filmora_subtitles import subtitle_source
    from framerudiments.project_importers.__main__ import main
    original,media=fixture(tmp_path)
    source=tmp_path/"subtitles.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"].append(subtitle_clip())
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"].append({
                    "type":8,"tlBegin":0,"tlEnd":200000,"inPoint":36000000000,"outPoint":36000200000,
                    "effectChainList":[{"name":"Effect","effectList":[{"id":"test-effect"}]}]})
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    row=subtitle_source(subtitle_clip())
    assert row["cue_count"]==4 and row["visible_cue_count"]==2
    assert row["same_lane_overlap_count"]==1
    assert [x["timeline_ticks"] for x in row["cues"]]==[None,[100000,400000],[300000,700000],None]
    assert "exact  text" not in json.dumps(row)
    inv=importer_for(source).inspect(source).inventory["subtitle_inventory"]
    assert inv["subtitle_track_count"]==1 and inv["effect_only_clip_count"]==1 and inv["cue_count"]==4
    assert "sample style" not in json.dumps(inv)
    out=tmp_path/"subtitles.json"
    assert main(["extract-subtitles",str(source),"--output",str(out)])==0
    receipt=json.loads(capsys.readouterr().out)
    assert receipt["cue_count"]==4 and receipt["output_parity"]=="unverified"
    exported=json.loads(out.read_text(encoding="utf-8"))
    assert exported["tracks"][0]["cues"][1]["text"]=="  exact  text\nline 2  "
    assert exported["tracks"][0]["source_templates"]["Base"]["Text"]=="sample style"
    original_bytes=out.read_bytes()
    assert main(["extract-subtitles",str(source),"--output",str(out)])==2
    assert out.read_bytes()==original_bytes
    assert importer_for(source).compile(source,media).blockers


@pytest.mark.parametrize("variant",["unknown_template","outside","bad_start","bool_layer","version","duplicate_json"])
def test_filmora_subtitle_refuses_unsupported_schema(variant):
    from framerudiments.project_importers.filmora_subtitles import subtitle_source,subtitle_inventory
    clip=subtitle_clip()
    d=json.loads(clip["subtitleSource"])
    if variant=="unknown_template":
        d["Items"][0]["Template"]="missing"
    elif variant=="outside":
        d["Items"][0]["End"]=1000001
    elif variant=="bad_start":
        d["Items"][0]["Start"]=-1
    elif variant=="bool_layer":
        d["Items"][0]["Layer"]=True
    elif variant=="version":
        d["Version"]=2
    clip["subtitleSource"]=json.dumps(d)
    if variant=="duplicate_json":
        clip["subtitleSource"]=clip["subtitleSource"][:-1]+',"Version":1}'
    with pytest.raises(ValueError):
        subtitle_source(clip)
    timelines=[{"timelineId":1,"trackInfos":[{"trackType":1,"clipList":[clip]}]}]
    assert subtitle_inventory(timelines)["tracks"][0]["status"]=="blocked"
    with pytest.raises(ValueError):
        subtitle_inventory(timelines,include_content=True)

def test_filmora_subtitle_style_binding_native_lyric_renderer(tmp_path,capsys):
    from framerudiments.project_importers.filmora_subtitles import subtitle_source
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.io import sha256
    from test_native_timeline_group import subtitle_font
    original,media=fixture(tmp_path)
    clip=subtitle_clip()
    data=json.loads(clip["subtitleSource"])
    data["Items"]=[{"Start":200000,"End":800000,"Content":"X","Layer":0,"Template":"Base",
                    "AniTemplate":"Base","UserData":"fixture"}]
    clip["subtitleSource"]=json.dumps(data)
    clip["allLocked"]=True
    source=tmp_path/"subtitle-native.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["timelineInfos"][0]["trackInfos"].append({"trackType":1,"clipList":[clip]})
                raw=json.dumps(d)
            dst.writestr(name,raw)
    meta=subtitle_source(clip)
    font=subtitle_font()
    mapping=[{"template_sha256":meta["templates"]["Base"],"animation_sha256":meta["animation_templates"]["Base"],
              "layout_sha256":meta["layout_sha256"],"style":{"box":[0,0,32,32],"font_size":12,"stroke":0,
                  "colour":"#ffffff","font":{"path":str(font),"sha256":sha256(font)}}}]
    adapter=importer_for(source)
    assert adapter.compile(source,media,visual_track_order="file-forward").blockers
    plan=adapter.compile(source,media,visual_track_order="file-forward",subtitle_style_map=mapping)
    assert not plan.blockers,plan.blockers
    assert plan.project["layers"][-1]["type"]=="timed-subtitles"
    invalid=[{**mapping[0],"animation_sha256":"a"*64}]
    assert adapter.compile(source,media,visual_track_order="file-forward",subtitle_style_map=invalid).blockers
    media_map=tmp_path/"media.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    style_map=tmp_path/"styles.json"
    style_map.write_text(json.dumps(mapping),encoding="utf-8")
    out=tmp_path/"subtitle-output"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),
                 "--visual-track-order","file-forward","--subtitle-style-map",str(style_map)])==0
    assert json.loads(capsys.readouterr().out)["output_parity"]=="unverified"
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(1)[0] as frame:
            assert any(min(frame.getpixel((x,y))[:3])>100 for x in range(32) for y in range(32))
            report=comp.frame_reports()["filmora-clip-1"]
            assert report["source_time"]=="1/20"
            assert report["active_cues"][0]["index"]==0
    finally:
        comp.close()

def test_filmora_effect_only_candidate_preserves_absolute_source_hour(tmp_path,capsys):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_adjustment import PROFILE
    from framerudiments.project_importers.filmora_effects import ANIMATED_PROFILE
    from framerudiments.project_importers.__main__ import main
    original,media=fixture(tmp_path)
    fields=animated_optics_fields()
    effect=fields["effectChainList"][-1]["effectList"][0]
    raw=json.loads(effect["paramMapList"][0]["keyFrame"]["parameter"])
    for key in raw["keyframeSets"]:
        key["_time"]+=3600
    effect["paramMapList"][0]["keyFrame"]["parameter"]=json.dumps(raw)
    layer={"type":8,"tlBegin":0,"tlEnd":800000,"inPoint":36000000000,"outPoint":36000800000,
           "thisUId":"effect-only","effectChainList":fields["effectChainList"]}
    source=tmp_path/"adjustment.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["timelineInfos"][0]["trackInfos"].append({"trackType":1,"clipList":[layer]})
                raw=json.dumps(d)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,visual_track_order="file-forward",effects_profile=ANIMATED_PROFILE).blockers
    assert adapter.compile(source,media,visual_track_order="file-forward",adjustment_profile=PROFILE).blockers
    plan=adapter.compile(source,media,visual_track_order="file-forward",
                         adjustment_profile=PROFILE,effects_profile=ANIMATED_PROFILE)
    assert not plan.blockers,plan.blockers
    adjusted=plan.project["layers"][-1]
    assert adjusted["type"]=="adjustment-clip" and adjusted["source_in"]==36000000000
    assert adjusted["clip_optics"][0]["animation"]["channels"]["optic_hue_turns"]["keys"][0]["time"]=="3600"
    media_map=tmp_path/"media-map.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"adjusted-native"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),
                 "--visual-track-order","file-forward","--adjustment-profile",PROFILE,"--effects-profile",ANIMATED_PROFILE])==0
    assert json.loads(capsys.readouterr().out)["output_parity"]=="unverified"
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n,expected in ((0,(255,0,0)),(1,(0,252,255)),(0,(255,0,0))):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==expected
                assert comp.frame_reports()["filmora-clip-1"]["clip_optics_times"]==(["3600"] if not n else ["90001/25"])
    finally:
        comp.close()


@pytest.mark.parametrize("change",[{"sourceUuid":"unexpected"},{"type":9},{"placeholder":True},
                                  {"effectChainList":[{"name":"Effect","effectList":[{"id":"unknown"}]}]}])
def test_filmora_effect_only_unknown_payload_is_blocked(change):
    from framerudiments.project_importers.filmora_adjustment import adjustment_candidate,PROFILE
    from framerudiments.project_importers.filmora_effects import ANIMATED_PROFILE
    clip={"type":8,"tlBegin":0,"tlEnd":800000,"inPoint":36000000000,"outPoint":36000800000,
          "effectChainList":clip_optics_fields()["effectChainList"],**change}
    with pytest.raises(ValueError):
        adjustment_candidate(clip,1,(32,32),profile=PROFILE,effects_profile=ANIMATED_PROFILE,
                             transform_profile=None,numeric_zero_normal=True)

def forward_speed(initial=3,total=.3,offset=0,offset_end=.24):
    derivative=(1-initial)/total
    return {"offset":offset,"offsetEnd":offset_end,"reverse":False,
        "speedParam":json.dumps({"Version":3,"ParameterType":0,"_totalTime":total,"MD5":"a"*32,
            "keyframeSets":[{"_time":0,"Interpolation":6,"_value":initial,"_rightDerivative":derivative},
                            {"_time":total,"Interpolation":6,"_value":1,"_leftDerivative":derivative}]})}


def test_filmora_forward_affine_video_profile_and_exact_pts(tmp_path,capsys):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_retime import PROFILE
    from framerudiments.project_importers.__main__ import main
    try:
        ffmpeg,_=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    original,media=fixture(tmp_path)
    media["image"]=tmp_path/"retime.mkv"
    with Image.new("RGB",(32,32),"red") as a,Image.new("RGB",(32,32),(0,255,0)) as b,Image.new("RGB",(32,32),"blue") as c:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
            "-r","10","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
            input=a.tobytes()+b.tobytes()+c.tobytes(),check=True,timeout=30)
    source=tmp_path/"forward-speed.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["timelineInfos"][0]["trackInfos"][0]["clipList"][0]["speed"]=forward_speed()
                raw=json.dumps(d)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,retime_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    layer=plan.project["layers"][0]
    assert layer["retime"]=={"mode":"affine-forward","source_start":"0","source_end":"6/25"}
    media_map=tmp_path/"media.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"retime-output"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),"--retime-profile",PROFILE])==0
    assert json.loads(capsys.readouterr().out)["output_parity"]=="unverified"
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n,expected in ((0,(255,0,0)),(1,(0,255,0)),(0,(255,0,0))):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==expected
                report=comp.frame_reports()["filmora-clip-0"]
                assert report["source_time"]==("3/25" if n else "0")
    finally:
        comp.close()


@pytest.mark.parametrize("variant",["reverse","wrong_offset","wrong_tangent","unknown_interpolation","animated"])
def test_forward_affine_candidate_rejects_unproven_speed(variant):
    from framerudiments.project_importers.filmora_retime import affine_candidate,PROFILE,validate_static_retimed_effects
    clip={"type":1,"tlBegin":0,"tlEnd":800000,"inPoint":0,"outPoint":800000,"speed":forward_speed()}
    speed=clip["speed"]
    d=json.loads(speed["speedParam"])
    if variant=="reverse":
        speed["reverse"]=True
    elif variant=="wrong_offset":
        speed["offsetEnd"]=.2
    elif variant=="wrong_tangent":
        d["keyframeSets"][0]["_rightDerivative"]=0
    elif variant=="unknown_interpolation":
        d["keyframeSets"][0]["Interpolation"]=15
    elif variant=="animated":
        with pytest.raises(ValueError,match="Animated retimed"):
            validate_static_retimed_effects({"geometry":{"animation":{}}})
        return
    speed["speedParam"]=json.dumps(d)
    with pytest.raises(ValueError):
        affine_candidate(clip,PROFILE)

def test_filmora_affine_compound_visual_preserves_independent_audio(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_compound import PROFILE as NESTED
    from framerudiments.project_importers.filmora_retime import PROFILE
    source,media=compound_fixture(tmp_path,parent_speed=forward_speed(initial=1.5,total=.12,offset=.02,offset_end=.11))
    adapter=importer_for(source)
    assert adapter.compile(source,media,nested_profile=NESTED).blockers
    plan=adapter.compile(source,media,nested_profile=NESTED,retime_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    layer=plan.project["layers"][0]
    assert layer["type"]=="timeline-group" and layer["retime"]["source_end"]=="11/100"
    entries=plan.audio_mix["clips"]
    nested=next(c for c in entries if c["timeline_start_sample"]==960)
    assert nested["source_start_sample"]==960 and nested["sample_count"]==2880
    out=tmp_path/"retimed-compound"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((15,15))[:3]==(0,0,255)
            assert comp.frame_reports()["filmora-clip-0"]["source_time"]=="1/20"
    finally:
        comp.close()

def reverse_speed(initial=2.5,total=.3,offset=0,offset_end=.2):
    speed=forward_speed(initial,total,offset,offset_end)
    speed["reverse"]=True
    d=json.loads(speed["speedParam"])
    d["reverse"]=1
    if initial==1:
        d["keyframeSets"][0].pop("_rightDerivative")
        d["keyframeSets"][1].pop("_leftDerivative")
    speed["speedParam"]=json.dumps(d)
    return speed


def test_filmora_reverse_affine_exact_offset_and_profile():
    from framerudiments.project_importers.filmora_retime import PROFILE,REVERSE_PROFILE,affine_candidate
    clip={"type":1,"tlBegin":0,"tlEnd":800000,"inPoint":0,"outPoint":800000,
          "speed":reverse_speed()}
    with pytest.raises(ValueError):
        affine_candidate(clip,PROFILE)
    c=affine_candidate(clip,REVERSE_PROFILE)
    assert c["direction"]=="reverse" and c["native_rate"]=="-5/2"
    assert c["native"]=={"mode":"affine-reverse","source_start":"0","source_end":"1/5"}
    # The real source offset may have a finite decimal denominator of 2e21.
    clip["speed"]=reverse_speed(initial=1,total=.3,offset=2.656982360315695e-7,
                                offset_end=.08000026569823603)
    c=affine_candidate(clip,REVERSE_PROFILE)
    assert c["native"]["source_start"]=="531396472063139/2000000000000000000000"


def test_filmora_reverse_video_explicit_profile(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_retime import REVERSE_PROFILE
    try:
        ffmpeg,_=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    original,media=fixture(tmp_path)
    media["image"]=tmp_path/"reverse.mkv"
    with Image.new("RGB",(32,32),"red") as a,Image.new("RGB",(32,32),(0,255,0)) as b,Image.new("RGB",(32,32),"blue") as c:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
            "-r","10","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],
            input=a.tobytes()+b.tobytes()+c.tobytes(),check=True,timeout=30)
    source=tmp_path/"reverse-speed.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["timelineInfos"][0]["trackInfos"][0]["clipList"][0]["speed"]=reverse_speed()
                raw=json.dumps(d)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,retime_profile=REVERSE_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"reverse-output"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n,expected in ((0,(0,255,0)),(1,(255,0,0)),(0,(0,255,0))):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))[:3]==expected
                assert comp.frame_reports()["filmora-clip-0"]["source_side"]=="left"
    finally:
        comp.close()

def test_filmora_explicit_audio_varispeed_native_mix(tmp_path,capsys):
    import struct
    from framerudiments.project_importers.filmora_audio_retime import PROFILE
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project import Project
    pytest.importorskip("numpy")
    original,media=fixture(tmp_path)
    with wave.open(str(media["sound"]),"wb") as stream:
        stream.setparams((1,2,48000,0,"NONE","not compressed"))
        stream.writeframes(struct.pack("<h",1000)*9600)
    source=tmp_path/"audio-speed.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["timelineInfos"][0]["trackInfos"][1]["clipList"][0]["speed"]=forward_speed(
                    initial=2,total=.2,offset=0,offset_end=.16)
                raw=json.dumps(d)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,audio_retime_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    clip=plan.audio_mix["clips"][0]
    assert clip["sample_count"]==3840
    assert clip["retime"]=={"mode":"varispeed","direction":"forward","source_start":"0","source_end":"7680"}
    media_map=tmp_path/"media.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"native-audio-speed"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),"--audio-retime-profile",PROFILE])==0
    assert json.loads(capsys.readouterr().out)["output_parity"]=="unverified"
    project=Project.load(out/"project.json")
    assert project.end_sample==3840
    with wave.open(str(out/"audio-mix.wav"),"rb") as stream:
        assert stream.getnframes()==3840
        assert stream.readframes(3840)==struct.pack("<i",1000<<16)*3840


def test_filmora_nearest_audio_grid_explicit_no_silent_snap(tmp_path):
    from framerudiments.project_importers.filmora_audio_retime import GRID_PROFILE
    original,media=fixture(tmp_path)
    source=tmp_path/"off-grid-audio.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                clip=d["timelineInfos"][0]["trackInfos"][1]["clipList"][0]
                clip.update(tlBegin=1,tlEnd=799999,inPoint=0,outPoint=799998)
                raw=json.dumps(d)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,audio_grid_profile=GRID_PROFILE)
    assert not plan.blockers,plan.blockers
    assert plan.audio_mix["clips"][0]["timeline_start_sample"]==0
    assert plan.audio_mix["clips"][0]["sample_count"]==3840
    evidence=plan.inventory["project_profile_candidate"]["audio_sample_grid"]
    assert evidence["clips"][0]["start"]["error_samples"]=="-3/625"
    assert evidence["clips"][0]["end"]["error_samples"]=="3/625"

def test_filmora_retimed_audio_leaf_through_unit_compound(tmp_path):
    from framerudiments.project_importers.filmora_compound import PROFILE as NESTED
    from framerudiments.project_importers.filmora_audio_retime import PROFILE
    import struct
    pytest.importorskip("numpy")
    source,media=compound_fixture(tmp_path,nested_audio_speed=forward_speed(initial=2,total=.3,offset=0,offset_end=.24))
    with wave.open(str(media["nested-audio"]),"wb") as stream:
        stream.setparams((1,2,48000,0,"NONE","not compressed"))
        stream.writeframes(struct.pack("<h",1000)*14400)
    adapter=importer_for(source)
    assert adapter.compile(source,media,nested_profile=NESTED).blockers
    plan=adapter.compile(source,media,nested_profile=NESTED,audio_retime_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    leaf=next(c for c in plan.audio_mix["clips"] if c["timeline_start_sample"]==960)
    assert leaf["sample_count"]==2880 and leaf["source_start_sample"]==1920
    assert leaf["retime"]=={"mode":"varispeed","direction":"forward","source_start":"1920","source_end":"7680"}
    out=tmp_path/"native-retimed-leaf"
    publish(plan,out)
    with wave.open(str(out/"audio-mix.wav"),"rb") as stream:
        assert stream.getnframes()==3840
        samples=struct.unpack("<3840i",stream.readframes(3840))
        assert samples==tuple([0]*960+[1000<<16]*2880)


@pytest.mark.parametrize("parent_reverse,leaf_reverse,expected_direction",[
    (False,False,"forward"),(True,False,"reverse"),
    (False,True,"reverse"),(True,True,"forward"),
])
def test_filmora_affine_audio_compound_composes_leaf_clocks(tmp_path,parent_reverse,leaf_reverse,expected_direction):
    from framerudiments.project_importers.filmora_compound import PROFILE as NESTED
    from framerudiments.project_importers.filmora_audio_retime import PROFILE
    import struct
    pytest.importorskip("numpy")
    parent=(reverse_speed if parent_reverse else forward_speed)(initial=1.5,total=.12,offset=.02,offset_end=.11)
    leaf=(reverse_speed if leaf_reverse else forward_speed)(initial=2,total=.3,offset=0,offset_end=.24)
    source,media=compound_fixture(tmp_path,parent_audio_speed=parent,nested_audio_speed=leaf)
    with wave.open(str(media["nested-audio"]),"wb") as stream:
        stream.setparams((1,2,48000,0,"NONE","not compressed"))
        stream.writeframes(struct.pack("<h",1000)*14400)
    adapter=importer_for(source)
    assert adapter.compile(source,media,nested_profile=NESTED).blockers
    plan=adapter.compile(source,media,nested_profile=NESTED,audio_retime_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    entry=next(c for c in plan.audio_mix["clips"] if c["timeline_start_sample"]==960)
    assert entry["sample_count"]==2880
    a,b=("960","9600") if leaf_reverse else ("1920","10560")
    assert entry["retime"]=={"mode":"varispeed","direction":expected_direction,"source_start":a,"source_end":b}
    assert entry["source_start_sample"]==int(a)
    evidence=plan.inventory["project_profile_candidate"]["compound_occurrences"]
    assert any(x.get("audio_clock_composition")=="exact-affine-leaf-varispeed-not-pitch-preserving" for x in evidence)
    output=tmp_path/"native-compound-affine-audio"
    publish(plan,output)
    with wave.open(str(output/"audio-mix.wav"),"rb") as stream:
        assert stream.getnframes()==3840
        samples=struct.unpack("<3840i",stream.readframes(3840))
        assert samples==tuple([0]*960+[1000<<16]*2880)


def test_affine_compound_audio_fractional_boundaries_and_reverse():
    from fractions import Fraction
    from framerudiments.project_importers.filmora_audio_retime import compound_retime_entries,grid_position,GRID_PROFILE
    ref={"path":"unused"}
    # Two adjoining child clips and a parent with an exact fractional mapping.
    rows=[(200000,700000,0,500000,ref,False,False,None),
          (700000,900000,100000,300000,ref,True,False,None)]
    clock={"mode":"affine-forward","source_start":"0","source_end":"1/10"}
    entries=compound_retime_entries(rows,0,333333,clock)
    first,second=entries
    assert first[0]==Fraction(333333,5) and first[1]==second[0]==Fraction(2333331,10)
    assert first[7]["source_start"]=="0" and first[7]["source_end"]=="1/20"
    assert second[5] is True
    with pytest.raises(ValueError,match="exactly on the sample grid"):
        grid_position(first[0],48000,None)
    sample,ev=grid_position(first[0],48000,GRID_PROFILE)
    assert sample==320 and ev["ticks"]==str(Fraction(333333,5))
    assert grid_position(first[1],48000,GRID_PROFILE)==grid_position(second[0],48000,GRID_PROFILE)
    reversed_entries=compound_retime_entries(rows,0,333333,{**clock,"mode":"affine-reverse"})
    assert reversed_entries[1][1]==reversed_entries[0][0]
    assert all(entry[7]["mode"]=="affine-reverse" for entry in reversed_entries)
    assert rows[0][:4]==(200000,700000,0,500000)
    with pytest.raises(ValueError,match="source tail"):
        compound_retime_entries([(*rows[0][:6],True,None)],0,333333,clock)


def test_filmora_nested_affine_audio_parent_then_unit_parent(tmp_path):
    from framerudiments.project_importers.filmora_compound import PROFILE as NESTED
    from framerudiments.project_importers.filmora_audio_retime import PROFILE
    pytest.importorskip("numpy")
    source,media=compound_fixture(tmp_path,middle_audio_speed=forward_speed(initial=.5,total=.12,offset=0,offset_end=.06))
    adapter=importer_for(source)
    assert adapter.compile(source,media,nested_profile=NESTED).blockers
    plan=adapter.compile(source,media,nested_profile=NESTED,audio_retime_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    entry=next(c for c in plan.audio_mix["clips"] if c["timeline_start_sample"]==960)
    assert entry["sample_count"]==2880
    assert entry["retime"]=={"mode":"varispeed","direction":"forward","source_start":"480","source_end":"1920"}


def test_media_audit_exports_explicit_converter_map(tmp_path,capsys):
    from framerudiments.project_importers.__main__ import main

    original,media=fixture(tmp_path)
    source=tmp_path/"mapped.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["resources"]=[{"sourceUuid":uid,"filename":path.as_uri()} for uid,path in media.items()]
                raw=json.dumps(d)
            dst.writestr(name,raw)
    target=tmp_path/"media.json"
    args=["audit-media",str(source),"--media-root",str(tmp_path),"--write-map",str(target)]
    assert main(args)==0
    report=json.loads(capsys.readouterr().out)
    assert report["resolved_count"]==report["referenced_count"]==2
    assert report["media_map"]["complete"] is True
    assert json.loads(target.read_text(encoding="utf-8"))=={uid:str(path.resolve()) for uid,path in media.items()}
    assert main(["convert",str(source),"--media-map",str(target),"--output",str(tmp_path/"converted")])==0
    assert json.loads(capsys.readouterr().out)["output_parity"]=="unverified"
    before=target.read_bytes()
    assert main(args)!=0
    capsys.readouterr()
    assert target.read_bytes()==before


def test_media_audit_exports_only_unique_authorized_candidates(tmp_path,capsys):
    from framerudiments.project_importers.__main__ import main
    original,media=fixture(tmp_path)
    root=tmp_path/"approved"
    root.mkdir()
    image=root/"image with spaces.png"
    image.write_bytes(media["image"].read_bytes())
    outside=media["sound"]
    source=tmp_path/"partial.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["resources"]=[{"sourceUuid":"image","filename":image.as_uri()},
                                {"sourceUuid":"sound","filename":outside.as_uri()}]
                raw=json.dumps(d)
            dst.writestr(name,raw)
    target=tmp_path/"partial.json"
    assert main(["audit-media",str(source),"--media-root",str(root),"--write-map",str(target)])==0
    report=json.loads(capsys.readouterr().out)
    assert report["resolved_count"]==report["unresolved_count"]==1
    assert report["media_map"]["complete"] is False
    assert json.loads(target.read_text(encoding="utf-8"))=={"image":str(image.resolve())}


@pytest.mark.parametrize("case",["short-end","long-end","start-mismatch","audible","active"])
def test_filmora_muted_missing_unit_short_clock_evidence(tmp_path,case):
    from framerudiments.project_importers.filmora_audio_retime import muted_audio_clock_candidate
    from pathlib import Path
    import struct

    original,media=audio_policy_fixture(tmp_path,muted=True,offset=.08,frames=3840)
    source=tmp_path/"muted-end-discrepancy.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                muted=d["timelineInfos"][0]["trackInfos"][-1]
                clip=muted["clipList"][0]
                clip["speed"]={"offset":0.0,"offsetEnd":.075,"reverse":False,"speedParam":json.dumps({
                    "Version":3,"ParameterType":0,"MD5":"a"*32,"_totalTime":.08,
                    "keyframeSets":[{"_time":0,"Interpolation":6,"_value":1},
                                     {"_time":.08,"Interpolation":6,"_value":1}]})}
                if case=="long-end":
                    # Invalid nonpositive native interval.
                    clip["speed"]["offsetEnd"]=0
                elif case=="start-mismatch":
                    clip["speed"]["offset"]=.005
                elif case=="audible":
                    muted["mute"]=False
                elif case=="active":
                    muted["clipList"][0]["effectChainList"][1]["effectList"][3]["enable"]=True
                if case=="short-end":
                    evidence=muted_audio_clock_candidate(clip,None)
                    assert evidence["end_discrepancy_seconds"]=="1/200"
                    assert not evidence["source_opened"] and not evidence["source_tail_verified"]
                raw=json.dumps(d)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    result=adapter.compile(source,media,omit_muted_audio=True)
    if case!="short-end":
        assert result.project is None
        return
    assert not result.blockers,result.blockers
    evidence=result.inventory["project_profile_candidate"]["excluded_audio_clips"][0]["clock_evidence"]
    assert evidence["policy"]=="muted-unit-short-end-discrepancy-no-source-verification"
    assert evidence["end_discrepancy_seconds"]=="1/200"
    output=tmp_path/"muted-policy"
    publish(result,output)
    project=json.loads((output/"project.json").read_text(encoding="utf-8"))
    audio_path=Path(project["audio"]["source"]["path"])
    with wave.open(str(audio_path),"rb") as stream:
        data=stream.readframes(3840)
        assert data==(struct.pack("<h",123) if stream.getsampwidth()==2 else struct.pack("<i",123<<16))*3840


def test_filmora_frame_interpolation_and_proxy_comparison(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_interpolation import PROFILES
    from framerudiments.project_importers.filmora_retime import PROFILE
    try:
        ffmpeg,_=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    original,media=fixture(tmp_path)
    media["image"]=tmp_path/"source.mkv"
    rgb=b"".join(bytes([v])*(32*32*3) for v in (0,200,255))
    subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
        "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],input=rgb,check=True,timeout=30)
    source=tmp_path/"interp.wfp"
    proxy=tmp_path/"nonexistent-proxy.mov"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                d=json.loads(raw)
                d["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(
                    speed=forward_speed(.75,.08,0,.06),frameInterpType=3,proxyFilename="file:///C:/unmapped/nonexistent-proxy.mov")
                raw=json.dumps(d)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,retime_profile=PROFILE).blockers
    for profile,expected,mode in zip(PROFILES,(0,150,200),("floor","linear-blend","optical-flow"),strict=True):
        plan=adapter.compile(source,media,retime_profile=PROFILE,frame_interpolation_profile=profile)
        assert not plan.blockers,plan.blockers
        assert plan.project["layers"][0]["frame_interpolation"]==mode
        out=tmp_path/profile
        assert publish(plan,out)["output_parity"]=="unverified"
        comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
        try:
            for frame,value in ((0,0),(1,expected),(0,0),(1,expected)):
                with comp.frame(frame)[0] as image:
                    assert image.getpixel((16,16))[:3]==(value,)*3
                    if expected and frame:
                        report=comp.frame_reports()["filmora-clip-0"]["frame_interpolation"]
                        assert report["weight"]=="3/4"
                        if mode=="optical-flow":
                            assert report["correspondence"]["method"]=="scene-cut-nearest-source-frame"
        finally:
            comp.close()
        assert not proxy.exists()


@pytest.mark.parametrize("fields",[{"frameInterpType":1},{"frameInterpType":True},
    {"proxyFilename":"https://example.com/proxy.mp4"},{"proxyFilename":"file:///a/../b"}])
def test_filmora_interpolation_rejects_unmapped_metadata(fields):
    from framerudiments.project_importers.filmora_interpolation import PROFILES,interpolation_candidate
    with pytest.raises(ValueError):
        interpolation_candidate(fields,PROFILES[1])


def test_native_linear_blend_exact_boundary():
    from fractions import Fraction as F
    from types import SimpleNamespace
    from framerudiments.video_clip import source_frame_pair
    video=SimpleNamespace(timestamps=(F(0),F(1,10),F(2,10)))
    kwargs=dict(end_exclusive=False,side="left",mode="linear-blend")
    assert source_frame_pair(video,F(1,20),F(2,10),source_end=F(2,10),**kwargs)==(0,1,F(1,2))
    assert source_frame_pair(video,F(1,10),F(2,10),source_end=F(2,10),**kwargs)==(1,1,F(0))
    assert source_frame_pair(video,F(1,10),F(2,10),source_end=F(1,10),**kwargs)==(0,0,F(0))


def standard_edge_dissolve(begin,end,pre=True):
    import base64
    from framerudiments.project_importers.filmora_transitions import RESOURCE,TRANSITION_ID
    data={3:b"{E7FC0AAA-D8DD-4ff2-B435-B0052E3B28F0}".ljust(64,b"\0"),
          8:(1 if pre else 2).to_bytes(4,"little"),12:json.dumps(RESOURCE).encode(),80:b"\x01\0\0\0"}
    return {"display":"Dissolve","id":TRANSITION_ID,"virtualTransitionId":TRANSITION_ID,
            "type":5,"placeholder":False,"placeholderStatus":0,"includeTrimFrames":False,
            "thisUId":"0a8a5770-13f1-4ddc-bb61-9e7d75dce606","tlBegin":begin,"tlEnd":end,
            "userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()]}


@pytest.mark.parametrize("video",[False,True])
@pytest.mark.parametrize("pre",[False,True])
def test_filmora_standard_edge_dissolve_real_native_pixels(tmp_path,video,pre):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_transitions import PROFILE
    original,media=fixture(tmp_path)
    if video:
        import subprocess
        from framerudiments.encoding import binaries
        try:
            ffmpeg,_=binaries()
        except ValueError:
            pytest.skip("FFmpeg and FFprobe required")
        media["image"]=tmp_path/"red.mkv"
        rgb=bytes([255,0,0])*(32*32*3)
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
            "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media["image"])],input=rgb,check=True,timeout=30)
    source=tmp_path/"edge.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]["preTransition" if pre else "postTransition"]=standard_edge_dissolve(0,800000,pre)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    plan=adapter.compile(source,media,transition_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    assert plan.project["layers"][0]["opacity_envelope"]["clock"]=="clip"
    out=tmp_path/"edge-output"
    assert publish(plan,out)["output_parity"]=="unverified"
    for cache in (False,None):
        comp=Compositor(Project.load(out/"project.json"),layer_cache=cache)
        try:
            for frame,expected,weight in ((0,0 if pre else 255,"0" if pre else "1"),(1,128,"1/2"),(0,0 if pre else 255,"0" if pre else "1")):
                with comp.frame(frame)[0] as image:
                    assert image.getpixel((16,16))[:3]==(expected,0,0)
                    assert comp.frame_reports()["filmora-clip-0"]["opacity_envelope_value"]==weight
        finally:
            comp.close()


@pytest.mark.parametrize("variant",["centered","trim","resource","direction","overlap"])
def test_filmora_edge_dissolve_rejects_unmapped_variants(variant):
    from framerudiments.project_importers.filmora_transitions import PROFILE,edge_dissolve_candidate
    q=standard_edge_dissolve(0,600000)
    clip={"tlBegin":0,"tlEnd":800000,"preTransition":q}
    if variant=="centered":
        q["tlBegin"]=-100000
    elif variant=="trim":
        q["includeTrimFrames"]=True
    elif variant=="resource":
        q["id"]="unknown"
    elif variant=="direction":
        q["userData"][1]["data"]="AgAAAA=="
    else:
        clip["postTransition"]=standard_edge_dissolve(400000,800000,False)
    with pytest.raises(ValueError):
        edge_dissolve_candidate(clip,PROFILE,10_000_000)


def test_native_clip_opacity_beat_clock_and_multiplication():
    from fractions import Fraction
    from types import SimpleNamespace
    from framerudiments.clip_opacity import ClipOpacityEnvelope
    from framerudiments.video_clip import ClipClock
    envelope=ClipOpacityEnvelope({"clock":"beat","envelope":{"keys":[{"time":"0","value":"0"},{"time":"2","value":"1"}]}})
    clock=ClipClock(10,0,20,0,20)
    weight=envelope.sample(clock,Fraction(1),SimpleNamespace(beat=1))
    assert weight==Fraction(1,2)
    with Image.new("RGBA",(1,1),(255,0,0,128)) as tile,Image.new("RGBA",(1,1),(0,0,255,255)) as canvas:
        envelope.composite(canvas,tile,(0,0),weight)
        assert canvas.getpixel((0,0))==(64,0,191,255)


def standard_centered_dissolve(begin,end):
    q=standard_edge_dissolve(begin,end,False)
    q["userData"][1]["data"]="AwAAAA=="
    return q


@pytest.mark.parametrize("video,blend",[(False,"Normal"),(True,"Normal"),(False,"Darken"),(False,"Linear Dodge")])
def test_filmora_centered_dissolve_exact_source_pair(tmp_path,video,blend):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers.filmora_transitions import CENTERED_PROFILE,PROFILE
    original,media=fixture(tmp_path)
    with wave.open(str(media["sound"]),"wb") as out:
        out.setparams((1,2,48000,0,"NONE","not compressed"))
        out.writeframes(bytes(11520*2))
    media["blue"]=tmp_path/"blue.png"
    Image.new("RGB",(32,32),"blue").save(media["blue"])
    if video:
        import subprocess
        from framerudiments.encoding import binaries
        try:
            ffmpeg,_=binaries()
        except ValueError:
            pytest.skip("FFmpeg and FFprobe required")
        for key,color in (("image",(255,0,0)),("blue",(0,0,255))):
            media[key]=tmp_path/(key+".mkv")
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
                "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(media[key])],
                input=bytes(color)*(32*32*4),check=True,timeout=30)
    source=tmp_path/"centered.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("project_info.json"):
                info=json.loads(raw)
                info["project_timeline_duration"]=2400000
                raw=json.dumps(info)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                tracks=doc["timelineInfos"][0]["trackInfos"]
                first=tracks[0]["clipList"][0]
                first.update(tlEnd=1200000,outPoint=1200000,postTransition=standard_centered_dissolve(400000,2000000))
                if blend!="Normal":
                    pip=json.dumps({"Algorithm":"Bilinear","BlendMode":blend,"BlenderName":"video/blender/simple-pip",
                                    "Enable":True,"Opacity":100,"OpacityKeyFrame":""})
                    first.update(pipBuf=pip,pipBufSize=len(pip))
                second={k:v for k,v in first.items() if k!="postTransition"}
                second.update(thisUId="blue",sourceUuid="blue",tlBegin=1200000,tlEnd=2400000)
                tracks[0]["clipList"].append(second)
                tracks[1]["clipList"][0].update(tlEnd=2400000,outPoint=2400000)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,transition_profile=PROFILE).blockers
    plan=adapter.compile(source,media,transition_profile=CENTERED_PROFILE)
    assert not plan.blockers,plan.blockers
    assert len(plan.project["layers"])==1
    group=plan.project["layers"][0]
    assert group["type"]=="timeline-group"
    mode=blend.lower().replace(" ","_")
    assert group.get("blend_mode","normal")==mode
    assert all(child.get("blend_mode","normal")=="normal" for child in group["layers"])
    if mode!="normal":
        plan.project["background"]={"colour":"#606060"}
    assert group["source_dissolves"][0]["outside_trim"]=="hold-inward-endpoint"
    assert group["layers"][0]["source_out"]==1200000 and group["layers"][1]["source_in"]==0
    out=tmp_path/"centered-output"
    assert publish(plan,out)["output_parity"]=="unverified"
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n,expected in ((0,(255,0,0)),(1,(255,0,0)),(2,(191,0,64)),(3,(128,0,128)),(4,(64,0,191)),(5,(0,0,255)),(2,(191,0,64))):
            with comp.frame(n)[0] as image:
                expected_pixel=(tuple(min(96,v) for v in expected) if mode=="darken" else
                                tuple(min(255,96+v) for v in expected) if mode=="linear_dodge" else expected)
                assert image.getpixel((16,16))[:3]==expected_pixel
                evidence=comp.frame_reports()["filmora-clip-0"]
                if n==2:
                    assert evidence["source_dissolve"]["progress"]=="1/4"
                    assert evidence["source_dissolve"]["to_time"]=="3/25"
                    assert evidence["children"]["source-1"]["source_time"]=="0"
                if n==4:
                    assert evidence["source_dissolve"]["from_time"]=="3/25"
                    assert evidence["source_dissolve"]["from_side"]=="left"
                    assert evidence["children"]["source-0"]["source_time"]=="3/25"
    finally:
        comp.close()


@pytest.mark.parametrize("variant",["gap","missing","non_normal","window"])
def test_centered_dissolve_requires_exact_adjacent_clips(variant):
    from framerudiments.project_importers.filmora_transitions import CENTERED_PROFILE,transition_candidate,group_centered_dissolves
    clip={"tlBegin":0,"tlEnd":1200000,"postTransition":standard_centered_dissolve(400000,2000000)}
    candidate=transition_candidate(clip,CENTERED_PROFILE,10_000_000)
    rows=[(0,1200000,0,0,{"type":"image-clip"}),(1200000,2400000,0,1,{"type":"image-clip"})]
    if variant=="gap":
        rows[1]=(1200001,2400000,0,1,{"type":"image-clip"})
    elif variant=="missing":
        rows.pop()
    elif variant=="non_normal":
        rows[1][4]["blend_mode"]="multiply"
    else:
        rows[1]=(1200000,1600000,0,1,{"type":"image-clip"})
    with pytest.raises(ValueError):
        group_centered_dissolves(rows,{(0,0):candidate},(32,32),10_000_000)


def audio_transition_fixture(begin,end,pre=True):
    import base64
    data={3:b"{5529E59B-26CF-4e3b-B3A9-C65C5E08D269}".ljust(64,b"\0"),8:(1 if pre else 2).to_bytes(4,"little")}
    return {"display":"audio fade","id":"audio/blender/transition-fade","virtualTransitionId":"audio/blender/transition-fade",
            "type":5,"placeholder":False,"placeholderStatus":0,"includeTrimFrames":False,
            "thisUId":"0a8a5770-13f1-4ddc-bb61-9e7d75dce606","tlBegin":begin,"tlEnd":end,
            "userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()]}


def test_filmora_audio_edge_transition_exact_native_samples(tmp_path,capsys):
    from fractions import Fraction
    from framerudiments.project_importers.__main__ import main
    from framerudiments.project_importers.filmora_audio_effects import PROFILE,EDGE_PROFILE
    from test_audio_mix import read32
    original,media=fixture(tmp_path)
    wav(media["sound"],1000)
    source=tmp_path/"audio-edges.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                clip=doc["timelineInfos"][0]["trackInfos"][1]["clipList"][0]
                clip.update(preTransition=audio_transition_fixture(0,200001),postTransition=audio_transition_fixture(600000,800000,False))
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media).blockers
    assert adapter.compile(source,media,audio_effects_profile=PROFILE).blockers
    plan=adapter.compile(source,media,audio_effects_profile=EDGE_PROFILE)
    assert not plan.blockers,plan.blockers
    stages=plan.audio_mix["clips"][0]["effect_graph"]["nodes"]
    assert [n["animation"]["clock"] for n in stages]==["timeline","timeline"]
    assert stages[0]["animation"]["keys"][1]["time"]=="200001/10000000"
    assert plan.inventory["project_profile_candidate"]["audio_effects"][0]["controls"][0]["exact_samples"][1]=="600003/625"
    media_map=tmp_path/"media.json"
    media_map.write_text(json.dumps({k:str(v) for k,v in media.items()}),encoding="utf-8")
    out=tmp_path/"audio-edge-output"
    assert main(["convert",str(source),"--media-map",str(media_map),"--output",str(out),"--audio-effects-profile",EDGE_PROFILE])==0
    capsys.readouterr()
    pcm=read32(out/"audio-mix.wav")
    assert len(pcm)==3840
    def scaled(factor):
        value=(1000<<16)*factor
        return (2*value.numerator+value.denominator)//(2*value.denominator)
    assert pcm[0]==0 and pcm[480]==scaled(Fraction(100000,200001))
    assert pcm[960]==scaled(Fraction(200000,200001)) and pcm[961]==1000<<16
    assert pcm[2880]==1000<<16 and pcm[3360]==500<<16
    assert pcm[-1]==scaled(Fraction(1,960))


@pytest.mark.parametrize("variant",["centered","trim","marker","direction","overlap","missing-key"])
def test_filmora_audio_edge_fade_rejects_unmapped_metadata(variant):
    from framerudiments.project_importers.filmora_audio_transitions import EDGE_PROFILE,audio_edge_stages
    q=audio_transition_fixture(0,500000)
    clip={"tlBegin":0,"tlEnd":800000,"preTransition":q}
    if variant=="centered":
        q["tlBegin"]=-1
    elif variant=="trim":
        q["includeTrimFrames"]=True
    elif variant=="marker":
        q["userData"][0]["data"]="AAAA"
    elif variant=="direction":
        q["userData"][1]["data"]="AwAAAA=="
    elif variant=="overlap":
        clip["postTransition"]=audio_transition_fixture(400000,800000,False)
    else:
        q.pop("userData")
    with pytest.raises(ValueError):
        audio_edge_stages(clip,EDGE_PROFILE)


@pytest.mark.parametrize("variant",["terminal","paired","audible","unknown","out-of-programme","no-omission"])
def test_filmora_centered_audio_transition_only_omitted_when_muted(tmp_path,variant):
    from copy import deepcopy
    from framerudiments.project_importers.filmora_audio_effects import EDGE_PROFILE
    original,media=audio_policy_fixture(tmp_path,muted=True,offset=.08,frames=3840)
    source=tmp_path/"muted-centered-transition.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                track=doc["timelineInfos"][0]["trackInfos"][-1]
                clip=track["clipList"][0]
                clip.update(tlEnd=400000,outPoint=400000,postTransition=audio_transition_fixture(300000,500000,False))
                clip["postTransition"]["userData"][1]["data"]="AwAAAA=="
                if variant=="paired":
                    sibling=deepcopy(clip)
                    sibling.pop("postTransition")
                    sibling.update(tlBegin=400000,tlEnd=800000,thisUId="other-muted",sourceUuid="other-missing-muted")
                    track["clipList"].append(sibling)
                elif variant=="audible":
                    track["mute"]=False
                elif variant=="unknown":
                    clip["postTransition"]["id"]="different"
                elif variant=="out-of-programme":
                    clip.update(tlEnd=750000,outPoint=750000)
                    clip["postTransition"].update(tlBegin=650000,tlEnd=850000)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,audio_effects_profile=EDGE_PROFILE).blockers
    plan=adapter.compile(source,media,omit_muted_audio=variant!="no-omission",audio_effects_profile=EDGE_PROFILE)
    if variant not in ("terminal","paired"):
        assert plan.project is None and plan.blockers
        return
    assert not plan.blockers,plan.blockers
    ev=plan.inventory["project_profile_candidate"]["excluded_audio_clips"][0]["muted_centered_transition"]
    assert ev["policy"]=="explicit-muted-centered-transition-omission"
    assert ev["track_mute_verified"] and not ev["source_opened"] and not ev["audio_rendered"]
    assert ev["timeline_ticks"]==[300000,500000] and ev["cut_ticks"]==400000
    assert ev["adjacent_clip_indices"]==([1] if variant=="paired" else [])
    assert plan.audio_mix is None
    out=tmp_path/"muted-centered-output"
    assert publish(plan,out)["output_parity"]=="unverified"
    assert not (out/"audio-mix.wav").exists()


def filmora_optical_transition(identity,begin,end,direction):
    import base64
    from framerudiments.project_importers.filmora_transitions import OPTICAL_RESOURCES
    display,_,marker,resource=OPTICAL_RESOURCES[identity]
    data={3:marker.ljust(64,b"\0"),8:direction.to_bytes(4,"little"),12:json.dumps(resource).encode(),80:b"\x01\0\0\0"}
    return {"display":display,"id":identity,"virtualTransitionId":identity,"type":5,"placeholder":False,
            "placeholderStatus":0,"includeTrimFrames":False,"thisUId":"0a8a5770-13f1-4ddc-bb61-9e7d75dce606",
            "tlBegin":begin,"tlEnd":end,"userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()]}


@pytest.mark.parametrize("identity",["525A2F77-AE65-4D88-8E86-B2D25E63D4B3","A8A82DED-3417-46B3-A6F0-0EAE189F53BB",
    "0F5A6C6F-8359-4ECD-B828-B5ACEF9155BE","DD893BBE-B3E6-4702-848B-27F44C9871C9","0987B8A4-3D48-4EFF-933C-4378A1F518FE"])
def test_filmora_optical_centered_transition_native_full_frame(tmp_path,identity):
    from PIL import ImageDraw
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.effect_graph_transitions import render_transition
    from framerudiments.project_importers.filmora_transitions import OPTICAL_PROFILE,CENTERED_PROFILE,OPTICAL_RESOURCES
    original,media=fixture(tmp_path)
    with wave.open(str(media["sound"]),"wb") as out:
        out.setparams((1,2,48000,0,"NONE","not compressed"))
        out.writeframes(bytes(7680*2))
    media["second"]=tmp_path/"second.png"
    with Image.new("RGB",(32,32),"red") as first, Image.new("RGB",(32,32),"blue") as second:
        ImageDraw.Draw(first).rectangle((0,0,13,20),fill="white")
        ImageDraw.Draw(second).rectangle((18,8,30,25),fill="yellow")
        first.save(media["image"])
        second.save(media["second"])
    source=tmp_path/"optical-centered.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("project_info.json"):
                info=json.loads(raw)
                info["project_timeline_duration"]=1600000
                raw=json.dumps(info)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                tracks=doc["timelineInfos"][0]["trackInfos"]
                first=tracks[0]["clipList"][0]
                second=dict(first,thisUId="second",sourceUuid="second",tlBegin=800000,tlEnd=1600000)
                first["postTransition"]=filmora_optical_transition(identity,400000,1200000,3)
                tracks[0]["clipList"].append(second)
                tracks[1]["clipList"][0].update(tlEnd=1600000,outPoint=1600000)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,transition_profile=CENTERED_PROFILE).blockers
    plan=adapter.compile(source,media,transition_profile=OPTICAL_PROFILE)
    assert not plan.blockers,plan.blockers
    style=OPTICAL_RESOURCES[identity][1]
    assert plan.project["layers"][0]["source_dissolves"][0]["style"]==style
    out=tmp_path/"optical-center-out"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with Image.open(media["image"]) as a,Image.open(media["second"]) as b,\
                a.convert("RGBA") as aa,b.convert("RGBA") as bb,render_transition(aa,bb,{"transition_style":style,"progress":.5}) as expected,\
                Image.new("RGBA",(32,32),"black") as composed:
            composed.alpha_composite(expected)
            with comp.frame(2)[0] as actual:
                assert actual.convert("RGB").tobytes()==composed.convert("RGB").tobytes()
            report=comp.frame_reports()["filmora-clip-0"]["source_dissolve"]
            assert report["style"]==style and report["progress"]=="1/2"
    finally:
        comp.close()


@pytest.mark.parametrize("pre,blend",[(True,"Normal"),(False,"Normal"),(True,"Darken"),(False,"Linear Dodge")])
def test_filmora_optical_edge_transition_transparent_counterpart(tmp_path,pre,blend):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.effect_graph_transitions import render_transition
    from framerudiments.project_importers.filmora_transitions import OPTICAL_PROFILE
    original,media=fixture(tmp_path)
    source=tmp_path/"optical-edge.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                clip=doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]
                clip["preTransition" if pre else "postTransition"]=filmora_optical_transition("0987B8A4-3D48-4EFF-933C-4378A1F518FE",0,800000,1 if pre else 2)
                if blend!="Normal":
                    pip=json.dumps({"Algorithm":"Bilinear","BlendMode":blend,"BlenderName":"video/blender/simple-pip",
                                    "Enable":True,"Opacity":100,"OpacityKeyFrame":""})
                    clip.update(pipBuf=pip,pipBufSize=len(pip))
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,transition_profile=OPTICAL_PROFILE)
    assert not plan.blockers,plan.blockers
    mode=blend.lower().replace(" ","_")
    assert plan.project["layers"][0].get("blend_mode","normal")==mode
    if mode!="normal":
        plan.project["background"]={"colour":"#606060"}
    out=tmp_path/"optical-edge-out"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with Image.new("RGBA",(32,32),"red") as plate,Image.new("RGBA",(32,32)) as blank,Image.new("RGBA",(32,32),"black" if mode=="normal" else "#606060") as expected:
            with render_transition(blank if pre else plate,plate if pre else blank,{"transition_style":"cross_zoom","progress":.5}) as mixed:
                from framerudiments.effect_graph_blend import composite_blend
                with composite_blend(expected,mixed,mode) as result:
                    expected.paste(result)
            with comp.frame(1)[0] as actual:
                assert actual.convert("RGB").tobytes()==expected.convert("RGB").tobytes()
            report=comp.frame_reports()["filmora-clip-0"]["source_dissolve"]
            assert report["style"]=="cross_zoom" and report["progress"]=="1/2"
            assert report["from" if pre else "to"] is None
    finally:
        comp.close()


def test_filmora_optical_transition_unknown_resource_rejected():
    from framerudiments.project_importers.filmora_transitions import OPTICAL_PROFILE,transition_candidate
    q=filmora_optical_transition("525A2F77-AE65-4D88-8E86-B2D25E63D4B3",400000,1200000,3)
    q["userData"][2]["data"]="e30="
    with pytest.raises(ValueError):
        transition_candidate({"tlBegin":0,"tlEnd":800000,"postTransition":q},OPTICAL_PROFILE,10_000_000)


def filmora_pinned_asset_effect(eid,params=None):
    import base64
    from framerudiments.project_importers.filmora_effects import ASSET_EFFECTS,CONTRAST_ID
    display,rid,name,sale,source,sub,rate,marker,label=ASSET_EFFECTS[eid]
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":sale,"source":source,
          "res_sub_type":sub,"res_type":83,"smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":rate,"user_string":{}}
    data={3:marker.ljust(64,b"\0"),7:b"\0",12:json.dumps(info).encode(),50:label}
    if eid==CONTRAST_ID:
        data[2002]=json.dumps([{"name":"Allpurpose_Adjust","id":1858902,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":0,"resourceRate":-1}]).encode()
    return {"id":eid,"display":display,"type":3,"placeholder":False,"placeholderStatus":0,"thisUId":"0a8a5770-13f1-4ddc-bb61-9e7d75dce606",
            "userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()],"paramList":params or []}


def synthetic_swap_cube(path):
    path.write_text('TITLE "Synthetic test cube"\nLUT_3D_SIZE 2\n'+"\n".join(f"{b} {g} {r}" for b in range(2) for g in range(2) for r in range(2))+"\n",encoding="utf-8")


def test_filmora_pinned_cube_native_import_and_asset_ledger(tmp_path):
    from framerudiments.project_importers.filmora_effects import ASSET_PROFILE,ANIMATED_PROFILE,MEMORIES_ID
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    original,media=fixture(tmp_path)
    lut=tmp_path/"synthetic.cube"
    synthetic_swap_cube(lut)
    fields=clip_optics_fields()
    fields["effectChainList"][-1]["effectList"]=[filmora_pinned_asset_effect(MEMORIES_ID)]
    source=tmp_path/"lut.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    adapter=importer_for(source)
    assert adapter.compile(source,media,effects_profile=ASSET_PROFILE).blockers
    media[f"effect-lut:{MEMORIES_ID}"]=lut
    assert adapter.compile(source,media,effects_profile=ANIMATED_PROFILE).blockers
    plan=adapter.compile(source,media,effects_profile=ASSET_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"lut-native"
    publish(plan,out)
    project=Project.load(out/"project.json")
    comp=Compositor(project,layer_cache=False)
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((15,15))[:3]==(0,0,255)
        assert any(r["path"]==str(lut.resolve()) for r in project.inputs)
        assert not list(out.glob("*.cube"))
        lut.write_text("changed",encoding="utf-8")
        with pytest.raises(ValueError):
            project.verify_inputs()
    finally:
        comp.close()


def test_native_canvas_graph_pinned_lut_preserves_order_and_source(tmp_path):
    from framerudiments.clip_optics import clip_optical_graph, apply_clip_optics
    from framerudiments.cube_lut import render_lut
    from framerudiments.project_importers import pin
    from framerudiments import optics

    lut = tmp_path / "swap.cube"
    synthetic_swap_cube(lut)
    ref = pin(lut)
    lut_stage = {"optic": "pinned_lut", "asset": ref, "encoding": "cube-3d-red-fastest", "optic_mix": 1}
    grade = {"optic": "color_correction", "optic_amount": 1, "optic_red_lightness": .5}
    with Image.new("RGBA", (16,16), (200,20,20,123)) as source:
        first = clip_optical_graph([lut_stage, grade])
        reverse = clip_optical_graph([grade, lut_stage])
        assert [first.nodes[x].kind for x in first.order] == ["source", "pinned_lut", "optical"]
        assert [reverse.nodes[x].kind for x in reverse.order] == ["source", "optical", "pinned_lut"]
        assert first.control_descriptors("effect-0")["mix"]["value"] == 1
        with render_lut(source,ref,lut_stage["encoding"]) as swapped, optics.render(swapped,grade) as expected:
            rendered,origin = apply_clip_optics((source.copy(),(0,0)),source.size,[lut_stage,grade])
            with rendered, reverse.render({"source": source}) as opposite:
                assert origin == (0,0) and rendered.tobytes() == expected.tobytes()
                assert rendered.tobytes() != opposite.tobytes()
                assert rendered.getpixel((0,0))[3] == 123
        assert source.getpixel((0,0)) == (200,20,20,123)


def test_project_level_graph_pins_lut_and_refuses_changed_asset(tmp_path):
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers import pin
    original,media=fixture(tmp_path)
    lut=tmp_path/"project.cube"
    synthetic_swap_cube(lut)
    plan=importer_for(original).compile(original,media)
    plan.project["effect_graph"]={"nodes":[{"id":"frame","type":"source"},
        {"id":"lookup","type":"pinned_lut","inputs":["frame"],"lut_asset":pin(lut),
         "lut_encoding":"cube-3d-red-fastest","mix":1}],"output":"lookup"}
    out=tmp_path/"graph-native"
    publish(plan,out)
    project=Project.load(out/"project.json")
    comp=Compositor(project,layer_cache=False)
    try:
        assert any(r["path"]==str(lut.resolve()) for r in project.inputs)
        with comp.frame(0)[0] as image:
            assert image.getpixel((15,15))[:3]==(0,0,255)
        assert comp.effect_graph.backend_plan({"frame": (32,32)})
        lut.write_text("changed",encoding="utf-8")
        with pytest.raises(ValueError):
            project.verify_inputs()
    finally:
        comp.close()


def test_native_synthetic_tiled_lut_alpha_and_axes(tmp_path):
    import numpy as np
    from framerudiments.cube_lut import render_lut
    from framerudiments.project_importers import pin
    y,x=np.indices((512,512))
    b=(y//64)*8+x//64
    pattern=np.stack((np.rint(b*255/63),np.rint((y%64)*255/63),np.rint((x%64)*255/63)),axis=-1).astype(np.uint8)
    source=tmp_path/"synthetic-lut.png"
    Image.fromarray(pattern).save(source)
    with Image.new("RGBA",(2,1),(255,0,0,101)) as image:
        image.putpixel((1,0),(0,255,0,20))
        with render_lut(image,pin(source),"tiled-64-row-major-rgb") as output:
            assert output.getpixel((0,0))==(0,0,255,101)
            assert output.getpixel((1,0))==(0,255,0,20)


def _reactive_filmora_fixture(eid,params=(),maps=()):
    import base64
    from framerudiments.project_importers.filmora_reactive_effects import RESOURCES,MOTION_ID
    display,rid,name,sale,source,sub,kind,marker,label=RESOURCES[eid]
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":sale,"source":source,
          "res_sub_type":sub,"res_type":kind,"smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
    data={3:marker.ljust(64,b"\0"),7:b"\0",12:json.dumps(info).encode(),50:label}
    if eid==MOTION_ID:
        data[2002]=json.dumps([{"name":n,"id":rid,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":1,"resourceRate":-1}
                             for n,rid in (("Direction_blur",766760),("Motion_Blur",1849514))]).encode()
    return {"id":eid,"display":display,"type":3,"placeholder":False,"placeholderStatus":0,
            "thisUId":"11111111-2222-4333-8444-555555555555",
            "userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()],
            "paramList":[{"name":n,"fxParam":{"paramType":kind,"unValue":value}} for n,kind,value in params],
            "paramMapList":list(maps)}


def test_reactive_filmora_uses_pinned_programme_clock_not_source_hour(tmp_path):
    from hashlib import sha256
    from types import SimpleNamespace
    from dancerudiments_authoring.recording import Recording,RecordingClock,write_recording
    from framerudiments.project_importers.filmora_effects import effect_candidate, ASSET_PROFILE
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE,MOTION_ID,COLOR_SHIFT_ID,ZOOM_ID
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    source=tmp_path/"synthetic.wav"
    import wave
    with wave.open(str(source),"wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0"*16000)
    digest=sha256(source.read_bytes()).hexdigest()
    recording=tmp_path/"recording.json"
    write_recording(recording,Recording("test",("band",),tuple(((-1 if j<32 else 1),) for j in range(128)),
        RecordingClock(120,"synthetic","confirmed",0,"supplied",0),
        json.dumps({"axes":[{"name":"band","source_sha256":digest,"frequency_low_hz":0,"frequency_high_hz":4000}]})))
    assets={"effect-audio-source":source,"effect-audio-analysis":recording}
    effect=_reactive_filmora_fixture(MOTION_ID,[("Sensitivity",3,.25)])
    with pytest.raises(ValueError):
        effect_candidate(effect,(32,32),profile=ASSET_PROFILE,assets=assets)
    native=effect_candidate(effect,(32,32),profile=PROFILE)["native"]
    assert native["audio_drive"]["motion"]["kind"]=="audio-graph"
    with pytest.raises(ValueError,match="both explicit local"):
        effect_candidate(effect,(32,32),profile=PROFILE,assets={"effect-audio-source":source})
    stages=[effect_candidate(effect,(32,32),profile=PROFILE,assets=assets)["native"],
            effect_candidate(_reactive_filmora_fixture(COLOR_SHIFT_ID,[("sensitivity",3,.6)]),(32,32),profile=PROFILE,assets=assets)["native"],
            effect_candidate(_reactive_filmora_fixture(ZOOM_ID,[("sensitivity",3,.5)]),(32,32),profile=PROFILE,assets=assets)["native"]]
    stack=ClipOpticalStack(stages,(32,32))
    clock=ClipClock(10_000_000,0,10_000_000,36000000000,36010000000)
    def at(t):return stack.sample(clock,3600,SimpleNamespace(output_seconds=t,source_seconds=3600))[0]
    quiet,loud=at(0),at(.3)
    assert quiet[0]["optic_amount"]==0 and loud[0]["optic_amount"]==.25
    assert loud[1]["optic_hue_turns"]==.6 and loud[2]["optic_scale_x"]==1.25
    assert loud==at(.3) and quiet==at(0)
    assert [clip_optical_graph(loud).nodes[k].kind for k in clip_optical_graph(loud).order]==["source","optical","optical","optical"]
    source.write_bytes(b"changed")
    with pytest.raises(ValueError):
        ClipOpticalStack(stages,(32,32))


def test_reactive_import_requires_authored_programme_source(tmp_path):
    from hashlib import sha256
    from dancerudiments_authoring.recording import Recording,RecordingClock,write_recording
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE,MOTION_ID
    original,media=fixture(tmp_path)
    source=tmp_path/"reactive.wfp"
    fields=default_basic_clip_fields()
    next(chain for chain in fields["effectChainList"] if chain["name"]=="Effect")["effectList"]=[_reactive_filmora_fixture(MOTION_ID,[("Sensitivity",3,.25)])]
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                document=json.loads(raw)
                document["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(document)
            dst.writestr(name,raw)
    def bindings(wav_source):
        digest=sha256(wav_source.read_bytes()).hexdigest()
        path=tmp_path/f"{wav_source.stem}-recording.json"
        write_recording(path,Recording("test",("band",),tuple((.25,) for _ in range(128)),
            RecordingClock(120,"synthetic","confirmed",0,"supplied",0),
            json.dumps({"axes":[{"name":"band","source_sha256":digest,"frequency_low_hz":0,"frequency_high_hz":4000}]})))
        return {**media,"effect-audio-source":wav_source,"effect-audio-analysis":path}
    adapter=importer_for(source)
    plan=adapter.compile(source,bindings(media["sound"]),effects_profile=PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"audio-reactive"
    publish(plan,out)
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    project=Project.load(out/"project.json")
    comp=Compositor(project,layer_cache=False)
    try:
        with comp.frame(0)[0]:
            assert comp.frame_reports()["filmora-clip-0"]["sampled_clip_optics"][0]["optic_amount"]>0
    finally:
        comp.close()
    other=tmp_path/"wrong.wav"
    wav(other,1)
    assert "differs from authored programme" in adapter.compile(source,bindings(other),effects_profile=PROFILE).blockers[0]
    # Default route uses the real graph, no externally prepared recording.
    wav(media["sound"],16384)
    native=adapter.compile(source,media,effects_profile=PROFILE)
    assert not native.blockers,native.blockers
    from framerudiments.project_importers.filmora_reactive_effects import PROGRAMME_PORT
    assert native.audio_mix["effect_graph"]["visual_outputs"]==[PROGRAMME_PORT]
    assert native.audio_mix["effect_graph"]["output"]=="audible"
    out=tmp_path/"direct-graph"
    publish(native,out)
    project=Project.load(out/"project.json")
    comp=Compositor(project,layer_cache=False)
    try:
        with comp.frame(0)[0]:
            assert comp.frame_reports()["filmora-clip-0"]["sampled_clip_optics"][0]["optic_amount"]==0
        with comp.frame(1)[0]:
            amount=comp.frame_reports()["filmora-clip-0"]["sampled_clip_optics"][0]["optic_amount"]
            assert amount==pytest.approx(.125,abs=.001)
        from dataclasses import replace
        from fractions import Fraction
        from framerudiments.clip_optics import ClipOpticalStack
        from framerudiments.video_clip import ClipClock
        stack=ClipOpticalStack(native.project["layers"][0]["clip_optics"],(32,32),project)
        nested=replace(comp.context(1),frame=0,timeline_time=Fraction(3600))
        stages,_=stack.sample(ClipClock(10_000_000,0,800000,0,800000),0,nested)
        assert stages[0]["optic_amount"]==amount
        with wave.open(str(out/"audio-mix.wav"),"rb") as prepared:
            assert prepared.readframes(3840)==(16384<<16).to_bytes(4,"little",signed=True)*3840
        bad=native.project["layers"][0]["clip_optics"][0]["audio_drive"]["motion"]
        bad["node"]="audible"
        with pytest.raises(ValueError,match="unexposed audio output"):
            ClipOpticalStack(native.project["layers"][0]["clip_optics"],(32,32),project)
    finally:
        comp.close()



def test_reactive_filmora_static_effects_and_zero_mix(tmp_path):
    from framerudiments.project_importers.filmora_effects import effect_candidate
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE,SUN_ID,COLOR_BLUR_ID,GLITCH_ID
    from framerudiments.clip_optics import clip_optical_graph
    sun=effect_candidate(_reactive_filmora_fixture(SUN_ID),(32,32),profile=PROFILE)["native"]
    blur=effect_candidate(_reactive_filmora_fixture(COLOR_BLUR_ID,[("uEclosion",5,12),("RBlurIntension",3,1.36),
        ("GBlurIntension",3,.74),("BBlurIntension",3,0.),("uEnhance",3,0.)]),(32,32),profile=PROFILE)["native"]
    assert sun["optic_warmth"]==.25 and blur["optic_red_blur"]==pytest.approx(16.32)
    with Image.new("RGBA",(32,32),(0,64,128,137)) as source:
        source.paste((255,64,128,137),(16,0,32,32))
        with clip_optical_graph([blur]).render({"source":source}) as result:
            assert result.getchannel("A").tobytes()==source.getchannel("A").tobytes()
            assert result.getchannel("B").tobytes()==source.getchannel("B").tobytes()
            assert result.getchannel("R").tobytes()!=source.getchannel("R").tobytes()
    raw={"Version":3,"ParameterType":1,"_minVal":-100,"_maxVal":100,"_baseRatio":1,
         "keyframeSets":[{"_time":3600.0,"Interpolation":1,"_value":0}],"MD5":"a"*32}
    maps=[{"key":5,"name":"alpha","keyFrame":{"parameter":json.dumps(raw)}}]
    glitch=_reactive_filmora_fixture(GLITCH_ID,[("amount",3,.16),("strength",3,.15),("alpha",5,0)],maps)
    assert effect_candidate(glitch,(32,32),profile=PROFILE)["native"] is None
    raw["keyframeSets"][0]["_value"]=1
    glitch["paramMapList"][0]["keyFrame"]["parameter"]=json.dumps(raw)
    with pytest.raises(ValueError,match="nonzero"):
        effect_candidate(glitch,(32,32),profile=PROFILE)


def test_filmora_contrast_candidate_native_and_unknown_parameters():
    from framerudiments.project_importers.filmora_effects import ASSET_PROFILE,CONTRAST_ID,WHITE_BALANCE_ID,effect_candidate
    contrast=filmora_pinned_asset_effect(CONTRAST_ID,[{"name":"Contrast","fxParam":{"paramType":3,"unValue":77.32}}])
    result=effect_candidate(contrast,(32,32),profile=ASSET_PROFILE)
    assert result["native"]["optic"]=="color_correction" and result["native"]["optic_contrast"]==pytest.approx(.7732)
    white=filmora_pinned_asset_effect(WHITE_BALANCE_ID,[{"name":"Enhance","fxParam":{"paramType":5,"unValue":0}}])
    with pytest.raises(ValueError,match="Explicit local LUT asset binding"):
        effect_candidate(white,(32,32),profile=ASSET_PROFILE)


def synthetic_ivos_mask(identifier,*,flag=0,w=2,h=2,stride=4):
    import struct
    import zlib
    from framerudiments.project_importers.filmora_ivos import GUID
    rows=(bytes([0,255])+bytes(stride-2))+(bytes([255,0])+bytes(stride-2))
    payload=zlib.compress(rows)
    return (struct.pack("<I",5)+GUID+struct.pack("<I",32)+identifier.encode()+struct.pack("<I",1)
            +struct.pack("<7I",0,0,flag,w,h,stride,len(payload))+payload+struct.pack("<5I",1,0,0,0,0))


def test_native_source_matte_graph_in_still_and_input_ledger(tmp_path):
    from hashlib import sha256
    from framerudiments.project_importers import pin
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    original,media=fixture(tmp_path)
    alpha=tmp_path/"coverage.png"
    with Image.new("L",(32,32),0) as matte:
        matte.paste(128,(16,0,32,32))
        pixels=matte.tobytes()
        matte.save(alpha)
    plan=importer_for(original).compile(original,media)
    clip=plan.project["layers"][0]
    clip["source_matte"]={"asset":pin(alpha),"encoding":"png-luma","alpha_sha256":sha256(pixels).hexdigest()}
    clip["source_effect_order"]=["source_matte"]
    out=tmp_path/"matte-native"
    publish(plan,out)
    project=Project.load(out/"project.json")
    comp=Compositor(project,layer_cache=False)
    try:
        with comp.frame(0)[0] as image:
            assert image.getpixel((5,5))[:3]==(0,0,0)
            assert image.getpixel((24,5))[:3]==(128,0,0)
        assert comp.frame_reports()["filmora-clip-0"]["source_effect_order"]==["source_matte"]
        assert any(row["path"]==str(alpha.resolve()) for row in project.inputs)
    finally:
        comp.close()


def test_active_filmora_ivos_cutout_candidate_compares_duplicate_and_neon(tmp_path):
    import base64
    import zlib
    from framerudiments.project_importers.filmora_basic import disabled_cutout_candidate
    from framerudiments.project_importers.filmora_cutout import PROFILE
    from framerudiments.source_matte import SourceMatte
    from framerudiments.video_clip import prepare_source_color
    from types import SimpleNamespace
    from framerudiments.io import file_ref
    identifier="b"*32
    mask_path=f"%Anonymous_dir%/Anon/Extra/{identifier}.ivos"
    archive=tmp_path/"active.wfp"
    with ZipFile(archive,"w") as z:
        z.writestr(f"ProjectFolder/Anon/Extra/{identifier}.ivos",synthetic_ivos_mask(identifier,flag=1,stride=2))
    raw=bytes([0,255,255,0])
    compressed=zlib.compress(raw)
    empty={"width":0,"height":0,"pitch":0,"data_size":0}
    state={"version":"2.0","enable":True,"feather":0.0,"boarder":0.0,"invert_mask":False,
           "color_r":85,"color_g":229,"color_b":197,"color_a":127,"working_mode":2,"preview_mode":1,
           "fr.den":1,"fr.num":60,"fr.duration":166667,"inpoint":0,"outpoint":166667,
           "current_inpoint":0,"current_outpoint":166667,"section_infos":[],"interactive_infos":[
               {"time":0,"source_time":0,"update_cnt":2,"result_cnt":2,"status":3,"positive":empty,"negative":empty,
                "result":{"width":2,"height":2,"pitch":2,"data_size":len(compressed),"base64":base64.b64encode(compressed).decode()}}]}
    preset={"effect_payment_attri":"free","effect_slug_name":"Neon_Border","panel_effect_module":"smart_cutout",
            "primary_category":"subject_smart_cutout_preset","primary_category_id":809530,"res_id":"59908162",
            "second_category":"","second_category_id":0,"third_category":"","third_category_id":0}
    data={30316:json.dumps({"smart_cutout":json.dumps(preset)}).encode()}
    clip={"maskFileName":mask_path,"intelligenceSegmentSerializeToJson":json.dumps(state),"inPoint":0,"outPoint":166667}
    with pytest.raises(ValueError,match="explicit preset comparison"):
        disabled_cutout_candidate(clip,data,archive)
    candidate=disabled_cutout_candidate(clip,data,archive,PROFILE)
    assert candidate["interactive_alpha_identical"] is True
    assert candidate["preset_comparison"]=="static-native-outer-glow-not-vendor-dynamic-afterimage"
    project=SimpleNamespace(ref=lambda row:file_ref(row,tmp_path))
    matte=SourceMatte(project,candidate["native_matte"],(2,2))
    with Image.new("RGBA",(2,2),(220,100,40,123)) as source:
        with prepare_source_color(source,None,None,None,matte=matte) as masked:
            assert masked.getchannel("A").tobytes()==bytes([0,123,123,0])
        with prepare_source_color(source,None,None,None,matte=matte,style=candidate["native_style"]) as styled:
            assert styled.size==(2,2)
    state["interactive_infos"][0]["result"]["base64"]=base64.b64encode(zlib.compress(bytes(4))).decode()
    clip["intelligenceSegmentSerializeToJson"]=json.dumps(state)
    with pytest.raises(ValueError,match="differs"):
        disabled_cutout_candidate(clip,data,archive,PROFILE)


def test_filmora_ivos_static_mask_exact_stride_and_hash(tmp_path):
    import hashlib
    from framerudiments.project_importers.filmora_ivos import decode_ivos
    identifier="a"*32
    member=f"ProjectFolder/Anon/Extra/{identifier}.ivos"
    payload=synthetic_ivos_mask(identifier,flag=1)
    archive=tmp_path/"mask.wfp"
    with ZipFile(archive,"w") as z:
        z.writestr(member,payload)
    pixels,receipt=decode_ivos(archive,f"%Anonymous_dir%/Anon/Extra/{identifier}.ivos")
    assert pixels==bytes([0,255,255,0])
    assert receipt["member_sha256"]==hashlib.sha256(payload).hexdigest()
    assert receipt["alpha_sha256"]==hashlib.sha256(pixels).hexdigest()
    assert (receipt["width"],receipt["height"],receipt["stride"],receipt["flag"])==(2,2,4,1)


@pytest.mark.parametrize("variant",["wrong-path","header","geometry","footer","truncated","duplicate"])
def test_filmora_ivos_rejects_invalid_members(tmp_path,variant):
    from framerudiments.project_importers.filmora_ivos import decode_ivos
    identifier="b"*32
    member=f"ProjectFolder/Anon/Extra/{identifier}.ivos"
    mask=f"%Anonymous_dir%/Anon/Extra/{identifier}.ivos"
    payload=bytearray(synthetic_ivos_mask(identifier))
    if variant=="wrong-path":
        mask="%Anonymous_dir%/../"+identifier+".ivos"
    elif variant=="header":
        payload[0]=4
    elif variant=="geometry":
        payload[92:96]=(5).to_bytes(4,"little")
    elif variant=="footer":
        payload[-1]=1
    elif variant=="truncated":
        del payload[110:112]
    archive=tmp_path/"mask.wfp"
    with ZipFile(archive,"w") as z:
        z.writestr(member,payload)
        if variant=="duplicate":
            with pytest.warns(UserWarning):
                z.writestr(member,payload)
    with pytest.raises(ValueError):
        decode_ivos(archive,mask)


def disabled_segmentation_fixture(identifier):
    import base64
    state={"version":"2.0","enable":False,"feather":0.0,"boarder":0.0,"invert_mask":False,
           "color_r":85,"color_g":229,"color_b":197,"color_a":127,"working_mode":2,"preview_mode":1,
           "fr.den":1,"fr.num":60,"fr.duration":166667,"inpoint":0,"outpoint":800000,"current_inpoint":0,
           "current_outpoint":800000,"interactive_infos":[],"section_infos":[]}
    preset={"effect_payment_attri":"standard","effect_slug_name":"Flashing_Border","extra_data":{"is_feature_enabled":False},
        "panel_effect_module":"smart_cutout","primary_category":"subject_smart_cutout_preset","primary_category_id":809530,
        "res_id":"59903122","second_category":"","second_category_id":0,"third_category":"","third_category_id":0}
    raw=json.dumps({"smart_cutout":json.dumps(preset)}).encode()
    fields=default_basic_clip_fields()
    fields["userData"].append({"key":30316,"size":len(raw),"data":base64.b64encode(raw).decode()})
    return {**fields,"intelligenceSegmentSerializeToJson":json.dumps(state),"maskFileName":f"%Anonymous_dir%/Anon/Extra/{identifier}.ivos"}


@pytest.mark.parametrize("variant",["disabled","active","mask-active","flag-active","unknown-selector"])
def test_filmora_disabled_cutout_verified_archive_and_neutral_flags(tmp_path,variant):
    import base64
    from framerudiments.project_importers.filmora_basic import visual_metadata_candidate
    identifier="c"*32
    fields=disabled_segmentation_fixture(identifier)
    for key,value in ((13003,b"\x01" if variant=="flag-active" else b"\0"),(13008,b"\0"),(30315,b"9" if variant=="unknown-selector" else b"3")):
        fields["userData"].append({"key":key,"size":len(value),"data":base64.b64encode(value).decode()})
    if variant=="active":
        state=json.loads(fields["intelligenceSegmentSerializeToJson"])
        state["enable"]=True
        fields["intelligenceSegmentSerializeToJson"]=json.dumps(state)
    original,media=fixture(tmp_path)
    source=tmp_path/"cutout.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
        dst.writestr(f"ProjectFolder/Anon/Extra/{identifier}.ivos",synthetic_ivos_mask(identifier,flag=1 if variant=="mask-active" else 0))
    plan=importer_for(source).compile(source,media)
    if variant!="disabled":
        assert plan.blockers and plan.project is None
        return
    evidence=visual_metadata_candidate(fields,1,source_archive=source)
    assert evidence["observed_auxiliary_flags"]=={"13003":"00","13008":"00","30315":"33"}
    assert evidence["disabled_cutout"]["applied"] is False
    assert not plan.blockers,plan.blockers
    assert "source_mask" not in plan.project["layers"][0]



def filmora_shadow_fixture():
    from copy import deepcopy
    from framerudiments.project_importers.filmora_shadow import EXPECTED,INNER_ID
    clip=default_basic_clip_fields()
    chain=clip["effectChainList"][0]["effectList"]
    transform=chain[1]
    transform["paramList"]=[p for p in transform["paramList"] if p["name"]!="dwValue"]
    transform["paramList"].extend({"name":k,"fxParam":{"paramType":5,"unValue":v}} for k,v in EXPECTED.items())
    transform["paramList"].append({"name":"Scale_x","fxParam":{"paramType":3,"unValue":58.33000183105469}})
    inner=deepcopy(chain[0])
    inner.update(display="InnerShadow",id=INNER_ID,enable=False)
    chain.append(inner)
    clip["userData"].append({"key":30303,"size":10,"data":"ZHJvcFNoYWRvdw=="})
    return clip


def test_filmora_basic_drop_shadow_native_graph():
    from PIL import Image
    from framerudiments.project_importers.filmora_basic import default_basic_candidate,visual_metadata_candidate
    from framerudiments.project_importers.filmora_transform import PROFILE
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE as EFFECTS
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph,apply_clip_optics
    clip=filmora_shadow_fixture()
    basic=default_basic_candidate(clip,transform_profile=PROFILE,canvas=(64,64),effects_profile=EFFECTS)
    assert basic["transform"]["geometry"]["scale"][0]==pytest.approx(.5833000183105469)
    assert basic["clip_effects"][1]["native"] is None
    assert visual_metadata_candidate(clip,1)["observed_auxiliary_flags"]["30303"]=="64726f70536861646f77"
    stage=basic["clip_effects"][0]["native"]
    stages=ClipOpticalStack([stage,{"optic":"hue","optic_amount":.5}],(64,64)).config
    graph=clip_optical_graph(stages)
    assert graph.nodes["effect-0"].kind=="layer_style"
    assert graph.nodes["effect-1"].inputs==("effect-0",)
    img=Image.new("RGBA",(8,8),(255,0,0,255))
    rendered,origin=apply_clip_optics((img,(10,10)),(64,64),[stage])
    assert origin==(0,0) and rendered.getpixel((10,10))==(255,0,0,255)
    assert rendered.getpixel((19,19))==(0,0,0,255)
    assert rendered.getpixel((9,9))==(0,0,0,0)


@pytest.mark.parametrize("variant",["enabled-inner","wrong-distance","missing-flag","no-profile","wrong-selector","unbound-selector","animated-shadow","wrong-style-field"])
def test_filmora_basic_shadow_rejects_unmapped(variant):
    from framerudiments.project_importers.filmora_basic import default_basic_candidate,visual_metadata_candidate
    from framerudiments.project_importers.filmora_transform import PROFILE
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE as EFFECTS
    from framerudiments.clip_optics import ClipOpticalStack
    clip=filmora_shadow_fixture()
    chain=clip["effectChainList"][0]["effectList"]
    params=chain[1]["paramList"]
    if variant=="enabled-inner":
        chain[2]["enable"]=True
    elif variant=="wrong-distance":
        next(p for p in params if p["name"]=="nDistance")["fxParam"]["unValue"]=3
    elif variant=="missing-flag":
        params[:]=[p for p in params if p["name"]!="nBlur"]
    elif variant=="wrong-selector":
        clip["userData"][-1]["data"]="QUJDREVGR0hJSg=="
    elif variant=="unbound-selector":
        chain.pop()
    elif variant=="animated-shadow":
        chain[1]["paramMapList"]=[{"name":"nAlpha"}]
    with pytest.raises(ValueError):
        if variant in ("wrong-selector","unbound-selector"):
            visual_metadata_candidate(clip,1)
        elif variant=="wrong-style-field":
            ClipOpticalStack([{"optic":"layer_style","style":{"nonsense":1}}],(64,64))
        else:
            default_basic_candidate(clip,transform_profile=PROFILE,canvas=(64,64),effects_profile=None if variant=="no-profile" else EFFECTS)



def test_sampled_native_project_parity_exact_pts_and_pixels(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project_importers.parity import compare_project_samples
    try:
        ffmpeg,ffprobe=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    path,media=fixture(tmp_path)
    out=tmp_path/"native"
    publish(importer_for(path).compile(path,media),out)
    reference=tmp_path/"reference.mp4"
    with Image.new("RGB",(32,32),"red") as r,Image.new("RGB",(32,32),"blue") as b:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32","-r","25","-i","pipe:0",
                        "-c:v","libx264rgb","-crf","0","-threads","1",str(reference)],input=r.tobytes()+b.tobytes(),check=True,timeout=30)
    report=compare_project_samples(out/"project.json",reference,[1,0],ffmpeg=ffmpeg,ffprobe=ffprobe)
    assert report["status"]=="sampled-different" and report["full_output_parity"]=="unverified"
    assert report["frames"][0]["frame"]==1 and report["frames"][0]["changed_pixels"]==1024
    assert report["frames"][0]["mean_absolute_rgb_error"]==170 and report["frames"][0]["max_absolute_channel_error"]==255
    assert report["frames"][1]["reference_pts"]==0 and report["frames"][1]["exact_rgb_match"]
    assert report["frames"][1]["reference_rgb_sha256"]==report["frames"][1]["candidate_rgb_sha256"]
    with pytest.raises(ValueError,match="distinct"):
        compare_project_samples(out/"project.json",reference,[1,1],ffmpeg=ffmpeg,ffprobe=ffprobe)
    with pytest.raises(ValueError,match="ordinals"):
        compare_project_samples(out/"project.json",reference,[2],ffmpeg=ffmpeg,ffprobe=ffprobe)



def test_sampled_reference_seek_keeps_nonzero_original_pts(tmp_path):
    import subprocess
    from fractions import Fraction
    from framerudiments.encoding import binaries
    from framerudiments.project_importers.parity import _reference_rgb
    from framerudiments.project_importers.reference import reference_metadata
    try:
        ffmpeg,ffprobe=binaries()
    except ValueError:
        pytest.skip("FFmpeg and FFprobe required")
    target=tmp_path/"seek.mp4"
    data=b"".join(bytes([i,255-i,i])*32*32 for i in range(100))
    subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32","-r","25","-i","pipe:0",
                    "-c:v","libx264rgb","-crf","0","-threads","1",str(target)],input=data,check=True,timeout=30)
    row=next(r for r in reference_metadata(target,ffprobe)["streams"] if r["codec_type"]=="video")
    tb=Fraction(row["time_base"])
    raw,pts=_reference_rgb(target,83,25,tb,(32,32),ffmpeg)
    assert Fraction(pts)*tb==Fraction(83,25)
    assert raw==bytes([83,172,83])*32*32



@pytest.mark.parametrize("eid,direction,variant",[
    ("C7C1627B-49C1-4863-B17F-A5D3DBD1FCDB",2,0),
    ("8E84F124-DC5B-475B-A8B8-518393DB1AE4",1,0),
    ("8E84F124-DC5B-475B-A8B8-518393DB1AE4",1,1),
    ("8E84F124-DC5B-475B-A8B8-518393DB1AE4",2,2),
    ("AF3B9CF3-CB2F-4FC4-A9C7-6A1A9CA8B5B7",1,0),
    ("AF3B9CF3-CB2F-4FC4-A9C7-6A1A9CA8B5B7",3,1),
    ("83039FFB-A8B2-470E-B8B0-5AF2383A28ED",1,0),
    ("09009453-4474-4742-959D-1EA7EE351CCC",2,0),
    ("CD7399B5-7AEB-4249-8474-5764398FECC9",1,0),
    ("F6D14E9E-3C55-4A59-AB16-F3481F4A4E82",2,0),
    ("9D40242C-9282-4BB3-9BFF-DBD6F4D82B6C",2,0),
    ("CB8E0E8B-F4F1-4DDA-84BC-0F919258FDDD",2,0),
    ("29f23b28-0d38-2bd6-9fee-a8b6608e3e5c",2,0),
    ("220BA8EC-80AC-4D0C-8AED-347B0A04CD7A",3,0),
    ("3B49DBEE-9A15-4844-B613-E2C2497EA236",2,0),
])
def test_dmitri_observed_optical_transition_variants(eid,direction,variant):
    import base64
    from framerudiments.project_importers.filmora_transitions import DMITRI_OPTICAL_RESOURCES,OPTICAL_PROFILE,transition_candidate,group_centered_dissolves
    from framerudiments.source_dissolves import SourceDissolves
    from fractions import Fraction
    display,style,variants=DMITRI_OPTICAL_RESOURCES[eid]
    observed,marker,resource=variants[variant]
    assert observed==direction
    data={3:marker.ljust(64,b"\0"),8:direction.to_bytes(4,"little"),12:json.dumps(resource).encode(),80:b"\x01\0\0\0"}
    begin,end=(0,400000) if direction==1 else (400000,800000) if direction==2 else (400000,1200000)
    q={"display":display,"id":eid,"virtualTransitionId":eid,"type":5,"placeholder":False,"placeholderStatus":0,
       "includeTrimFrames":False,"thisUId":"0a8a5770-13f1-4ddc-bb61-9e7d75dce606","tlBegin":begin,"tlEnd":end,
       "userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()]}
    clip={"tlBegin":0,"tlEnd":800000,"preTransition" if direction==1 else "postTransition":q}
    candidate=transition_candidate(clip,OPTICAL_PROFILE,10_000_000)
    rows=[(0,800000,0,0,{"type":"image-clip"})]
    if direction==3:
        rows.append((800000,1600000,0,1,{"type":"video-clip"}))
    groups,_=group_centered_dissolves(rows,{(0,0):candidate},(32,32),10_000_000)
    declared=groups[0][4]["source_dissolves"][0]
    assert declared["style"]==style and declared["begin_ticks"]==begin and declared["end_ticks"]==end
    with Image.new("RGBA",(32,32),(255,0,0,127)) as left,Image.new("RGBA",(32,32),(0,0,255,255)) as right:
        with SourceDissolves.blend(left,right,Fraction(0),style) as a,SourceDissolves.blend(left,right,Fraction(1),style) as b:
            assert a.tobytes()==left.tobytes() and b.tobytes()==right.tobytes()
        with SourceDissolves.blend(left,right,Fraction(1,2),style) as first,SourceDissolves.blend(left,right,Fraction(1,2),style) as again:
            assert first.mode=="RGBA" and first.tobytes()==again.tobytes()
    q["userData"][0]["data"]=base64.b64encode(b"x"*64).decode()
    with pytest.raises(ValueError,match="resource version or direction"):
        transition_candidate(clip,OPTICAL_PROFILE,10_000_000)



@pytest.mark.parametrize("family,variant,params,expected",[
    ("AUDIO_BLUR_ID",0,[("threshold_min",3,.16),("threshold_max",3,.51)],"pulse_blur"),
    ("AUDIO_BLUR_ID",1,[("threshold_min",3,.14)],"pulse_blur"),
    ("PULSE_ID",0,[],"pulse_blur"),
    ("GLITCH5_ID",0,[("sensitivity",3,.87)],"rgb_split"),
    ("GLITCH6_ID",0,[("sensitivity",3,.83)],"rgb_split"),
    ("COLOR_SHIFT_ID",1,[("sensitivity",3,.6)],"hue_shift"),
    ("COLOR_SHIFT_ID",2,[],"hue_shift"),
    ("MOTION_ID",1,[("Sensitivity",3,.58)],"directional"),
    ("MOTION_ID",2,[],"directional"),
])
def test_dmitri_reactive_versions_and_thresholds(family,variant,params,expected):
    import base64
    from types import SimpleNamespace
    from fractions import Fraction
    from framerudiments.project_importers import filmora_reactive_effects as r
    from framerudiments.project_importers.filmora_effects import effect_candidate
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    eid=getattr(r,family)
    e=_reactive_filmora_fixture(eid,params)
    variant_row=r.VARIANTS.get(eid,[(r.RESOURCES[eid][7],-1,True,False)])[variant]
    marker,rate,path_key,empty=variant_row
    def update(key,data):
        existing=next((q for q in e["userData"] if q["key"]==key),None)
        row={"key":key,"size":len(data),"data":base64.b64encode(data).decode()}
        if existing is None:
            e["userData"].append(row)
        else:
            existing.update(row)
    info=json.loads(base64.b64decode(next(q["data"] for q in e["userData"] if q["key"]==12)))
    info["resourceRate"]=rate
    if not path_key:
        info.pop("smart_res_relative_path")
    if family=="COLOR_SHIFT_ID" and variant==2:
        info.pop("source")
    update(3,marker.ljust(64,b"\0"))
    update(12,json.dumps(info).encode())
    if empty:
        update(130,b"{}")
    candidate=effect_candidate(e,(32,32),profile=r.PROFILE)
    stage=candidate["native"]
    assert stage["optic"]==expected and stage["audio_drive"]["motion"]["node"]==r.PROGRAMME_PORT
    if family=="AUDIO_BLUR_ID" and variant==1:
        assert candidate["comparison_defaults"]["threshold_max"]==1
    if not params and family in ("COLOR_SHIFT_ID","MOTION_ID"):
        assert candidate["comparison_defaults"]
    bins=[int(q*2**31) for q in (.1,.335,.8)]
    project=SimpleNamespace(audio_graph_visual_outputs={("master",None,r.PROGRAMME_PORT):{"rms":bins,"peak":bins}},audio_mix_ref=None)
    stack=ClipOpticalStack([stage],(32,32),project)
    clock=ClipClock(10_000_000,0,10_000_000,0,10_000_000)
    def at(i):
        cfg,_=stack.sample(clock,0,SimpleNamespace(programme_audio_time=str(Fraction(i,120)),output_seconds=i/120))
        return cfg[0]
    quiet,mid,loud=at(1),at(2),at(3)
    if family=="AUDIO_BLUR_ID" and variant==0:
        assert quiet["optic_amount"]==0
        assert mid["optic_amount"]==pytest.approx(.5)
        assert loud["optic_amount"]==1
    from PIL import ImageDraw
    with Image.new("RGBA",(32,32),(255,0,0,128)) as img:
        ImageDraw.Draw(img).rectangle((0,0,10,16),fill=(0,0,255,255))
        with clip_optical_graph([quiet]).render({"source":img}) as a,clip_optical_graph([loud]).render({"source":img}) as b:
            assert a.mode==b.mode=="RGBA" and a.tobytes()!=b.tobytes()
    update(3,b"{00000000-0000-0000-0000-000000000000}".ljust(64,b"\0"))
    with pytest.raises(ValueError,match="resource identity mismatch"):
        effect_candidate(e,(32,32),profile=r.PROFILE)


@pytest.mark.parametrize("interval",[[.6,.4],[-.1,.5],[0,1.1],[.5,.5],[True,1]])
def test_native_reactive_input_threshold_rejects_invalid(interval):
    from framerudiments.clip_optics import ClipOpticalStack
    stage={"optic":"pulse_blur","optic_amount":0,"audio_drive":{"clock":"programme","motion":{"kind":"audio-graph","scope":"master","node":"signal"},
        "axis":"rms","channels":{"optic_amount":[0,1]},"input_range":interval}}
    with pytest.raises(ValueError,match="threshold range"):
        ClipOpticalStack([stage],(32,32))


def shine_flare_effect(flat=False):
    import base64
    from framerudiments.project_importers.filmora_effects import SHINE_ID
    effect=halation_effect()
    effect.update(id=SHINE_ID,display="Shine Flare 01",paramList=[
        {"name":name,"fxParam":{"paramType":3,"unValue":value}}
        for name,value in (("Angle",-58.38),("Stretch",43.92),("Number",11.49),("Intensity",42.57))])
    resource={"id":59302070,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1,"source":5,
              "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
              "name":"Shine_Flare_1","resourceRate":-1,"user_string":{}}
    data={3:b"{F023D6D0-10C2-43c4-B45A-DE21A92B7F9A}".ljust(64,b"\0"),7:b"\0",
          12:json.dumps(resource).encode(),50:b"Shine Flare 1",130:b"{}"}
    effect["userData"]=[{"key":k,"data":base64.b64encode(v).decode(),"size":len(v)} for k,v in data.items()]
    keys=([{"_time":0,"_value":0,"Interpolation":1},{"_time":.4,"_value":0,"Interpolation":1},
           {"_time":.5666667,"_value":0,"Interpolation":1}] if flat else
          [{"_time":.2,"_value":40,"Interpolation":1,"_rightDerivative":-100},
           {"_time":.6,"_value":0,"Interpolation":1,"_leftDerivative":-100}])
    payload={"Version":3,"ParameterType":0,"keyframeSets":keys,"MD5":"a"*32}
    effect["paramMapList"]=[{"key":3,"name":"Intensity","keyFrame":{"parameter":json.dumps(payload)}}]
    return effect


@pytest.mark.parametrize("flat",[False,True])
def test_filmora_shine_flare_source_clock(flat):
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,PROFILE
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    effect=shine_flare_effect(flat)
    with pytest.raises(ValueError):
        effect_candidate(effect,(96,96),profile=PROFILE)
    result=effect_candidate(effect,(96,96),profile=ANIMATED_PROFILE)
    native=result["native"]
    assert native["optic_angle"]==-58.38 and native["optic_size"]==pytest.approx(.4392) and native["optic_rays"]==11.49
    assert result["comparison"]=="native-source-highlight-rays-not-vendor-kernel"
    assert set(result["curve_sha256"])=={"Intensity"}
    stack=ClipOpticalStack([native],(96,96))
    clock=ClipClock(1000,0,1000,0,1000)
    with Image.new("RGBA",(96,96),"black") as img:
        img.paste("white",(46,46,50,50))
        img.paste((255,255,255,0),(5,5,7,7))
        for t,expected in [(Fraction(2,5),0 if flat else .2),(Fraction(3,5),0),(Fraction(2,5),0 if flat else .2)]:
            sampled,times=stack.sample(clock,t,SimpleNamespace())
            assert times==[str(t)] and sampled[0]["optic_amount"]==expected
            with clip_optical_graph(sampled).render({"source":img},release_linear=True) as out:
                assert out.getchannel("A").tobytes()==img.getchannel("A").tobytes()
                # The graph may canonicalize hidden RGB at transparent pixels.
                assert out.getpixel((2,5))==(0,0,0,255)
                if expected:
                    assert out.crop((38,38,58,58)).tobytes()!=img.crop((38,38,58,58)).tobytes()
                else:
                    assert out.crop((38,38,58,58)).tobytes()==img.crop((38,38,58,58)).tobytes()


def test_filmora_shine_flare_rejects_unknown_resource_and_interpolation():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE
    import base64
    effect=shine_flare_effect()
    row=next(x for x in effect["userData"] if x["key"]==12)
    data=json.loads(base64.b64decode(row["data"]))
    data["resourceRate"]=5
    changed=json.dumps(data).encode()
    row.update(data=base64.b64encode(changed).decode(),size=len(changed))
    with pytest.raises(ValueError,match="Shine Flare resource"):
        effect_candidate(effect,(96,96),profile=ANIMATED_PROFILE)
    effect=shine_flare_effect()
    raw=effect["paramMapList"][0]["keyFrame"]
    data=json.loads(raw["parameter"])
    data["keyframeSets"][0]["Interpolation"]=15
    raw["parameter"]=json.dumps(data)
    with pytest.raises(ValueError,match="interpolation"):
        effect_candidate(effect,(96,96),profile=ANIMATED_PROFILE)


def test_native_shine_flare_preserves_alpha_and_all_controls():
    from framerudiments.optics import render
    from PIL import ImageChops
    with Image.new("RGBA",(128,128),"black") as img:
        img.paste("white",(61,61,67,67))
        img.paste((255,255,255,0),(3,3,10,10))
        config={"optic":"shine_flare","optic_amount":1,"optic_angle":15,"optic_size":.8,"optic_rays":3.5}
        with render(img,config) as baseline:
            assert baseline.getchannel("A").tobytes()==img.getchannel("A").tobytes()
            for key,value in (("optic_angle",38),("optic_size",.3),("optic_rays",7.2)):
                with render(img,{**config,key:value}) as changed:
                    assert ImageChops.difference(baseline.convert("RGB"),changed.convert("RGB")).getbbox()
            assert baseline.getpixel((13,6))==(0,0,0,255)
        with render(img,{**config,"optic_amount":0}) as zero:
            assert zero.tobytes()==img.tobytes()


def test_filmora_shine_flare_materializes_ordered_graph(tmp_path):
    from framerudiments.project_importers.filmora_effects import ANIMATED_PROFILE
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    original,media=fixture(tmp_path)
    with Image.new("RGB",(32,32),"black") as image:
        image.paste("white",(14,14,18,18))
        image.save(media["image"])
    fields=clip_optics_fields()
    fields["effectChainList"][-1]["effectList"]=[shine_flare_effect()]
    # Source clock includes a nonzero opening intensity at the first frame.
    source=tmp_path/"shine.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc).encode()
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,effects_profile=ANIMATED_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"native-shine"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(0)[0] as first, comp.frame(0)[0] as repeated:
            assert first.tobytes()==repeated.tobytes()
            assert first.size==(32,32)
            report=comp.frame_reports()["filmora-clip-0"]
            assert report["sampled_clip_optics"][0]["optic_amount"]==.4
            assert report["clip_optics_times"]==["0"]
    finally:
        comp.close()


def parallax_effect(direction):
    import base64
    from framerudiments.project_importers.filmora_effects import COMPACT_PARALLAX, PARALLAX_LEFT_ID, PARALLAX_IN_ID
    eid=PARALLAX_LEFT_ID if direction=="left" else PARALLAX_IN_ID
    display,rid,name=COMPACT_PARALLAX[eid]
    effect=shine_flare_effect()
    resource={"id":rid,"infoType":7,"is_custom":0,"name":name,"res_sub_type":0,
              "res_type":3,"resourceRate":-1,"sale_mode":1}
    raw=json.dumps(resource).encode()
    effect.update(id=eid,display=display,userData=[{"key":12,"size":len(raw),"data":base64.b64encode(raw).decode()}],
                  paramList=[{"name":"Speed","fxParam":{"paramType":3,"unValue":100.0}}],paramMapList=[])
    return effect


@pytest.mark.parametrize("direction",["left","in"])
def test_filmora_parallax_clip_fraction(direction):
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE, PROFILE
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    effect=parallax_effect(direction)
    with pytest.raises(ValueError):
        effect_candidate(effect,(96,96),profile=PROFILE)
    result=effect_candidate(effect,(96,96),profile=ANIMATED_PROFILE)
    assert result["comparison"]=="clip-relative-2d-zoom-pan-not-vendor-parallax"
    native=result["native"]
    stack=ClipOpticalStack([native],(96,96))
    # Equal normalized phase on dissimilar duration clips, offset trims and
    # both playback directions. Exact time is independent of seek order.
    clocks=[ClipClock(1000,100,500,2000,2400),
            ClipClock(1000,0,2000,0,2000),
            ClipClock(1000,0,1000,0,2000,{"mode":"affine-reverse","source_start":"0","source_end":"2"})]
    with Image.new("RGBA",(96,96),"black") as source:
        source.paste("white",(52,43,59,51))
        for clock in clocks:
            outputs=[]
            for phase in (Fraction(0),Fraction(1,2),Fraction(1),Fraction(1,2)):
                t=clock.playback_start+clock.rate*(clock.end-clock.begin)*phase
                sampled,times=stack.sample(clock,t,SimpleNamespace())
                assert times==[str(phase)]
                assert sampled[0]["optic_scale_x"]==pytest.approx(1+.18*float(phase))
                expected=.06*float(phase) if direction=="left" else 0
                assert sampled[0]["optic_x"]==pytest.approx(expected)
                with clip_optical_graph(sampled).render({"source":source}) as out:
                    outputs.append(out.tobytes())
            assert outputs[0]!=outputs[1] and outputs[1]!=outputs[2] and outputs[1]==outputs[3]


def test_filmora_parallax_rejects_unknown_speed_and_fraction_bound():
    from framerudiments.project_importers.filmora_effects import effect_candidate, ANIMATED_PROFILE
    from framerudiments.clip_optics import ClipOpticalStack
    import base64
    effect=parallax_effect("left")
    effect["paramList"][0]["fxParam"]["unValue"]=90
    with pytest.raises(ValueError,match="speed"):
        effect_candidate(effect,(96,96),profile=ANIMATED_PROFILE)
    effect=parallax_effect("left")
    row=effect["userData"][0]
    info=json.loads(base64.b64decode(row["data"]))
    info["id"]+=1
    raw=json.dumps(info).encode()
    row.update(size=len(raw),data=base64.b64encode(raw).decode())
    with pytest.raises(ValueError,match="identity"):
        effect_candidate(effect,(96,96),profile=ANIMATED_PROFILE)
    stage=effect_candidate(parallax_effect("left"),(96,96),profile=ANIMATED_PROFILE)["native"]
    stage["animation"]["channels"]["optic_x"]["keys"][-1]["time"]="2"
    with pytest.raises(ValueError,match="fraction"):
        ClipOpticalStack([stage],(96,96))


def test_filmora_parallax_materializes_native_graph(tmp_path):
    from framerudiments.project_importers.filmora_effects import ANIMATED_PROFILE
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    original,media=fixture(tmp_path)
    fields=clip_optics_fields()
    fields["effectChainList"][-1]["effectList"]=[parallax_effect("left"),parallax_effect("in")]
    source=tmp_path/"parallax.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc).encode()
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,effects_profile=ANIMATED_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"native-parallax"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.size==(32,32)
            report=comp.frame_reports()["filmora-clip-0"]
            stages=report["sampled_clip_optics"]
            assert len(stages)==2 and stages[0]["optic_x"]>0 and stages[1]["optic_x"]==0
            assert stages[0]["optic_scale_x"]==stages[1]["optic_scale_x"]>1
            assert report["clip_optics_times"][0]==report["clip_optics_times"][1]
    finally:
        comp.close()


def beam_effect(animated=False,flat=False):
    import base64
    from framerudiments.project_importers.filmora_reactive_effects import BEAM_ID
    e=_reactive_filmora_fixture(BEAM_ID,[("Sensitivity",3,0 if flat else .42)])
    def put(key,data):
        row={"key":key,"size":len(data),"data":base64.b64encode(data).decode()}
        e["userData"]=[q for q in e["userData"] if q["key"]!=key]+[row]
    info=json.loads(base64.b64decode(next(q["data"] for q in e["userData"] if q["key"]==12)))
    info["resourceRate"]=6
    put(12,json.dumps(info).encode())
    put(2002,json.dumps([{"name":"Shock_Beam","id":15887414,"res_type":3,"res_sub_type":0,
                         "is_custom":0,"infoType":7,"sale_mode":1,"resourceRate":-1}]).encode())
    if animated or flat:
        keys=([{"_time":.4833333,"_value":0,"Interpolation":1}] if flat else
              [{"_time":0,"_value":0,"Interpolation":1,"_rightDerivative":2},
               {"_time":1,"_value":2,"Interpolation":1,"_leftDerivative":2}])
        payload={"Version":3,"ParameterType":0,"keyframeSets":keys,"MD5":"a"*32}
        e["paramMapList"]=[{"key":3,"name":"Sensitivity","keyFrame":{"parameter":json.dumps(payload)}}]
        if animated:
            put(130,b"{}")
    return e


@pytest.mark.parametrize("animated,flat",[(False,False),(True,False),(False,True)])
def test_dmitri_audio_light_beam_exact_phase_and_rms(animated,flat):
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE,PROGRAMME_PORT
    from framerudiments.project_importers.filmora_effects import effect_candidate
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    stage=effect_candidate(beam_effect(animated,flat),(32,32),profile=PROFILE)["native"]
    assert stage["phase_clock"]=="source" and stage["audio_drive"]["motion"]["node"]==PROGRAMME_PORT
    bins=[0,int(.8*2**31),int(.8*2**31)]
    project=SimpleNamespace(audio_graph_visual_outputs={("master",None,PROGRAMME_PORT):{"rms":bins,"peak":bins}},
                            audio_mix_ref=None)
    stack=ClipOpticalStack([stage],(32,32),project)
    clock=ClipClock(1000,0,1000,0,1000)
    def at(source,index):
        sampled,times=stack.sample(clock,source,SimpleNamespace(programme_audio_time=str(Fraction(index,120)),
                                                               output_seconds=index/120))
        assert times==[str(source)]
        return sampled[0]
    a,b,c=at(Fraction(1,4),1),at(Fraction(1,4),2),at(Fraction(1,2),2)
    assert b["optic_amount"]>a["optic_amount"] and b["optic_phase"]==.25 and c["optic_phase"]==.5
    assert b["optic_sensitivity"]==pytest.approx(0 if flat else .5 if animated else .42)
    assert c["optic_sensitivity"]==pytest.approx(0 if flat else 1 if animated else .42)
    with Image.new("RGBA",(32,32),(0,0,0,128)) as img:
        with clip_optical_graph([b]).render({"source":img}) as first,clip_optical_graph([c]).render({"source":img}) as second:
            assert first.getchannel("A").tobytes()==img.getchannel("A").tobytes()
            assert (first.tobytes()==second.tobytes())==flat
            if flat:
                assert first.tobytes()==img.tobytes()


def test_dmitri_audio_light_beam_phase_and_auxiliary_validation():
    import base64
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE
    from framerudiments.project_importers.filmora_effects import effect_candidate
    from framerudiments.clip_optics import ClipOpticalStack
    e=beam_effect()
    stage=effect_candidate(e,(32,32),profile=PROFILE)["native"]
    bad=dict(stage)
    bad.pop("phase_clock")
    with pytest.raises(ValueError,match="phase clock"):
        ClipOpticalStack([bad],(32,32))
    bad={**stage,"animation":{"clock":"source","channels":{"optic_phase":{"keys":[{"time":0,"value":0}]}}}}
    with pytest.raises(ValueError,match="conflicts"):
        ClipOpticalStack([bad],(32,32))
    row=next(q for q in e["userData"] if q["key"]==2002)
    row.update(data=base64.b64encode(b"[]").decode(),size=2)
    with pytest.raises(ValueError,match="resource chain"):
        effect_candidate(e,(32,32),profile=PROFILE)


@pytest.mark.parametrize("motion",[True,False])
def test_dmitri_motion_phase_blur(motion):
    import base64
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,MOTION_BLUR_ID,PHASE_BLUR_ID
    from framerudiments.clip_optics import clip_optical_graph
    e=shine_flare_effect()
    display,rid,name,marker,label=(("Motion Blur",1849514,"Motion_Blur",b"{F0E988BA-A0C7-452e-95E2-77DC9D51C3C0}",b"Motion Blur") if motion else
        ("Blur",38876,"Blur",b"{0481D1DA-0DE1-459b-A24F-03DBE1A6F71D}",b"Radial Blur"))
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1 if motion else 0,
          "source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
          "name":name,"resourceRate":-1,"user_string":{}}
    if not motion:
        info["resourceState"]=0
    values=[("Blur",3,2.67),("Speed",3,100)] if motion else [("ZoomRate",5,7),("PhaseIncrement",5,56),("alpha",5,27)]
    data={3:marker.ljust(64,b"\0"),7:b"\0",12:json.dumps(info).encode(),50:label}
    e.update(id=MOTION_BLUR_ID if motion else PHASE_BLUR_ID,display=display,paramMapList=[],
             paramList=[{"name":k,"fxParam":{"paramType":typ,"unValue":v}} for k,typ,v in values],
             userData=[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()])
    stage=effect_candidate(e,(128,128),profile=ANIMATED_PROFILE)["native"]
    assert stage["optic"]==("directional" if motion else "drawing_blur")
    assert stage["optic_amount"]==pytest.approx(.0267 if motion else .07)
    if not motion:
        assert stage["optic_mix"]==.27 and stage["optic_angle"]==56
    with Image.new("RGBA",(128,128),"black") as img:
        img.paste("white",(10,15,23,29))
        with clip_optical_graph([stage]).render({"source":img}) as out:
            assert out.tobytes()!=img.tobytes()
    if motion:
        e["paramList"][-1]["fxParam"]["unValue"]=90
    else:
        info["resourceState"]=1
        raw=json.dumps(info).encode()
        row=next(q for q in e["userData"] if q["key"]==12)
        row.update(size=len(raw),data=base64.b64encode(raw).decode())
    with pytest.raises(ValueError):
        effect_candidate(e,(128,128),profile=ANIMATED_PROFILE)


def transition_payload(identity,display,direction,marker,resource,begin,end,aux=None):
    import base64
    data={3:marker.ljust(64,b"\0"),8:direction.to_bytes(4,"little"),12:json.dumps(resource).encode(),80:b"\x01\0\0\0"}
    if aux is not None:
        data[2002]=json.dumps(aux).encode()
    return {"display":display,"id":identity,"virtualTransitionId":identity,"type":5,
            "placeholder":False,"placeholderStatus":0,"includeTrimFrames":False,
            "thisUId":"0a8a5770-13f1-4ddc-bb61-9e7d75dce606","tlBegin":begin,"tlEnd":end,
            "userData":[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()]}


@pytest.mark.parametrize("style,direction,version",[
    ("push_pull",1,3),("push_pull",2,1),("push_pull",3,0),("push_pull",3,2),("fast_blur_zoom",1,0)])
def test_filmora_embedded_transition_exact_fingerprint(monkeypatch,style,direction,version):
    from framerudiments.project_importers import filmora_transitions as tr
    from framerudiments.source_dissolves import SourceDissolves
    from fractions import Fraction
    variants=next(row[1] for row in tr.EMBEDDED_TRANSITIONS.values() if row[0]==style)
    d,marker,resource=variants[version]
    assert d==direction
    # Synthetic schema fixture, pin independently; actual project fingerprint
    # audit uses the real source template outside the repository.
    template=json.dumps({"currentTimelineId":0,"timelineInfos":[]})
    monkeypatch.setitem(tr.EMBEDDED_TRANSITIONS,tr._digest(template),(style,variants))
    begin,end=((0,400000) if direction==1 else (400000,800000) if direction==2 else (400000,1200000))
    q=transition_payload("","",direction,marker,resource,begin,end)
    q.update(timelineId=44,timeline_json_=template,virtualTransitionId="11111111-2222-4333-8444-555555555555")
    clip={"tlBegin":0,"tlEnd":800000,"preTransition" if direction==1 else "postTransition":q}
    candidate=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)
    rows=[(0,800000,0,0,{"type":"image-clip"})]
    if direction==3:
        rows.append((800000,1600000,0,1,{"type":"video-clip"}))
    groups,_=tr.group_centered_dissolves(rows,{(0,0):candidate},(32,32),10_000_000)
    declared=groups[0][4]["source_dissolves"][0]
    assert declared["style"]==style and declared["begin_ticks"]==begin and declared["end_ticks"]==end
    with Image.new("RGBA",(32,32),(255,0,0,127)) as left,Image.new("RGBA",(32,32),(0,0,255,255)) as right:
        with SourceDissolves.blend(left,right,Fraction(0),style) as a,SourceDissolves.blend(left,right,Fraction(1),style) as b:
            assert a.tobytes()==left.tobytes() and b.tobytes()==right.tobytes()
        with SourceDissolves.blend(left,right,Fraction(1,2),style) as a,SourceDissolves.blend(left,right,Fraction(1,2),style) as b:
            assert a.mode=="RGBA" and a.tobytes()==b.tobytes()
    q["timeline_json_"]=template+" "
    with pytest.raises(ValueError,match="embedded Filmora transition recipe"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)


def test_filmora_signal_chain_validates_all_subresources():
    from framerudiments.project_importers import filmora_transitions as tr
    from framerudiments.source_dissolves import SourceDissolves
    from fractions import Fraction
    aux=[{**tr._resource(6321654,"RGB_Glitch_Transition_288477",sale=0,source=5,rate=6),"resourceState":0},
         tr._resource(30869066,"Flashback_Zoom",sale=1,source=5,rate=6),
         tr._resource(1925986,"RGB_Bloom_Transition_529728",sale=0,source=5,rate=6)]
    assert tr._digest(aux)==tr.DATA_SIGNAL_AUX_SHA256
    resource=tr._resource(61704350,"Data_Signal_Crack",sale=1,source=1,rate=-1,sub=203)
    q=transition_payload(tr.DATA_SIGNAL_ID,"Data_Signal_Crack",1,b"{507B66C3-1417-4eab-9B33-ADD00412C94D}",resource,0,400000,aux)
    clip={"tlBegin":0,"tlEnd":800000,"preTransition":q}
    candidate=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)
    assert candidate["optical_edges"][0]["style"]=="signal_crack"
    with Image.new("RGBA",(32,32),(255,0,0,127)) as a,Image.new("RGBA",(32,32),(0,0,255,255)) as b:
        with SourceDissolves.blend(a,b,Fraction(1,2),"signal_crack") as mid:
            assert mid.mode=="RGBA"
    aux[1]["id"]+=1
    clip["preTransition"]=transition_payload(tr.DATA_SIGNAL_ID,"Data_Signal_Crack",1,b"{507B66C3-1417-4eab-9B33-ADD00412C94D}",resource,0,400000,aux)
    with pytest.raises(ValueError,match="resource chain"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)


def test_filmora_mixed_optical_and_standard_edge_graph():
    from framerudiments.project_importers import filmora_transitions as tr
    pre=transition_payload(tr.TRANSITION_ID,"Dissolve",1,b"{E7FC0AAA-D8DD-4ff2-B435-B0052E3B28F0}",tr.RESOURCE,0,200000)
    eid="04C6C71A-E9ED-466C-AA18-90A451309927"
    display,style,variants=tr.DMITRI_OPTICAL_RESOURCES[eid]
    direction,marker,resource=variants[0]
    post=transition_payload(eid,display,direction,marker,resource,600000,800000)
    clip={"tlBegin":0,"tlEnd":800000,"preTransition":pre,"postTransition":post}
    candidate=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)
    assert candidate["native"] is None
    groups,_=tr.group_centered_dissolves([(0,800000,0,0,{"type":"image-clip"})],{(0,0):candidate},(32,32),10_000_000)
    edges=groups[0][4]["source_dissolves"]
    assert [e["style"] for e in edges]==["dissolve",style]
    assert [(e["begin_ticks"],e["end_ticks"]) for e in edges]==[(0,200000),(600000,800000)]
    assert edges[0]["from"] is None and edges[1]["to"] is None
    post["tlBegin"]=100000
    with pytest.raises(ValueError,match="windows overlap"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)


def test_filmora_centered_dissolve_exact_missing_source_variant():
    from framerudiments.project_importers import filmora_transitions as tr
    resource={k:v for k,v in tr.RESOURCE.items() if k!="source"}
    q=transition_payload(tr.TRANSITION_ID,"Dissolve",3,b"{544708E1-2937-4e06-8B2A-2A56BE383860}",resource,600000,1000000)
    clip={"tlBegin":0,"tlEnd":800000,"postTransition":q}
    assert tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)["centered"]["style"]=="dissolve"
    q["userData"]=transition_payload(tr.TRANSITION_ID,"Dissolve",3,b"{E7FC0AAA-D8DD-4ff2-B435-B0052E3B28F0}",resource,600000,1000000)["userData"]
    with pytest.raises(ValueError):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)


def zoom_family_effect(eid,display,params,resource,marker=None,label=None,settings=False,maps=None):
    import base64
    e=shine_flare_effect()
    data={12:json.dumps(resource).encode()}
    if marker is not None:
        data.update({3:marker.ljust(64,b"\0"),7:b"\0",50:label or display.encode()})
    if settings:
        data[130]=b"{}"
    e.update(id=eid,display=display,paramList=[{"name":n,"fxParam":{"paramType":k,"unValue":v}} for n,k,v in params],
             paramMapList=maps or [],userData=[{"key":k,"size":len(v),"data":base64.b64encode(v).decode()} for k,v in data.items()])
    return e


def radial_token_effect(middle_handles=True,type_one=False):
    from framerudiments.project_importers.filmora_effects import RADIAL_ID
    info={"id":1300180,"infoType":7,"is_custom":0,"name":"4_RadialBlur","res_sub_type":0,"res_type":4,"resourceRate":-1,"sale_mode":0}
    keys=[{"_time":0,"Interpolation":15,"_value":50,"_leftDerivative":.5,"_rightDerivative":.5},
          {"_time":.4,"Interpolation":1,"_value":10},
          {"_time":.52,"Interpolation":15,"_value":1,"_leftDerivative":.5,"_rightDerivative":.5}]
    if middle_handles:
        keys[1].update(_leftDerivative=-100,_rightDerivative=-75)
    params=[("BlurIntension",5,10)]
    if type_one:
        params += [("FocusRadius",3,0),("Type",5,1)]
        keys=[{"_time":0,"Interpolation":1,"_value":50,"_rightDerivative":-100},
              {"_time":.4,"Interpolation":1,"_value":10,"_leftDerivative":-100}]
    payload={"Version":3,"ParameterType":1,"_minVal":-100,"_maxVal":100,"_baseRatio":1,"keyframeSets":keys,"MD5":"a"*32}
    return zoom_family_effect(RADIAL_ID,"RadialBlur",params,info,maps=[
        {"key":5,"name":"BlurIntension","keyFrame":{"parameter":json.dumps(payload)}}])


@pytest.mark.parametrize("middle_handles",[True,False])
def test_dmitri_radial_endpoint_comparison_retains_exact_keys(middle_handles):
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,REACTIVE_PROFILE
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    e=radial_token_effect(middle_handles)
    with pytest.raises(ValueError,match="interpolation"):
        effect_candidate(e,(32,32),profile=ANIMATED_PROFILE)
    result=effect_candidate(e,(32,32),profile=REACTIVE_PROFILE)
    assert "token-15-unverified" in result["comparison"] and "BlurIntension" in result["curve_sha256"]
    stack=ClipOpticalStack([result["native"]],(32,32))
    clock=ClipClock(1000,0,1000,0,1000)
    for t,v in [(0,.5),(Fraction(1,5),.3),(Fraction(2,5),.1),(Fraction(13,25),.01)]:
        stage,times=stack.sample(clock,Fraction(t),SimpleNamespace())
        assert stage[0]["optic_amount"]==pytest.approx(v) and times==[str(Fraction(t))]
    raw=e["paramMapList"][0]["keyFrame"]
    data=json.loads(raw["parameter"])
    data["keyframeSets"][0]["_leftDerivative"]=.25
    raw["parameter"]=json.dumps(data)
    with pytest.raises(ValueError,match="endpoint handle"):
        effect_candidate(e,(32,32),profile=REACTIVE_PROFILE)


def test_dmitri_radial_type_one_zero_focus():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE
    e=radial_token_effect(type_one=True)
    result=effect_candidate(e,(32,32),profile=ANIMATED_PROFILE)
    assert result["native"]["optic"]=="zoom_blur" and "type-1" in result["comparison"]
    e["paramList"][1]["fxParam"]["unValue"]=.1
    with pytest.raises(ValueError,match="focus or type"):
        effect_candidate(e,(32,32),profile=ANIMATED_PROFILE)


def test_dmitri_mini_zoom_source_hour_and_pulse_phase():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,MINI_ZOOM_ID
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    info={"id":1861898,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":6,"sale_mode":1,
          "source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":"Mini_zoom","user_string":{}}
    payload={"Version":3,"ParameterType":0,"MD5":"a"*32,"keyframeSets":[
        {"_time":3600,"Interpolation":1,"_value":0,"_rightDerivative":100},
        {"_time":3601,"Interpolation":1,"_value":100,"_leftDerivative":100}]}
    e=zoom_family_effect(MINI_ZOOM_ID,"Mini zoom",[("Range",3,0),("Speed",3,50)],info,
                         b"{E99969C9-DB3E-4d01-9A27-29B1C7CA1271}",b"Mini Zoom",True,
                         [{"name":"Range","key":3,"keyFrame":{"parameter":json.dumps(payload)}}])
    result=effect_candidate(e,(64,64),profile=ANIMATED_PROFILE)
    assert result["native"]["phase_clock"]=="source" and result["native"]["optic_frequency"]==.5
    stack=ClipOpticalStack([result["native"]],(64,64))
    clock=ClipClock(1000,0,2000,3600000,3602000)
    with Image.new("RGBA",(64,64),"black") as img:
        img.paste("white",(8,8,22,22))
        outputs=[]
        for t,amount,phase in [(3600,0,0),(Fraction(7201,2),.5,.25),(3601,1,.5),(Fraction(7201,2),.5,.25)]:
            sampled,times=stack.sample(clock,Fraction(t),SimpleNamespace())
            assert sampled[0]["optic_amount"]==amount and sampled[0]["optic_phase"]==phase
            assert times==[str(Fraction(t))]
            with clip_optical_graph(sampled).render({"source":img}) as rendered:
                outputs.append(rendered.tobytes())
        assert outputs[0]==img.tobytes() and outputs[0]!=outputs[1] and outputs[1]!=outputs[2] and outputs[1]==outputs[3]


def test_dmitri_parallax_zoom_out_strength_speed():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,PARALLAX_OUT_ID
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    from types import SimpleNamespace
    from fractions import Fraction
    info={"id":1938562,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":6,"sale_mode":1,
          "source":5,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
          "name":"Parallax_Smooth_Zoom_Out_223386","user_string":{}}
    e=zoom_family_effect(PARALLAX_OUT_ID,"Parallax Smooth Zoom Out",[("Strength",3,20),("Speed",3,2)],info,
                         b"{2C445B21-9669-47a8-9992-1A623A6CE560}")
    stack=ClipOpticalStack([effect_candidate(e,(32,32),profile=ANIMATED_PROFILE)["native"]],(32,32))
    clock=ClipClock(1000,0,1000,0,1000)
    for t,value in [(0,1.2),(Fraction(1,4),1.1),(Fraction(1,2),1),(1,1)]:
        sampled,_=stack.sample(clock,Fraction(t),SimpleNamespace())
        assert sampled[0]["optic_scale_x"]==pytest.approx(value)


def test_dmitri_highlight_glow_and_psychedelic_rgb_only():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,HIGHLIGHT_GLOW_ID,PSYCHEDELIC_WAVES_ID
    from framerudiments.clip_optics import clip_optical_graph
    common={"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":-1,"sale_mode":1,"source":0,
            "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","user_string":{}}
    e=zoom_family_effect(HIGHLIGHT_GLOW_ID,"Highlight Glow",[("Glow",5,55),("Radius",5,33),("Color",5,-9192),("Intensity",5,81)],
                         {**common,"id":59261666,"name":"Highlight_Glow"},b"{3719CEC2-3A8D-41d5-A572-A70BF288E2CD}",settings=True)
    glow=effect_candidate(e,(64,64),profile=ANIMATED_PROFILE)["native"]
    assert glow["optic"]=="tinted_halation" and glow["optic_radius_px"]==33 and glow["optic_amount"]==.81
    e=zoom_family_effect(PSYCHEDELIC_WAVES_ID,"Psychedelic Waves",[("Range",5,0),("RGB",3,50),("Blur",3,0),("Distort",3,0),("Strength",3,0)],
                         {**common,"id":15795370,"name":"Psychedelic_Waves"},b"{94F6A29D-2CB1-4042-BCF6-B4A620205E07}")
    rgb=effect_candidate(e,(64,64),profile=ANIMATED_PROFILE)["native"]
    assert rgb["optic"]=="rgb_split" and rgb["optic_spread"]==.5
    with Image.new("RGBA",(64,64),"black") as img:
        img.paste("white",(26,26,38,38))
        for stage in (glow,rgb):
            with clip_optical_graph([stage]).render({"source":img}) as out:
                assert out.tobytes()!=img.tobytes()
    e["paramList"][-1]["fxParam"]["unValue"]=1
    with pytest.raises(ValueError,match="active controls"):
        effect_candidate(e,(64,64),profile=ANIMATED_PROFILE)


@pytest.mark.parametrize("ease",["linear","hold","smoothstep","hermite"])
def test_exact_frequency_integral_seek(ease):
    from framerudiments.keyframes import ExactEnvelope
    from fractions import Fraction
    keys=[{"time":"0","value":"0","ease":ease},{"time":"2","value":"2"}]
    if ease=="hermite":
        keys[0]["out_tangent"]="1"
        keys[1]["in_tangent"]="1"
    curve=ExactEnvelope.from_spec({"keys":keys},minimum=0,maximum=2)
    # At t=1/2: linear area=.125, smoothstep area=.0546875.
    expected={"linear":Fraction(1,8),"hold":Fraction(0),"smoothstep":Fraction(7,128),"hermite":Fraction(1,8)}[ease]
    assert curve.integral_from_zero(Fraction(1,2))==expected
    assert curve.integral_from_zero(Fraction(3))==(2 if ease=="hold" else 4)
    assert curve.integral_from_zero(Fraction(1,2))==expected


def test_dmitri_compact_extreme_integrated_frequency():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,EXTREME_ID
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    info={"id":111560,"infoType":7,"is_custom":0,"name":"Extreme","res_sub_type":0,"res_type":3,"resourceRate":-1,"sale_mode":0}
    payload={"Version":3,"ParameterType":0,"MD5":"a"*32,"keyframeSets":[
        {"_time":0,"Interpolation":1,"_value":0,"_rightDerivative":200},
        {"_time":1,"Interpolation":1,"_value":200,"_leftDerivative":200}]}
    e=zoom_family_effect(EXTREME_ID,"Extreme",[("Frequency",3,200),("Pos_X",3,.04),("Pos_Y",3,.04),("Rot_Z",3,.04)],
                         info,maps=[{"name":"Frequency","key":3,"keyFrame":{"parameter":json.dumps(payload)}}])
    stage=effect_candidate(e,(64,64),profile=ANIMATED_PROFILE)["native"]
    stack=ClipOpticalStack([stage],(64,64))
    clock=ClipClock(1000,0,1000,0,1000)
    with Image.new("RGBA",(64,64),"black") as img:
        img.paste("white",(8,8,15,15))
        outputs=[]
        for t,phase in [(Fraction(1,2),.25),(Fraction(3,4),.5625),(Fraction(1,2),.25)]:
            sampled,_=stack.sample(clock,t,SimpleNamespace())
            assert sampled[0]["optic_phase"]==phase
            assert sampled[0]["optic_frequency"]==float(2*t)
            with clip_optical_graph(sampled).render({"source":img}) as out:
                outputs.append(out.tobytes())
        assert outputs[0]!=outputs[1] and outputs[0]==outputs[2]


@pytest.mark.parametrize("authored",[False,True])
def test_dmitri_fast_zoom_compact_defaults(authored):
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,FAST_ZOOM_ID
    info={"id":1856918,"infoType":7,"is_custom":0,"name":"Fast_zoom","res_sub_type":0,"res_type":3,"resourceRate":-1,"sale_mode":1}
    e=zoom_family_effect(FAST_ZOOM_ID,"Fast zoom",[("Speed",3,75)] if authored else [],info)
    result=effect_candidate(e,(64,64),profile=ANIMATED_PROFILE)
    assert result["native"]["optic_frequency"]==(.75 if authored else 1)
    assert result["native"]["phase_clock"]=="clip"
    assert ("comparison_defaults" in result)==(not authored)


def test_dmitri_rotate_blur_and_clone_noop():
    from framerudiments.project_importers.filmora_effects import effect_candidate,ANIMATED_PROFILE,ROTATE_BLUR_ID,CLONE_ID
    from framerudiments.clip_optics import clip_optical_graph
    info={"id":1300168,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,"source":0,"res_sub_type":0,
          "res_type":4,"related_slug":"","name":"4_RotateBlur","resourceRate":-1,"user_string":{}}
    e=zoom_family_effect(ROTATE_BLUR_ID,"RotateBlur",[("BlurRadius",3,.16),("BlurIntension",3,20)],info,
                         b"{5FF9D7B8-565C-4a84-8EF4-3F15B6051AB9}",b"Rotate Blur",True)
    stage=effect_candidate(e,(96,96),profile=ANIMATED_PROFILE)["native"]
    assert stage["optic"]=="radial_spin_blur" and stage["optic_size"]==.16
    with Image.new("RGBA",(96,96),"black") as img:
        img.paste("white",(10,10,20,20))
        with clip_optical_graph([stage]).render({"source":img}) as out:
            assert out.tobytes()!=img.tobytes()
    info={"id":1457916,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":4,"source":0,"res_sub_type":0,
          "res_type":14,"smart_res_relative_path":"","related_slug":"","name":"14_Clone_Dispertion","resourceRate":-1,"user_string":{}}
    e=zoom_family_effect(CLONE_ID,"HumanClone5",[("zoom",3,1.2),("downsampleRatio",5,2),("alpha",5,0)],info,
                         b"{A1510B7D-1BAC-4da0-AE1C-AAAF49B9AA61}",b"Clone Dispersion")
    result=effect_candidate(e,(96,96),profile=ANIMATED_PROFILE)
    assert result["native"] is None and result["enabled"]
    e["paramList"][-1]["fxParam"]["unValue"]=1
    with pytest.raises(ValueError,match="nonzero alpha"):
        effect_candidate(e,(96,96),profile=ANIMATED_PROFILE)


def test_dmitri_adjust_hue_chain_exact_curve():
    import base64
    from framerudiments.project_importers.filmora_effects import effect_candidate,ASSET_PROFILE,ADJUST_HUE_ID
    from framerudiments.clip_optics import ClipOpticalStack
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    info={"id":34807622,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":4,"sale_mode":1,"source":1,
          "res_sub_type":8301,"res_type":83,"smart_res_relative_path":"","related_slug":"","name":"Hue","user_string":{}}
    payload={"Version":3,"ParameterType":0,"MD5":"a"*32,"keyframeSets":[
        {"_time":0,"Interpolation":1,"_value":0,"_rightDerivative":100},
        {"_time":1,"Interpolation":1,"_value":100,"_leftDerivative":100}]}
    e=zoom_family_effect(ADJUST_HUE_ID,"Hue",[("Hue",3,0)],info,b"{03CB6AC9-776C-4244-933F-0721523FC7A1}",
                         settings=True,maps=[{"name":"Hue","key":3,"keyFrame":{"parameter":json.dumps(payload)}}])
    data=json.dumps([{"name":"Allpurpose_Adjust","id":1858902,"res_type":3,"res_sub_type":0,
                     "is_custom":0,"infoType":7,"sale_mode":0,"resourceRate":-1}]).encode()
    e["userData"].append({"key":2002,"size":len(data),"data":base64.b64encode(data).decode()})
    result=effect_candidate(e,(32,32),profile=ASSET_PROFILE)
    stack=ClipOpticalStack([result["native"]],(32,32))
    sampled,_=stack.sample(ClipClock(1000,0,1000,0,1000),Fraction(1,2),SimpleNamespace())
    assert sampled[0]["optic_hue_turns"]==.5 and "Hue" in result["curve_sha256"]


def paired_overlay_videos(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    ffmpeg,_=binaries()
    paths=[]
    for name,colours in (("overlay-colour",["red","blue","green","yellow"]),("overlay-alpha",["black","white","gray","white"])):
        raw=b""
        for colour in colours:
            with Image.new("RGB",(32,32),colour) as img:
                raw+=img.tobytes()
        path=tmp_path/(name+".mp4")
        subprocess.run([ffmpeg,"-v","error","-nostdin","-f","rawvideo","-pix_fmt","rgb24","-s","32x32","-r","4",
                        "-i","pipe:0","-an","-c:v","libx264","-crf","0","-pix_fmt","yuv444p",str(path)],
                       input=raw,check=True,capture_output=True)
        paths.append(path)
    return paths


def test_filmora_pinned_multilayer_overlay_exact_index_and_alpha(tmp_path):
    from framerudiments.project_importers.filmora_effects import effect_candidate,ASSET_PROFILE,ENERGY_OVERLAY_ID
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    info={"id":9715818,"infoType":7,"is_custom":0,"name":"Energy_VFX_Overlay_12_16-9","related_slug":"",
          "res_sub_type":0,"res_type":4,"resourceRate":-1,"sale_mode":1}
    e=zoom_family_effect(ENERGY_OVERLAY_ID,"Energy VFX Overlay 12 16-9",[],info)
    with pytest.raises(ValueError,match="paired color/alpha"):
        effect_candidate(e,(32,32),profile=ASSET_PROFILE)
    color,alpha=paired_overlay_videos(tmp_path)
    assets={f"effect-overlay:{ENERGY_OVERLAY_ID}:color":color,f"effect-overlay:{ENERGY_OVERLAY_ID}:alpha":alpha}
    candidate=effect_candidate(e,(32,32),profile=ASSET_PROFILE,assets=assets)
    assert len(candidate["asset_sha256"])==2
    stack=ClipOpticalStack([candidate["native"]],(32,32))
    clock=ClipClock(1000,0,2000,1000,3000)
    with Image.new("RGBA",(32,32),(20,30,40,127)) as source:
        outputs=[]
        for phase,index in [(Fraction(0),0),(Fraction(1,4),1),(Fraction(1,2),2),(Fraction(1,4),1)]:
            sampled,times=stack.sample(clock,Fraction(1)+2*phase,SimpleNamespace())
            assert times==[str(phase)] and sampled[0]["frame"]==index
            graph=clip_optical_graph(sampled)
            with graph.render({"source":source}) as out:
                assert out.getchannel("A").tobytes()==source.getchannel("A").tobytes()
                outputs.append(out.tobytes())
        assert outputs[0]==source.tobytes() and outputs[1]!=outputs[0] and outputs[1]==outputs[3]
        assert outputs[2]!=outputs[1]
    alpha.write_bytes(alpha.read_bytes()+b"changed")
    with pytest.raises(ValueError,match="hash mismatch"):
        stack.sample(clock,Fraction(2),SimpleNamespace())


def test_filmora_pinned_overlay_materialized_input_ledger(tmp_path):
    from framerudiments.project_importers.filmora_effects import ASSET_PROFILE,ENERGY_OVERLAY_ID
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    original,media=fixture(tmp_path)
    color,alpha=paired_overlay_videos(tmp_path)
    media.update({f"effect-overlay:{ENERGY_OVERLAY_ID}:color":color,f"effect-overlay:{ENERGY_OVERLAY_ID}:alpha":alpha})
    info={"id":9715818,"infoType":7,"is_custom":0,"name":"Energy_VFX_Overlay_12_16-9","related_slug":"",
          "res_sub_type":0,"res_type":4,"resourceRate":-1,"sale_mode":1}
    fields=clip_optics_fields()
    fields["effectChainList"][-1]["effectList"]=[zoom_family_effect(ENERGY_OVERLAY_ID,"Energy VFX Overlay 12 16-9",[],info)]
    source=tmp_path/"overlay-src.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc).encode()
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,effects_profile=ASSET_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"native-overlay"
    publish(plan,out)
    project=Project.load(out/"project.json")
    comp=Compositor(project,layer_cache=False)
    try:
        from pathlib import Path
        refs={Path(r["path"]).name for r in project.inputs}
        assert {"overlay-colour.mp4","overlay-alpha.mp4"}<=refs
        with comp.frame(0)[0] as first,comp.frame(1)[0] as second:
            assert first.size==second.size==(32,32)
            assert comp.frame_reports()["filmora-clip-0"]["sampled_clip_optics"][0]["frame"]>=0
    finally:
        comp.close()


def test_cubic_bezier_envelope_continuous_nonlinear_time():
    from framerudiments.keyframes import CubicBezierEnvelope
    from fractions import Fraction
    spec={"segments":[{"start":"0","end":"2.5","from":"1","to":"1.15","control":[.4,.1,.6,.8]},
                      {"start":"2.5","end":"5","from":"1.15","to":"1","control":[.4,.1,.6,.8]}]}
    curve=CubicBezierEnvelope.from_spec(spec,minimum=.01,maximum=10)
    assert curve.sample(Fraction(0))==1 and curve.sample(Fraction(5,2))==Fraction(23,20)
    mid=curve.sample(Fraction(5,4))
    assert float(mid)==pytest.approx(1.069375)
    assert curve.sample(Fraction(5))==1 and curve.sample(Fraction(5,4))==mid
    spec["segments"][1]["from"]="1.14"
    with pytest.raises(ValueError,match="contiguous"):
        CubicBezierEnvelope.from_spec(spec,minimum=.01,maximum=10)


def test_filmora_kuai_suo_installed_graph_fingerprint(tmp_path,monkeypatch):
    import base64
    from framerudiments.project_importers import filmora_effects as fx,pin
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    info={"id":58980414,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":4,"sale_mode":0,
          "source":1,"res_sub_type":302,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":"Kuai_Suo","user_string":{}}
    e=zoom_family_effect(fx.KUAI_SUO_ID,"Kuai Suo",[],info,b"{9C9B67C9-4D3A-4276-BF14-ECE490DFB35D}",b"Zoom Effect")
    aux=[{"id":34544702,"infoType":7,"is_custom":0,"sale_mode":0,"res_sub_type":0,"res_type":3,
          "related_slug":"","name":"Allpurpose_BlendMode","resourceRate":-1},
         {"name":"Allpurpose_Position","id":1866698,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":0,"resourceRate":-1}]
    raw=json.dumps(aux).encode()
    e["userData"].append({"key":2002,"size":len(raw),"data":base64.b64encode(raw).decode()})
    with pytest.raises(ValueError,match="pinned declarative"):
        fx.effect_candidate(e,(64,64),profile=fx.ASSET_PROFILE)
    # Synthetic metadata fingerprint; actual installed graph separately audited.
    path=tmp_path/"graph.json"
    path.write_text(json.dumps({"nodes":[{"type":"Bezier_Curve_Node","atime_start_pos":str(i*2.5),
        "atime_end_pos":str((i+1)*2.5),"param_start_value":"1" if i%2==0 else "1.15",
        "param_end_value":"1.15" if i%2==0 else "1","control_point0_x":.4,"control_point0_y":.1,
        "control_point1_x":.6,"control_point1_y":.8} for i in range(4)]}),encoding="utf-8")
    monkeypatch.setattr(fx,"KUAI_GRAPH_SHA",pin(path)["sha256"])
    assets={f"effect-graph:{fx.KUAI_SUO_ID}":path}
    candidate=fx.effect_candidate(e,(64,64),profile=fx.ASSET_PROFILE,assets=assets)
    assert candidate["source_graph_sha256"]==pin(path)["sha256"]
    stack=ClipOpticalStack([candidate["native"]],(64,64))
    clock=ClipClock(1000,0,10000,1000,11000)
    with Image.new("RGBA",(64,64),"black") as source:
        source.paste("white",(10,10,20,20))
        results=[]
        for t,scale in [(1,1),(Fraction(7,2),1.15),(6,1),(Fraction(7,2),1.15)]:
            sampled,_=stack.sample(clock,Fraction(t),SimpleNamespace())
            assert sampled[0]["optic_scale_x"]==scale
            with clip_optical_graph(sampled).render({"source":source}) as out:
                results.append(out.tobytes())
        assert results[0]==results[2] and results[1]==results[3] and results[0]!=results[1]
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="graph version"):
        fx.effect_candidate(e,(64,64),profile=fx.ASSET_PROFILE,assets=assets)


def test_dmitri_turbulence_actual_defaults_and_audio_phase():
    from framerudiments.project_importers.filmora_effects import effect_candidate
    from framerudiments.project_importers.filmora_reactive_effects import PROFILE,TURBULENCE_ID,PROGRAMME_PORT
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    result=effect_candidate(_reactive_filmora_fixture(TURBULENCE_ID), (64,64),profile=PROFILE)
    native=result["native"]
    assert native["audio_drive"]["input_range"]==[0,.32] and native["audio_drive"]["input_power"]==.33
    assert native["audio_drive"]["motion"]["node"]==PROGRAMME_PORT
    assert result["comparison_defaults"]["frequency_max"]==5000
    bins=[0,int(.16*2**31),int(.32*2**31)]
    project=SimpleNamespace(audio_graph_visual_outputs={("master",None,PROGRAMME_PORT):{"rms":bins,"peak":bins}},
                            audio_mix_ref=None)
    stack=ClipOpticalStack([native],(64,64),project)
    clock=ClipClock(1000,0,1000,0,1000)
    def sample(t,i):
        return stack.sample(clock,t,SimpleNamespace(programme_audio_time=str(Fraction(i,120)),output_seconds=i/120))[0]
    quiet,mid,loud=sample(Fraction(1,4),1),sample(Fraction(1,4),2),sample(Fraction(1,4),3)
    assert quiet[0]["optic_amount"]==0 and 0<mid[0]["optic_amount"]<loud[0]["optic_amount"]
    assert loud[0]["optic_amount"]==pytest.approx(.425)
    assert mid[0]["optic_phase"]==pytest.approx(.25)
    with Image.new("RGBA",(64,64),"black") as img:
        img.paste("white",(10,10,20,20))
        with clip_optical_graph(quiet).render({"source":img}) as a,clip_optical_graph(loud).render({"source":img}) as b:
            assert a.tobytes()==img.tobytes() and b.tobytes()!=img.tobytes()


def stacked_overlay_video(tmp_path):
    import subprocess
    from framerudiments.encoding import binaries
    ffmpeg,_=binaries()
    raw=b""
    for color,mask in (("red","black"),("red","white"),("green","gray"),("blue","white")):
        with Image.new("RGB",(32,64),color) as img:
            img.paste(mask,(0,32,32,64))
            raw+=img.tobytes()
    path=tmp_path/"stacked.mp4"
    subprocess.run([ffmpeg,"-v","error","-nostdin","-f","rawvideo","-pix_fmt","rgb24","-s","32x64","-r","4",
                    "-i","pipe:0","-an","-c:v","libx264","-crf","0","-pix_fmt","yuv444p",str(path)],
                   input=raw,check=True,capture_output=True)
    return path


def test_native_stacked_overlay_plus_lut_sequence_loop(tmp_path):
    from framerudiments.project_importers import pin
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    video=stacked_overlay_video(tmp_path)
    cube=tmp_path/"invert.cube"
    cube.write_text("LUT_3D_SIZE 2\n"+"".join(f"{1-r} {1-g} {1-b}\n" for b in range(2) for g in range(2) for r in range(2)),encoding="utf-8")
    stages=[{"optic":"sequence","stages":[
        {"optic":"pinned_video_overlay","asset":pin(video),"layout":"stacked_vertical_color_alpha","blend":"screen","optic_mix":1,"clock":"clip_loop"},
        {"optic":"pinned_lut","asset":pin(cube),"encoding":"cube-3d-red-fastest","optic_mix":1}]}]
    stack=ClipOpticalStack(stages,(32,32))
    clock=ClipClock(1000,0,2000,0,2000)
    with Image.new("RGBA",(32,32),(20,30,40,127)) as source:
        outputs=[]
        for time,index in [(Fraction(0),0),(Fraction(1,4),1),(Fraction(5,4),1),(Fraction(0),0)]:
            sampled,times=stack.sample(clock,time,SimpleNamespace())
            assert [s["optic"] for s in sampled]==["pinned_video_overlay","pinned_lut"]
            assert times==[str(time),None] and sampled[0]["frame"]==index
            with clip_optical_graph(sampled).render({"source":source}) as result:
                assert result.getchannel("A").tobytes()==source.getchannel("A").tobytes()
                outputs.append(result.getpixel((16,16)))
        # LUT must run after red screen, producing a lower red output.
        assert outputs[0][0]>outputs[1][0] and outputs[1][0]<5
        assert outputs[0]==outputs[3] and outputs[1]==outputs[2]
    stages[0]["stages"].append({"optic":"sequence","stages":[]})
    with pytest.raises(ValueError,match="non-nested"):
        ClipOpticalStack(stages,(32,32))


def test_filmora_installed_dark_and_glow_resource_bindings(tmp_path,monkeypatch):
    import base64
    import numpy as np
    from framerudiments.project_importers import filmora_effects as fx,pin
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    color,second=paired_overlay_videos(tmp_path)
    stacked=stacked_overlay_video(tmp_path)
    lut=tmp_path/"tiled.png"
    values=np.zeros((512,512,3),dtype=np.uint8)
    for b in range(64):
        for g in range(64):
            for r in range(64):
                values[(b//8)*64+g,(b%8)*64+r]=[round(r*255/63),round(g*255/63),round(b*255/63)]
    Image.fromarray(values).save(lut)
    graph=tmp_path/"metadata.json"
    graph.write_text('{"nodes":[],"connections":[]}',encoding="utf-8")
    monkeypatch.setattr(fx,"DARK_GRAPH_SHA",pin(graph)["sha256"])
    monkeypatch.setattr(fx,"GLOW_GRAPH_SHA",pin(graph)["sha256"])
    blend={"id":34544702,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
           "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":"Allpurpose_BlendMode","resourceRate":-1}
    for dark in (True,False):
        eid=fx.DARK_SPELL_ID if dark else fx.FILM_GLOW_ID
        info={"id":61417990 if dark else 63533854,"infoType":7,"is_custom":0,"smart_resource":0,
              "sale_mode":1,"source":1,"res_sub_type":302,"res_type":3,"related_slug":"",
              "name":"Dark_Spell_03" if dark else "Film_Glow_Leak","resourceRate":-1,"user_string":{}}
        if dark:
            info["smart_res_relative_path"]=""
        aux=[blend] if dark else [{**blend,"id":59474354,"sale_mode":1,"name":"AR_Lut_Color_Filter"},blend,
            {**blend,"id":61420282,"sale_mode":1,"source":5,"resourceState":0,"name":"Resolution_Adaptation","user_string":{}}]
        marker,label=(b"{586D5F9D-68B6-4e14-A643-0A7E5E092A6B}",b"Dark Spell 03") if dark else (
            b"{07066FAC-BCBC-43b0-B1A8-3F4AB38D83E0}",b"Film Glow Leak")
        e=zoom_family_effect(eid,info["name"],[] if dark else [("Filter",5,100)],info,marker,label)
        raw=json.dumps(aux).encode()
        e["userData"].append({"key":2002,"size":len(raw),"data":base64.b64encode(raw).decode()})
        assets={f"effect-graph:{eid}":graph,f"effect-overlay:{eid}:color":color if dark else stacked,
                (f"effect-overlay:{eid}:second" if dark else f"effect-lut:{eid}"):second if dark else lut}
        with pytest.raises(ValueError,match="original local assets"):
            fx.effect_candidate(e,(32,32),profile=fx.ASSET_PROFILE)
        r=fx.effect_candidate(e,(32,32),profile=fx.ASSET_PROFILE,assets=assets)
        assert r["native"]["optic"]=="sequence" and len(r["asset_sha256"])==3
        stack=ClipOpticalStack([r["native"]],(32,32))
        sampled,_=stack.sample(ClipClock(1000,0,1000,0,1000),Fraction(1,4),SimpleNamespace())
        assert [s["optic"] for s in sampled]==["pinned_video_overlay","pinned_video_overlay" if dark else "pinned_lut"]
        with Image.new("RGBA",(32,32),(80,90,100,127)) as image,clip_optical_graph(sampled).render({"source":image}) as out:
            assert out.getchannel("A").tobytes()==image.getchannel("A").tobytes()
            assert out.tobytes()!=image.tobytes()


def test_dmitri_gaga_mirror_repeat_native_graph(tmp_path):
    from framerudiments.project_importers.filmora_effects import GAGA_ID, ANIMATED_PROFILE, effect_candidate
    from framerudiments.clip_optics import clip_optical_graph
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    info={"id":42069,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1,"source":1,
          "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
          "name":"Gaga","resourceRate":-1,"user_string":{}}
    effect=zoom_family_effect(GAGA_ID,"Gaga",[("alpha",5,56)],info,
                             b"{5C61B246-1540-4005-BC60-2F64DD8A8A60}")
    stage=effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)["native"]
    assert stage=={"optic":"mirror_repeat_2x2","optic_mix":.56}
    with Image.new("RGBA",(32,32),"red") as src:
        src.paste("blue",(0,16,32,32))
        with clip_optical_graph([{**stage,"optic_mix":1}]).render({"source":src}) as image:
            assert image.getpixel((4,2))==image.getpixel((20,2))==(0,0,255,255)
            assert image.getpixel((4,13))==image.getpixel((20,18))==(255,0,0,255)
            assert image.getpixel((4,30))==image.getpixel((20,30))==(0,0,255,255)
        with clip_optical_graph([stage]).render({"source":src}) as image:
            assert image.getpixel((4,2))[:3]==(112,0,142)
            expected=image.getpixel((4,2))
        with clip_optical_graph([{**stage,"optic_mix":0}]).render({"source":src}) as image:
            assert image.tobytes()==src.tobytes()
        original,media=fixture(tmp_path)
        src.convert("RGB").save(media["image"])
    fields=clip_optics_fields()
    fields["effectChainList"][-1]["effectList"]=[effect]
    source=tmp_path/"gaga.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,effects_profile=ANIMATED_PROFILE)
    assert not plan.blockers
    out=tmp_path/"native-gaga"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((4,2))[:3]==expected[:3]
                assert comp.frame_reports()["filmora-clip-0"]["clip_optics"]==[stage]
    finally:
        comp.close()
    effect["paramList"][0]["fxParam"]["unValue"]=101
    with pytest.raises(ValueError):
        effect_candidate(effect,(32,32),profile=ANIMATED_PROFILE)


def test_mirror_repeat_odd_size_and_transparency():
    from framerudiments.optics import render
    with Image.new("RGBA",(7,5),(200,100,20,127)) as src:
        with render(src,{"optic":"mirror_repeat_2x2"}) as out:
            assert out.size==(7,5)
            assert out.getchannel("A").getextrema()==(127,127)


def test_filmora_vlog_pinned_red_mask_native_edge(tmp_path,monkeypatch):
    import hashlib
    import subprocess
    from fractions import Fraction
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.project_importers import filmora_transitions as tr
    from framerudiments.source_dissolves import SourceDissolves
    from framerudiments.pinned_overlay import validated_single

    original,media=fixture(tmp_path)
    ffmpeg,_=binaries()
    asset=tmp_path/"mask.mkv"
    # Synthetic exact red-channel mask: black, split red, all red.
    # No vendor asset is distributed with the test.
    with Image.new("RGB",(32,32),"black") as a,Image.new("RGB",(32,32),"black") as b,Image.new("RGB",(32,32),"red") as c:
        b.paste("red",(16,0,32,32))
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
                        "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(asset)],
                       input=a.tobytes()+b.tobytes()+c.tobytes(),check=True,timeout=30)
    digest=hashlib.sha256(asset.read_bytes()).hexdigest()
    monkeypatch.setattr(tr,"VLOG_MASK_SHA256",digest)
    monkeypatch.setattr(tr,"VLOG_MASK_GEOMETRY",(32,32,3,25))
    q=transition_payload(tr.VLOG_MASK_ID,tr.VLOG_MASK_DISPLAY,2,tr.VLOG_MASK_MARKER,tr.VLOG_MASK_RESOURCE,0,800000)
    binding=f"transition-mask:{tr.VLOG_MASK_ID}"
    clip={"tlBegin":0,"tlEnd":800000,"postTransition":q}
    with pytest.raises(ValueError,match="binding required"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)
    candidate=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000,assets={binding:asset})
    edge=candidate["optical_edges"][0]
    assert edge["mask_channel"]=="red" and edge["mask_asset"]["sha256"]==digest
    ref,video=validated_single(edge["mask_asset"],"rgb")
    with Image.new("RGBA",(32,32),(255,255,255,128)) as a,Image.new("RGBA",(32,32)) as b:
        with SourceDissolves.blend(a,b,Fraction(1,2),"pinned_mask",(ref,"red",video)) as mid:
            assert mid.getpixel((4,4))==(255,255,255,128)
            assert mid.getpixel((28,4))==(0,0,0,0)
        with SourceDissolves.blend(a,b,Fraction(0),"pinned_mask",(ref,"red",video)) as first:
            assert first.tobytes()==a.tobytes()
        with SourceDissolves.blend(a,b,Fraction(1),"pinned_mask",(ref,"red",video)) as last:
            assert last.tobytes()==b.tobytes()
    media[binding]=asset
    with Image.new("RGB",(32,32),"white") as image:
        image.save(media["image"])
    source=tmp_path/"vlog-edge.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]["postTransition"]=q
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,transition_profile=tr.OPTICAL_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"vlog-output"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (1,0,1):
            with comp.frame(n)[0] as image:
                assert image.getpixel((4,4))==(255,255,255)
                assert image.getpixel((28,4))==((0,0,0) if n else (255,255,255))
            report=comp.frame_reports()["filmora-clip-0"]["source_dissolve"]
            assert report["mask_sha256"]==digest and report["mask_channel"]=="red"
    finally:
        comp.close()
    monkeypatch.setattr(tr,"VLOG_MASK_SHA256","0"*64)
    with pytest.raises(ValueError,match="fingerprint"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000,assets={binding:asset})


@pytest.mark.parametrize("family",["gradient","flashing","burning"])
def test_dmitri_subject_outline_keyed_native_clip(tmp_path,family):
    from framerudiments.project_importers import filmora_effects as fx
    from framerudiments.project_importers.filmora_basic import default_basic_candidate
    from framerudiments.project_importers.filmora_chroma import PROFILE as CHROMA_PROFILE
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from framerudiments.clip_optics import ClipOpticalStack,clip_optical_graph
    from framerudiments.video_clip import ClipClock
    from fractions import Fraction
    from types import SimpleNamespace
    eid={"gradient":fx.HUMAN_BORDER_ID,"flashing":fx.FLASHING_OUTLINE_ID,"burning":fx.BURNING_OUTLINE_ID}[family]
    display,rid,name,source,marker,label=fx.SUBJECT_OUTLINES[eid]
    info={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":4,"source":source,
          "res_sub_type":0,"res_type":14,"smart_res_relative_path":"","related_slug":"",
          "name":name,"resourceRate":-1,"user_string":{}}
    params={"gradient":[("Size",3,3.069999933),("Blur",3,3.730000019),("Edge_Thickness",3,12.0),
                        ("Edge_Feather",3,17.4699993),("Start",5,-65336),("End",5,-2253279)],
            "flashing":[],
            "burning":[("uRadius",3,1.860000014),("duration",3,.001000000047),("uEclosion",5,46),("segment",3,1.0)]}[family]
    effect=zoom_family_effect(eid,display,params,info,marker,label)
    result=fx.effect_candidate(effect,(32,32),profile=fx.ANIMATED_PROFILE)
    assert result["requires_source_matte"] and result["raw_controls"]=={k:v for k,_,v in params}
    stage=result["native"]
    stack=ClipOpticalStack([stage],(32,32))
    clock=ClipClock(10,0,10,0,10)
    sampled,_=stack.sample(clock,Fraction(0),SimpleNamespace())
    sampled_later,_=stack.sample(clock,Fraction(1,16),SimpleNamespace())
    if family!="gradient":
        assert sampled!=sampled_later
    with Image.new("RGBA",(32,32)) as image:
        image.paste((255,0,0,255),(12,12,20,20))
        graph=clip_optical_graph(sampled)
        with graph.render({"source":image}) as out:
            assert out.getpixel((16,16))==(255,0,0,255)
            assert out.getpixel((11,16))[3]>0
        # A preceding effect must not redefine original subject coverage.
        earlier={"optic":"layer_style","style":{"style_type":"outline","style_width":2,"style_color":"#ffffff"}}
        graph=clip_optical_graph([earlier,*sampled])
        assert any(n.kind=="layer_style" and n.inputs==("source",) for n in graph.nodes.values())
        with graph.render({"source":image}) as out:
            assert out.getpixel((16,16))==(255,0,0,255)
    # Active outline import must not infer a subject from RGB edges.
    no_key=default_basic_clip_fields()
    no_key["effectChainList"].insert(1,{"name":"Effect","effectList":[effect]})
    with pytest.raises(ValueError,match="active source chroma matte"):
        default_basic_candidate(no_key,canvas=(32,32),effects_profile=fx.ANIMATED_PROFILE)
    fields=chroma_clip_fields()
    fields["effectChainList"]=[c for c in fields["effectChainList"] if c["name"]!="Effect"]
    fields["effectChainList"].insert(2,{"name":"Effect","effectList":[effect]})
    original,media=fixture(tmp_path)
    with Image.new("RGB",(32,32),(0x12,0x34,0x56)) as image:
        image.paste("red",(12,12,20,20))
        image.save(media["image"])
    source=tmp_path/"outline.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0].update(fields)
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,chroma_profile=CHROMA_PROFILE,effects_profile=fx.ANIMATED_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"outline-native"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((16,16))==(255,0,0)
                assert image.getpixel((11,16))!=(0,0,0)
    finally:
        comp.close()


def test_filmora_morph_coverage_graph_and_native_clip(tmp_path):
    from fractions import Fraction
    from framerudiments.effect_graph import EffectGraph
    from framerudiments.source_dissolves import SourceDissolves
    from framerudiments.project_importers import filmora_transitions as tr
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    eid="332477CB-A441-4b5d-A2D4-BF842B7298B2"
    display,style,variants=tr.DMITRI_OPTICAL_RESOURCES[eid]
    direction,marker,resource=variants[0]
    q=transition_payload(eid,display,direction,marker,resource,0,800000)
    clip={"tlBegin":0,"tlEnd":800000,"postTransition":q}
    candidate=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)
    assert candidate["optical_edges"][0]["style"]=="coverage_morph"
    with Image.new("RGBA",(32,32)) as a,Image.new("RGBA",(32,32)) as b:
        a.paste("red",(2,8,10,24))
        b.paste("blue",(22,8,30,24))
        spec={"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
                       {"id":"m","type":"transition","inputs":["a","b"],"transition_style":style,"progress":.5}],"output":"m"}
        graph=EffectGraph(spec)
        with graph.render({"a":a,"b":b}) as mid:
            assert mid.getpixel((5,16))[3]==mid.getpixel((26,16))[3]==0
            assert mid.getpixel((16,16))[3]==255
        with SourceDissolves.blend(a,b,Fraction(0),style) as first,SourceDissolves.blend(a,b,Fraction(1),style) as last:
            assert first.tobytes()==a.tobytes() and last.tobytes()==b.tobytes()
    original,media=fixture(tmp_path)
    with Image.new("RGBA",(32,32)) as still:
        still.paste((255,0,0,255),(4,4,28,28))
        still.save(media["image"])
    source=tmp_path/"morph.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]["postTransition"]=q
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,transition_profile=tr.OPTICAL_PROFILE)
    assert not plan.blockers,plan.blockers
    out=tmp_path/"morph-native"
    publish(plan,out)
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((5,16))==((0,0,0) if n else (255,0,0))
                assert image.getpixel((16,16))[0]>100
            assert comp.frame_reports()["filmora-clip-0"]["source_dissolve"]["style"]==style
    finally:
        comp.close()


def test_native_opaque_morph_aligns_reliably_identifiable_subjects():
    from framerudiments.effect_graph_morph import coverage_morph
    with Image.new("RGBA",(32,32),"black") as a,Image.new("RGBA",(32,32),"black") as b:
        a.paste("red",(2,8,10,24))
        b.paste("blue",(22,8,30,24))
        with coverage_morph(a,b,.5) as mid:
            assert mid.getpixel((5,16))[:3]==mid.getpixel((26,16))[:3]==(0,0,0)
            assert mid.getpixel((16,16))[0]>100 and mid.getpixel((16,16))[2]>100


def test_filmora_glitch_sfx_original_audio_native_mix(tmp_path,monkeypatch):
    import subprocess
    import hashlib
    from framerudiments.encoding import binaries
    from framerudiments.audio_decode import prepare_decoded_audio
    from framerudiments.project_importers import filmora_transitions as tr
    from framerudiments.project_importers.filmora_audio_layout import PROFILE as AUDIO_LAYOUT,RATE_PROFILE
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from fractions import Fraction
    import numpy as np
    original,media=fixture(tmp_path)
    with wave.open(str(media["sound"]),"wb") as out:
        out.setparams((2,2,48000,0,"NONE","not compressed"))
        out.writeframes(bytes(3840*4))
    ffmpeg,ffprobe=binaries()
    asset=tmp_path/"synthetic-effect.mp3"
    # A generated test signal, not the actual Filmora sound or any music.
    subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:sample_rate=44100:duration=0.2",
                    "-ac","2","-c:a","libmp3lame",str(asset)],check=True,timeout=30)
    digest=hashlib.sha256(asset.read_bytes()).hexdigest()
    monkeypatch.setattr(tr,"SFX_GLITCH_SHA256",digest)
    receipt,decode_path=prepare_decoded_audio(asset,tmp_path/"decoded",stream_index=0,ffmpeg=ffmpeg,ffprobe=ffprobe,max_bytes=2*1024**2)
    q=transition_payload(tr.SFX_GLITCH_ID,tr.SFX_GLITCH_DISPLAY,2,tr.SFX_GLITCH_MARKER,tr.SFX_GLITCH_RESOURCE,400000,800000)
    q["paramList"]=[{"name":"VolumeGain","fxParam":{"paramType":2,"unValue":-3.0}}]
    key=f"transition-audio:{tr.SFX_GLITCH_ID}"
    decode_key=f"transition-audio-decode:{tr.SFX_GLITCH_ID}"
    clip={"tlBegin":0,"tlEnd":800000,"postTransition":q}
    with pytest.raises(ValueError,match="explicit local original audio"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000)
    media.update({key:asset,decode_key:decode_path})
    candidate=tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000,assets=media)
    assert candidate["optical_edges"][0]["style"]=="sfx_rgb_glitch"
    sound=candidate["transition_audio"][0]
    assert sound["original"]["sha256"]==digest and sound["gain_stage"]["controls"]["VolumeGain"]=="-3"
    source=tmp_path/"glitch.wfp"
    with ZipFile(original) as src,ZipFile(source,"w") as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name.endswith("timeline.wesproj"):
                doc=json.loads(raw)
                doc["timelineInfos"][0]["trackInfos"][0]["clipList"][0]["postTransition"]=q
                raw=json.dumps(doc)
            dst.writestr(name,raw)
    plan=importer_for(source).compile(source,media,transition_profile=tr.OPTICAL_PROFILE,
                                      audio_layout_profile=AUDIO_LAYOUT,audio_rate_profile=RATE_PROFILE)
    assert not plan.blockers,plan.blockers
    assert plan.audio_mix["sample_rate"]==48000 and plan.audio_mix["channels"]==2
    assert len(plan.audio_mix["clips"])==2
    sfx=plan.audio_mix["clips"][1]
    assert sfx["timeline_start_sample"]==1920 and sfx["sample_count"]==1920
    assert sfx["retime"]=={"mode":"varispeed","direction":"forward","source_start":"0",
                           "source_end":str(receipt["decoded"]["sample_count"]),"source_rate":44100}
    assert sfx["effect_graph"]["nodes"][0]["type"]=="gain_db"
    out=tmp_path/"native-sfx"
    publish(plan,out)
    with wave.open(str(out/"audio-mix.wav"),"rb") as stream:
        assert stream.getframerate()==48000 and stream.getnframes()==3840
        pcm=np.frombuffer(stream.readframes(3840),dtype="<i4").reshape(-1,2)
        assert not np.any(pcm[:1920]) and np.any(pcm[1920:])
    comp=Compositor(Project.load(out/"project.json"),layer_cache=False)
    try:
        with comp.frame(1)[0] as image:
            assert image.getpixel((16,16))[0]>0
        assert comp.frame_reports()["filmora-clip-0"]["source_dissolve"]["style"]=="sfx_rgb_glitch"
    finally:
        comp.close()
    from framerudiments.source_dissolves import SourceDissolves
    with Image.new("RGBA",(32,32),"red") as a,Image.new("RGBA",(32,32)) as b:
        with SourceDissolves.blend(a,b,Fraction(1,2),"sfx_rgb_glitch") as mid:
            assert mid.tobytes()!=Image.blend(a,b,.5).tobytes()
    monkeypatch.setattr(tr,"SFX_GLITCH_SHA256","0"*64)
    with pytest.raises(ValueError,match="fingerprint"):
        tr.transition_candidate(clip,tr.OPTICAL_PROFILE,10_000_000,assets=media)
