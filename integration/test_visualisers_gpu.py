"""Real engine acceptance, run explicitly in the GPU CI job (never silently skipped)."""

from array import array
import json
import os
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageStat
import pytest

from framerudiments.projectm_backend import ProjectMBackend, PROJECTM_COMMIT
from framerudiments.visualisers import ButterchurnBackend, ASSETS
from framerudiments.demo import create_demo, add_demo_effects
from framerudiments.io import read_json, write_json
from framerudiments.render import render
from framerudiments.visualiser_parameters import VisualiserModulations


@pytest.mark.parametrize('engine,factory,ext', [
    ('projectm', ProjectMBackend, 'milk'), ('butterchurn', ButterchurnBackend, 'json')])
def test_actual_engine_consumes_native_recording_mix_with_uncaptured_frames(tmp_path, engine, factory, ext):
    from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording
    from framerudiments.io import sha256
    path = tmp_path / 'controls.json'
    write_recording(path, Recording('controls', ('band_000', 'peak'),
        tuple((2 * (n % 64) / 63 - 1, 1 if n % 16 < 8 else -1) for n in range(256)),
        RecordingClock(120, 'synthetic integration fixture', 'confirmed', 0, 'supplied', 0)))
    motion = dict(kind='recording', file=dict(path=str(path), sha256=sha256(path)))
    project = SimpleNamespace(base=tmp_path, clock=SimpleNamespace(beat_at=lambda t: t * 2))
    spec = dict(input_mix=.65, output_palette_grade={'stops': ['#000000', '#ffffff'], 'amount': 1},
        modulations=[dict(target='effect.input_mix', motion=motion, axis='peak', range=[.01, 1]),
                     dict(target='effect.output_palette_grade.amount', motion=motion,
                          axis='band_000', range=[0, 1])])
    def context(n):
        return SimpleNamespace(frame=n, output_seconds=n / 60, source_seconds=n / 60, beat=n / 30)
    controls = VisualiserModulations(project, spec, context)
    results = []
    for controlled in (False, True):
        backend = factory((320, 240), 60, ASSETS / f'feedback.{ext}', .65, 7, tmp_path)
        mixes = []
        try:
            for n in range(12):
                mix, grade, report = controls.apply(context(n), spec)
                backend.set_input_mix(mix if controlled else .65)
                mixes.append(mix)
                image = backend.advance(glyph_frame(), context(n), array('f', [0] * 2048), capture=n == 11)
            assert len(set(mixes)) > 1
            assert image.mode == 'RGBA' and image.size == (320, 240)
            results.append(image.tobytes())
            assert report['effect.input_mix']['value'] == mix
            assert 0 <= grade['amount'] <= 1
        finally:
            backend.close()
    assert results[0] != results[1], engine


def glyph_frame(size=(320, 240)):
    image = Image.new("RGBA", size, "black")
    draw = ImageDraw.Draw(image)
    draw.text(
        (36, 70), "LYRICS", fill="white", font=ImageFont.truetype(os.environ["FRAMERUDIMENTS_TEST_FONT"], 36)
    )
    draw.rectangle((16, 16, 55, 50), fill="red")
    draw.rectangle((260, 186, 300, 222), fill="blue")
    return image


@pytest.mark.parametrize(
    "engine,factory,ext", [("projectm", ProjectMBackend, "milk"), ("butterchurn", ButterchurnBackend, "json")]
)
@pytest.mark.parametrize("preset", ["feedback", "kaleidoscope", "julia"])
def test_actual_engine_glyph_distortion_feedback_orientation_and_cleanup(
    tmp_path, engine, factory, ext, preset
):
    image = glyph_frame()
    backend = factory(image.size, 60, ASSETS / f"{preset}.{ext}", 0.75, 12, tmp_path)
    zero = array("f", [0] * 2048)
    try:
        for n in range(8):
            output = backend.process(image, SimpleNamespace(frame=n, output_seconds=n / 60), zero)
        output.save(tmp_path / f"{engine}-{preset}.png")
        # The actual caption region changes, not only an unrelated background.
        original = image.convert("RGB").crop((25, 55, 235, 130))
        processed = output.convert("RGB").crop((25, 55, 235, 130))
        assert sum(ImageStat.Stat(ImageChops.difference(original, processed)).mean) > 5
        assert processed.getchannel("R").getextrema()[1] > 100
        if preset == "feedback":
            # An upside-down bridge swaps the two corner markers.
            assert output.getpixel((35, 30))[0] > output.getpixel((35, 30))[2] + 80
            assert output.getpixel((280, 205))[2] > output.getpixel((280, 205))[0] + 80
        # Remove every input pixel: the engine's feedback still contains glyphs.
        black = Image.new("RGBA", image.size, "black")
        feedback = backend.process(black, SimpleNamespace(frame=8, output_seconds=8 / 60), zero)
        assert feedback.crop((25, 55, 235, 130)).getchannel("R").getextrema()[1] > 20
    finally:
        backend.close()
    assert all(backend.evidence["cleanup"].values())
    assert not list(tmp_path.glob("owned-headless-*"))
    if engine == "projectm":
        assert backend.evidence["source_commit"] == PROJECTM_COMMIT


def test_real_ordered_chain_encoded_lyrics_and_clock(tmp_path):
    path = create_demo(tmp_path / "demo", os.environ["FRAMERUDIMENTS_TEST_FONT"], width=160, height=240)
    add_demo_effects(path, ["butterchurn", "projectm"], "julia")
    data = read_json(path)
    data["audio"].update(start_sample=0, end_sample=24000, repeats=2, fade_seconds=0.05)
    data["effects"] = [
        dict(id="web-feedback", engine="butterchurn", preset="feedback", input_mix=0.85),
        dict(id="native-julia", engine="projectm", preset="julia", input_mix=0.85),
    ]
    write_json(path, data)
    result = render(path, tmp_path / "encoded", preset="ultrafast")
    assert result["verification"]["full_decode"] == "passed"
    assert result["frames"] == 60
    motions = result["composition"]["motions"]
    assert "native" in motions and "native-animated-atlas" in motions
    assert motions["native-animated-atlas"]["config"]["kind"] == "named"
    stages = result["full_frame_effects"]["stages"]
    assert [stage["engine"] for stage in stages] == ["butterchurn", "projectm"]
    assert all(all(stage["runtime"]["cleanup"].values()) for stage in stages)
    assert result["full_frame_effects"]["pcm"]["samples_per_channel"] == 48000
    assert (tmp_path / "encoded/qa/composed-00000000.png").is_file()
    assert (tmp_path / "encoded/qa/encoded-00000000.png").is_file()
    assert not list((tmp_path / "encoded").glob("owned-headless-*"))
    (tmp_path / "gpu-evidence.json").write_text(
        json.dumps(result["full_frame_effects"], indent=2), encoding="utf-8"
    )


def test_butterchurn_shader_failure_closes_browser(tmp_path):
    preset = read_json(ASSETS / "feedback.json")
    preset["warp"] = "shader_body { ret = THIS_IS_NOT_A_VALID_SHADER; }"
    target = tmp_path / "bad.json"
    write_json(target, preset)
    with pytest.raises(RuntimeError, match="Butterchurn"):
        ButterchurnBackend((160, 240), 60, target, 0.8, 0, tmp_path)
    assert not list(tmp_path.glob("owned-headless-*"))


def test_projectm_missing_preset_fails_instead_of_idle_fallback(tmp_path):
    with pytest.raises(RuntimeError, match="preset failed"):
        ProjectMBackend((160, 240), 60, tmp_path / "does-not-exist.milk", 0.8, 0, tmp_path)


@pytest.mark.parametrize("size", [(180, 320), (320, 180), (240, 240)])
@pytest.mark.parametrize(
    "engine,factory,ext", [("projectm", ProjectMBackend, "milk"), ("butterchurn", ButterchurnBackend, "json")]
)
def test_neutral_mapping_preserves_source_pixel_geometry(tmp_path, size, engine, factory, ext):
    # Disable all artistic transforms to separate host geometry from preset choices.
    milk = (
        "[preset00]\nfDecay=1\nfGammaAdj=1\nfWaveAlpha=0\nfShader=0\nmv_a=0\n"
        "ob_size=0\nib_size=0\nwarp=0\nzoom=1\nfZoomExponent=1\nrot=0\nsx=1\nsy=1\n"
        "dx=0\ndy=0\nfVideoEchoAlpha=0\n"
    )
    preset = dict(
        baseVals=dict(
            decay=1,
            gammaadj=1,
            wave_a=0,
            shader=0,
            mv_a=0,
            ob_size=0,
            ib_size=0,
            warp=0,
            zoom=1,
            zoomexp=1,
            rot=0,
            sx=1,
            sy=1,
            dx=0,
            dy=0,
            echo_alpha=0,
        ),
        shapes=[],
        waves=[],
        init_eqs_str="",
        frame_eqs_str="",
        pixel_eqs_str="",
        warp="",
        comp="",
    )
    target = tmp_path / f"neutral.{ext}"
    target.write_text(milk if engine == "projectm" else json.dumps(preset), encoding="utf-8")
    image = Image.new("RGBA", size, "black")
    width, height = size
    expected = (width // 2 - 20, height // 2 - 20, width // 2 + 21, height // 2 + 21)
    draw = ImageDraw.Draw(image)
    draw.rectangle((expected[0], expected[1], expected[2] - 1, expected[3] - 1), fill="white")
    draw.rectangle((8, 8, 24, 24), fill="red")
    backend = factory(size, 60, target, 1, 0, tmp_path)
    try:
        output = backend.process(image, SimpleNamespace(frame=0, output_seconds=0), array("f", [0] * 2048))
        red, green, blue = output.convert("RGB").split()
        white = ImageChops.darker(ImageChops.darker(red, green), blue).point(
            lambda value: 255 if value > 80 else 0
        )
        assert all(abs(a - b) <= 2 for a, b in zip(white.getbbox(), expected))
        assert output.getpixel((16, 16))[0] > 100 and output.getpixel((16, 16))[2] < 10
        assert output.size == size
    finally:
        backend.close()
    assert all(backend.evidence["cleanup"].values())


@pytest.mark.parametrize("kind", ["WARP", "COMP"])
def test_projectm_shader_error_cannot_silently_fall_back(tmp_path, kind):
    preset = (ASSETS / "feedback.milk").read_text()
    preset = (
        f"MILKDROP_PRESET_VERSION=201\nPSVERSION_{kind}=2\n"
        + preset
        + f"{kind.lower()}_1=shader_body {{ ret = THIS_IS_NOT_VALID; }}\n"
    )
    path = tmp_path / "broken.milk"
    path.write_text(preset, encoding="utf-8")
    with pytest.raises(RuntimeError, match="projectM preset failed"):
        ProjectMBackend((160, 240), 60, path, 0.8, 0, tmp_path)


@pytest.mark.parametrize("factory,extension", [(ProjectMBackend, "milk"), (ButterchurnBackend, "json")])
def test_sparse_capture_advances_real_feedback_and_retains_frame_clock(tmp_path, factory, extension):
    image = glyph_frame()
    backend = factory(image.size, 60, ASSETS / f"feedback.{extension}", 0.75, 12, tmp_path)
    pcm = array("f", [0] * 2048)
    try:
        for n in range(7):
            assert (
                backend.advance(image, SimpleNamespace(frame=n, output_seconds=n / 60), pcm, capture=False)
                is None
            )
        final = backend.advance(image, SimpleNamespace(frame=7, output_seconds=7 / 60), pcm, capture=True)
        assert final.mode == "RGBA" and final.size == image.size
        assert final.getpixel((35, 30))[0] > final.getpixel((35, 30))[2] + 80
    finally:
        backend.close()
    assert all(backend.evidence["cleanup"].values())
