"""Compare ISF treatments of the same pinned, source-timed footage."""

import argparse
from contextlib import closing
from pathlib import Path
import math
import shutil

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_club_footage import write_footage_manifest
from qualify_motion_paint import dancer, PLATE_FPS
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

ROOT = Path(__file__).resolve().parents[1]
ROWS = (
    ("image-pass", "SOURCE FOOTAGE"),
    ("signal-split", "AUDIO-REACTIVE SPLIT"),
    ("print-halftone", "BLUE PRINT / HALFTONE"),
    ("feedback-prism", "TEN-PASS FEEDBACK PRISM"),
    ("mask-afterglow", "MASK AFTERGLOW"),
    ("texture-ink", "PINNED TEXTURE INK"),
    ("split-dye-print", "SPLIT-DYE PRINT"),
    ("kaleido-aperture", "KALEIDO APERTURE"),
    ("chromatic-bloom-plate", "CHROMATIC BLOOM PLATE"),
    ("silhouette-bloom", "SILHOUETTE BLOOM"),
    ("harbour-chromatone", "HARBOUR CHROMATONE"),
    ("three-ink-register", "THREE-INK REGISTER"),
    ("tidal-lens", "TIDAL LENS"),
    ("neon-newsprint", "NEON NEWSPRINT"),
    ("prism-foundry", "PRISM FOUNDRY"),
    ("sunburst-print", "SUNBURST PRINT"),
    ("tape-bloom", "TAPE BLOOM"),
    ("afterdark-rays", "AFTERDARK RAYS"),
    ("silver-median", "SILVER MEDIAN"),
    ("utc-beacon", "UTC BEACON"),
    ("histogram-lantern", "HISTOGRAM LANTERN"),
    ("duotone-ember", "DUOTONE EMBER"),
    ("amber-repeater", "AMBER REPEATER"),
    ("ink-register-lookaround", "INK REGISTER"),
)


MASK_FPS = 30
BEACON_START = "2028-02-28T23:59:57Z"


def mask_frame(index):
    t = index / MASK_FPS
    mask = Image.new("RGB", (224, 224), "black")
    ink = ImageDraw.Draw(mask)
    cx = 112 + 58 * math.cos(t * 2.1)
    cy = 112 + 58 * math.sin(t * 1.5)
    r = 35 + 10 * math.sin(t * 2.7)
    ink.ellipse((cx - r, cy - r, cx + r, cy + r), fill="white")
    ink.ellipse((cx - r + 10, cy - r + 10, cx + r - 10, cy + r - 10), fill="#787878")
    return mask


def ink_pattern(path):
    texture = Image.new("RGB", (192, 192), "#20122e")
    brush = ImageDraw.Draw(texture)
    for i in range(0, 384, 19):
        brush.line((i, 0, i - 192, 192), fill=("#822d7c", "#e66c58", "#ffe299")[(i // 19) % 3], width=8)
    for x in range(9, 192, 24):
        for y in range(9, 192, 24):
            brush.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#ffeeb1")
    texture.save(path)


def project(inputs, name, size, audio, frame_pin, mask_pin, ink_pin, hist_pin, clock, source):
    w, h = size
    bg = Image.new("RGB", size, "#0e1528")
    ink = ImageDraw.Draw(bg)
    ink.text((22, 20), "ISF FOOTAGE FILTERS", fill="#f1f7ff", font=ImageFont.load_default(size=31))
    ink.text(
        (24, 62),
        f"STAR LIGHTS GLOW  /  ORIGINAL FOOTAGE, {len(ROWS)} TREATMENTS",
        fill="#9eb8d5",
        font=ImageFont.load_default(size=13),
    )
    wide = name == "widescreen"
    side, columns = (208, 8) if wide else (160, 2)
    step_x, step_y = (230, 272) if wide else (222, 185)
    positions = []
    for first in range(0, len(ROWS), columns):
        count = min(columns, len(ROWS) - first)
        left = (w - ((count - 1) * step_x + side)) // 2
        y = (117 if wide else 125) + (first // columns) * step_y
        positions.extend((left + i * step_x, y) for i in range(count))
    layers = []
    for (key, label), (x, y) in zip(ROWS, positions, strict=True):
        ink.rounded_rectangle(
            (x - 12, y - 26, x + side + 12, y + side + 7), radius=12, fill="#19213a", outline="#3a4d6a"
        )
        ink.text((x, y - 22), label, font=ImageFont.load_default(size=15 if wide else 12), fill="#c6eaff")
        shader = inputs.parent / "shaders" / f"{key}.fs"
        layers.append(
            dict(
                type="sonic-visualiser",
                mode="isf-audio",
                id=key,
                bounds=[x, y, x + side, y + side],
                isf_audio=dict(
                    shader=dict(path=f"../shaders/{shader.name}", sha256=pin(shader)["sha256"]),
                    trusted_shader=True,
                    input_image=dict(footage=dict(manifest=frame_pin, edge="error")),
                ),
            )
        )
        if key in {"histogram-lantern", "duotone-ember"}:
            layers[-1]["isf_audio"]["images"] = {"sourceHistogram": {"footage": {"manifest": hist_pin, "edge": "error"}}}
        if key == "utc-beacon":
            layers[-1]["isf_audio"]["date_start_utc"] = BEACON_START
        if key == "tidal-lens":
            layers[-1]["isf_audio"]["controls"] = {"bend": 0.44}
        if key == "feedback-prism":
            layers[-1]["isf_audio"]["events"] = {"resetPrism": [125, 294]}
        if key == "mask-afterglow":
            layers[-1]["isf_audio"]["images"] = {
                "maskImage": {"footage": {"manifest": mask_pin, "offset_seconds": 0.2, "edge": "loop"}}
            }
        if key == "texture-ink":
            layers[-1]["isf_audio"]["imports"] = {"inkTexture": ink_pin}
    poster = inputs / f"{name}-board.png"
    bg.save(poster)
    rate = source["sample_rate"]
    path = inputs / f"{name}.json"
    write(
        path,
        dict(
            schema="framerudiments.project.v1",
            title="ISF Footage Filters",
            artist=source["artist"],
            width=w,
            height=h,
            fps=FPS,
            clock=clock,
            background=dict(image=pin(poster)),
            purpose="visualiser",
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            layers=layers,
            render_quality=dict(enabled=False),
        ),
    )
    return Project.load(path)


def qualify(output, local_master):
    output = output.resolve()
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, _, _, _, clock, source = source_inputs(inputs, local_master)
    frames = inputs / "footage"
    frames.mkdir()
    histograms = inputs / "histograms"
    histograms.mkdir()
    for index in range(round((END - START) * PLATE_FPS)):
        plate = dancer(index)
        name = f"{index:08d}.png"
        plate.save(frames / name)
        histogram = plate.convert("L").histogram()
        peak = max(histogram)
        bins = Image.new("RGB", (256, 16))
        bins.putdata([(round(255 * n / peak),) * 3 for n in histogram] * 16)
        bins.save(histograms / name)
    hist_manifest = write_footage_manifest(histograms, PLATE_FPS)
    hist_pin = dict(path="histograms/frames.json", sha256=hist_manifest["sha256"])
    ref = write_footage_manifest(frames, PLATE_FPS)
    frame_pin = dict(path="footage/frames.json", sha256=ref["sha256"])
    masks = inputs / "masks"
    masks.mkdir()
    for index in range(round((END - START) * MASK_FPS)):
        mask_frame(index).save(masks / f"{index:08d}.png")
    mask_manifest = write_footage_manifest(masks, MASK_FPS)
    mask_pin = dict(path="masks/frames.json", sha256=mask_manifest["sha256"])
    ink = inputs / "reviewed-ink.png"
    ink_pattern(ink)
    ink_pin = pin(ink)
    shaders = output / "shaders"
    (shaders / "textures").mkdir(parents=True)
    shutil.copyfile(ink, shaders / "textures" / "ink-pattern.png")
    for key, _ in ROWS:
        name = f"{key}.fs"
        shutil.copyfile(ROOT / "examples" / "isf-filters" / name, shaders / name)
    shutil.copyfile(ROOT / "examples" / "isf-tint.fs", shaders / "isf-tint.fs")
    shutil.copyfile(
        ROOT / "examples" / "isf-filters" / "footage-afterimage.fs", shaders / "footage-afterimage.fs"
    )
    shapes = {}
    ffmpeg, ffprobe = binaries()
    for name, size in (("widescreen", (1920, 1012)), ("portrait", (504, 2380))):
        p = project(inputs, name, size, audio, frame_pin, mask_pin, ink_pin, hist_pin, clock, source)
        with closing(Compositor(p, layer_cache=False)) as comp:
            for index in (0, 6, 46, 125, 126, 228, 294, 295, 375, 419):
                image = comp.frame(index)[0]
                coords = [layer.bounds for layer in comp.layers]
                crops = [image.crop(region).tobytes() for region in coords]
                assert len(set(crops)) == len(ROWS)
                assert {row["isf_audio"]["input_image_frame"] for row in comp.frame_reports().values()} == {
                    index * PLATE_FPS // FPS
                }
                prism = comp.frame_reports()["feedback-prism"]["isf_audio"]
                assert prism["passes"] == 10
                assert prism["active_events"] == (["resetPrism"] if index in (125, 294) else [])
                for key in ("histogram-lantern", "duotone-ember"):
                    assert comp.frame_reports()[key]["isf_audio"]["image_frames"]["sourceHistogram"] == (
                        index * PLATE_FPS // FPS
                    )
                assert comp.frame_reports()["texture-ink"]["isf_audio"]["image_frames"]["inkTexture"] == 0
                assert comp.frame_reports()["mask-afterglow"]["isf_audio"]["image_frames"] == {
                    "inputImage": index * PLATE_FPS // FPS,
                    "maskImage": (index * MASK_FPS // FPS + 6) % 210,
                }
            i = 294
            expected = comp.frame(i)[0]
            comp.frame(2)
            assert comp.frame(i)[0].tobytes() == expected.tobytes()
            expected.save(output / f"{name}.png")
            backend = comp.layers[0].isf.evidence["gl_renderer"]
            register4 = next(layer.isf for layer in comp.layers if layer.id == "ink-register-lookaround")
            assert register4.evidence["guard"]["cmyk_vectorized_inks"]
            repeater = next(layer.isf for layer in comp.layers if layer.id == "amber-repeater")
            assert repeater.evidence["guard"]["vector_lattice_helpers"] == 1
            assert repeater.evidence["guard"]["folded_lattice_opacity"] == 1
            duotone = next(layer.isf for layer in comp.layers if layer.id == "duotone-ember")
            assert duotone.evidence["guard"]["bounded_histogram_window"]
            assert duotone.evidence["guard"]["micro_pass_work"]["0"]["pixels"] == 2
            histogram = next(layer.isf for layer in comp.layers if layer.id == "histogram-lantern")
            assert histogram.evidence["guard"]["micro_pass_work"]["0"]["pixels"] == 2
            assert histogram.passes[0]["size"] == (2, 1)
            beacon = next(layer.isf for layer in comp.layers if layer.id == "utc-beacon")
            assert beacon.evidence["guard"]["packed_glyph_clock"]
            assert beacon.evidence["date_start_utc"] == BEACON_START
            register = next(layer.isf for layer in comp.layers if layer.id == "three-ink-register").evidence["guard"]
            assert register["exhaustive_choice_chains"] == 2 and register["counted_witnesses"] == 1
            silver = next(layer.isf for layer in comp.layers if layer.id == "silver-median")
            assert silver.evidence["guard"]["grid_gathers"] == 1
            assert silver.evidence["guard"]["sorting_macros"] == 2
            rays = next(layer.isf for layer in comp.layers if layer.id == "afterdark-rays")
            assert rays.evidence["guard"]["control_loops"] == 1
            tape = next(layer.isf for layer in comp.layers if layer.id == "tape-bloom")
            assert tape.evidence["guard"]["discarded_image_reads"] == 1
            sunburst = next(layer.isf for layer in comp.layers if layer.id == "sunburst-print")
            assert sunburst.passes[-1]["target"] is None and sunburst.passes[-1]["dtype"] == "f4"
            assert sunburst.float_output[0].dtype == "f4"
            foundry = next(layer.isf for layer in comp.layers if layer.id == "prism-foundry")
            counts = foundry.evidence["input_counts"]
            assert counts["value_inputs"] == 20 and counts["sampler_slots"] == 1
            press = next(layer.isf for layer in comp.layers if layer.id == "neon-newsprint")
            assert press.evidence["guard"]["overloaded_helpers"] == press.evidence["guard"]["overload_forwards"] == 2
            lens = next(layer.isf for layer in comp.layers if layer.id == "tidal-lens")
            assert lens.evidence["overridden_invalid_defaults"] == {"bend": 0.0}
            assert lens.controls["bend"] == 0.44
            bloom = next(layer.isf for layer in comp.layers if layer.id == "chromatic-bloom-plate")
            assert [row.get("pool_slot") for row in bloom.passes] == [0, 1, 0, None]
            assert bloom.targets["bloomX"][0][0] is bloom.targets["bloomDiag"][0][0]
        with closing(Compositor(p, layer_cache=False)) as replay:
            assert replay.frame(i)[0].tobytes() == expected.tobytes()
        target = output / name
        render(p, target, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        video = target / "video.mp4"
        _, row = decode(video, ffmpeg, ffprobe)
        assert row["frames"] == 420 and row["fps"] == "60/1"
        shapes[name] = dict(row, pcm_sha256=audio_digest(ffmpeg, video), gl_renderer=backend)
    assert shapes["widescreen"]["pcm_sha256"] == shapes["portrait"]["pcm_sha256"]
    catalogue = inspect_bank(shaders)
    assert catalogue["matches"] == catalogue["total"] == len(ROWS) + 2
    write(output / "catalogue.json", catalogue)
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.isf-filters-gallery.v1",
            status="passed",
            source=source,
            footage_sha256=ref["sha256"],
            footage_fps=PLATE_FPS,
            filters=len(ROWS),
            feedback_prism_passes=10,
            histogram_manifest=hist_pin,
            feedback_prism_reset_frames=[125, 294],
            imported_texture=ink_pin,
            additional_image=dict(name="maskImage", fps=MASK_FPS, manifest_sha256=mask_pin["sha256"]),
            exact_cold_seek=True,
            chromatic_bloom_verified_pool_slots=[0, 1, 0],
            videos=shapes,
        ),
    )
    names = "".join(f'<li><a href="shaders/{key}.fs">{label.title()}</a></li>' for key, label in ROWS)
    (output / "index.html").write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ISF Footage Filters | FrameRudiments</title>
<style>
body{{background:#0e1528;color:#edf7ff;font:1rem/1.55 system-ui;max-width:62rem;margin:auto;padding:1rem}}
a{{color:#8fedde}}video{{display:block;width:100%}}.tall{{max-width:32rem}}
</style><main><h1>ISF Footage Filters</h1>
<p>The same prepared animation drives each filter: unmodified footage, an audio-reactive colour split,
a halftone print, a ten-pass feedback prism with two scheduled pulse resets, a persistent glow driven by a separately timed mask, ink from a pinned still texture, a copper–cyan split-dye print, a morphing kaleidoscope aperture, three-direction chromatic bloom, a growing silhouette halo, Harbour Chromatone’s dusk-to-night posterization, Three-Ink Register’s shifting print plates, Tidal Lens with an explicitly bound bend, Neon Newsprint’s shifting dot screen, the five independent foil ribbons of Prism Foundry, Sunburst Print’s floating-point copper highlights, Tape Bloom’s rolling tape-head band, Afterdark Rays’ moving light trails, and Silver Median’s moving grain comparison. The original <i>Star Lights Glow (Mystery Liquid Kick)</i>
soundtrack plays unchanged. In the filter graph, the footage moves at its own 24 fps while the project
and feedback use 60 fps.</p>
<video controls playsinline preload="none" poster="widescreen.png" src="widescreen/video.mp4"></video>
<section class="tall"><h2>Portrait layout</h2>
<video controls playsinline preload="none" poster="portrait.png" src="portrait/video.mp4"></video></section>
<h2>Reviewed local sources</h2><ul>{names}<li><a href="shaders/isf-tint.fs">Original tint fixture</a></li>
<li><a href="shaders/footage-afterimage.fs">Original two-pass afterimage</a></li>
<li><a href="shaders/textures/ink-pattern.png">Original pinned ink texture</a></li></ul>
<p><a href="catalogue.json">Static support</a> · <a href="evidence.json">Frame timing and native test evidence</a>
 · <a href="../">All visualisations</a></p></main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualify(args.output, args.local_master)
