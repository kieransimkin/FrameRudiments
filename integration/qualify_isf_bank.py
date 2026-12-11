"""Show every bundled audio shader on one pinned master, including feedback A/B."""

import argparse
from contextlib import closing
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    ROOT / "examples/isf-audio-prism.fs",
    *sorted((ROOT / "examples/isf-bank").glob("*.fs")),
    *sorted((ROOT / "examples/isf-feedback").glob("*.fs")),
]
COLS = 6
W = 24 + COLS * 275
FEEDBACK = [path for path in SOURCES if path.parent.name == "isf-feedback"]
GENERATORS = [path for path in SOURCES if path not in FEEDBACK]
GENERATOR_ROWS = (len(GENERATORS) + COLS - 1) // COLS
FEEDBACK_ROWS = (len(FEEDBACK) + 2 + COLS - 1) // COLS
H = (93 + (GENERATOR_ROWS + FEEDBACK_ROWS) * 183) & ~1


def qualification(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, _, _, _, clock, source = source_inputs(inputs, local_master)
    shaders = output / "shaders"
    shaders.mkdir()
    for src in SOURCES:
        shutil.copyfile(src, shaders / src.name)
    catalogue = inspect_bank(shaders)
    assert catalogue["matches"] == catalogue["total"] == len(SOURCES) >= 18
    write(output / "catalogue.json", catalogue)
    rows = [(path, path.stem, {}) for path in GENERATORS]
    orbit = ROOT / "examples/isf-feedback/afterglow-orbit.fs"
    rows.extend(
        [
            (None, "FEEDBACK COMPARISON", {}),
            (orbit, "afterglow-orbit", {}),
            (orbit, "afterglow-no-memory", {"memory": 0}),
            (ROOT / "examples/isf-feedback/echo-iris.fs", "echo-iris", {}),
            (ROOT / "examples/isf-feedback/constellation-memory.fs", "constellation-memory", {}),
            (ROOT / "examples/isf-feedback/spectral-beacon.fs", "spectral-beacon", {}),
            (ROOT / "examples/isf-feedback/neon-breadcrumbs.fs", "neon-breadcrumbs", {}),
        ]
    )
    board = Image.new("RGB", (W, H), "#0c1426")
    art = ImageDraw.Draw(board)
    art.text((20, 14), "ISF AUDIO BANK", fill="#eef4ff", font=ImageFont.load_default(size=29))
    art.text(
        (21, 51),
        f"STAR LIGHTS GLOW  /  {len(SOURCES)} SHADERS + A FEEDBACK-OFF CONTROL",
        fill="#99c0da",
        font=ImageFont.load_default(size=14),
    )
    layers = []
    for i, (path, key, controls) in enumerate(rows):
        feedback_row = i >= len(GENERATORS)
        slot = i - len(GENERATORS) if feedback_row else i
        count = len(rows) - len(GENERATORS) if feedback_row else len(GENERATORS)
        count = min(COLS, count - slot // COLS * COLS)
        xx = (W - (count - 1) * 275 - 260) // 2 + slot % COLS * 275
        yy = 84 + (slot // COLS + (GENERATOR_ROWS if feedback_row else 0)) * 183
        art.rounded_rectangle((xx, yy, xx + 260, yy + 173), radius=10, fill="#15213a", outline="#31486c")
        title = key.replace("-", " ").upper()
        art.text((xx + 12, yy + 5), title, font=ImageFont.load_default(size=14), fill="#dbe7f8")
        if path is None:
            art.text(
                (xx + 15, yy + 52),
                "Same audio and shader.\n\nOnly the duration of the\ntrail changes.",
                fill="#a4d9ec",
                font=ImageFont.load_default(size=16),
            )
            continue
        copied = shaders / path.name
        layers.append(
            dict(
                id=key,
                type="sonic-visualiser",
                mode="isf-audio",
                bounds=[xx + 7, yy + 26, xx + 253, yy + 165],
                isf_audio=dict(
                    shader=dict(path=f"../shaders/{copied.name}", sha256=pin(copied)["sha256"]),
                    trusted_shader=True,
                    controls=controls,
                ),
            )
        )
    backdrop = inputs / "board.png"
    board.save(backdrop)
    rate = source["sample_rate"]
    project_path = inputs / "bank.json"
    write(
        project_path,
        dict(
            schema="framerudiments.project.v1",
            title="ISF Audio Bank",
            artist=source["artist"],
            purpose="visualiser",
            width=W,
            height=H,
            fps=FPS,
            clock=clock,
            background=dict(image=pin(backdrop)),
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            render_quality=dict(enabled=False),
            layers=layers,
        ),
    )
    project = Project.load(project_path)
    frame = 294
    with closing(Compositor(project, layer_cache=False)) as comp:
        initial = comp.frame(frame)[0]
        initial.save(output / "poster.png")
        by_id = {x.id: x.bounds for x in comp.layers}

        def tile(image, key):
            return image.crop(by_id[key]).tobytes()

        assert tile(initial, "afterglow-orbit") != tile(initial, "afterglow-no-memory")
        next_frame = comp.frame(frame + 5)[0]
        assert all(tile(next_frame, key) != tile(initial, key) for key in by_id)
        comp.frame(10)
        assert comp.frame(frame)[0].tobytes() == initial.tobytes()
        beacon = next(layer.isf for layer in comp.layers if layer.id == "spectral-beacon")
        assert beacon.evidence["guard"]["early_pass_return"]
        assert [slot["dtype"] for slot in beacon.passes] == ["f4", "f4", "f1"]
        crumbs = next(layer.isf for layer in comp.layers if layer.id == "neon-breadcrumbs")
        assert crumbs.evidence["guard"]["circle_trail_first_hit"]
        assert crumbs.passes[0]["size"] == (32, 1)
        renderer = comp.layers[0].isf.evidence["gl_renderer"]
    target = output / "show"
    ffmpeg, ffprobe = binaries()
    render(project, target, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
    clip = target / "video.mp4"
    _, receipt = decode(clip, ffmpeg, ffprobe)
    assert receipt["frames"] == 420 and receipt["fps"] == "60/1"
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.isf-bank-gallery.v1",
            status="passed",
            source=source,
            shader_count=len(SOURCES),
            persistent_shaders=sum(x["persistent"] for x in catalogue["files"]),
            all_tiles_animated=True,
            gl_renderer=renderer,
            feedback_ab=True,
            seek_exact=True,
            video=receipt,
            pcm_sha256=audio_digest(ffmpeg, clip),
        ),
    )
    anchors = "".join(
        f'<li><a href="shaders/{path.name}">{path.stem.replace("-", " ").title()}</a></li>'
        for path in SOURCES
    )
    (output / "index.html").write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ISF Audio Bank | FrameRudiments</title>
<style>
body{{background:#0c1426;color:#eaf4ff;font:1rem/1.5 system-ui;max-width:68rem;margin:auto;padding:1rem}}
video{{display:block;width:100%}}a{{color:#97d9ff}}ul{{columns:2}}
</style><main><h1>ISF Audio Bank</h1>
<p>{len(SOURCES)} working local shaders play the same excerpt of <i>Star Lights Glow (Mystery Liquid Kick)</i>
by Bass Ben &amp; Friends. The bottom row compares a persistent orbit with the same shader's memory set to zero.</p>
<video controls playsinline preload="none" poster="poster.png" src="show/video.mp4"></video>
<h2>Shader sources</h2><ul>{anchors}</ul>
<p><a href="catalogue.json">Static support catalogue</a> · <a href="evidence.json">OpenGL and timing evidence</a> ·
<a href="../">All visualisations</a></p></main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualification(args.output, args.local_master)
