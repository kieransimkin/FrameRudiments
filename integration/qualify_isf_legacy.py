"""Verify and display the reviewed legacy ISF profiles on pinned fixture media."""

import argparse
from contextlib import closing
from hashlib import sha256
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import numpy as np

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_legacy_profiles import CITY_VERTEX_SHA256, reviewed_profiles
from framerudiments.isf_metadata import _metadata
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_club_footage import write_footage_manifest
from qualify_motion_paint import PLATE_FPS, dancer
from qualify_pressure_emblem import FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

REVIEWED_REVISION = "395072d48b3ce7351ccb20a5fda54470591324df"
SECONDS = 3
WIDTH, HEIGHT = 1000, 648
TILE = (172, 112)

# The shader files retain their own defaults. Only the fixtures use these
# controls, including sources whose upstream metadata has no DEFAULT.
OVERRIDES = {
    "Circle Warp.fs": {"radius": .42},
    "Circle Wrap Distortion.fs": {"inputRadius": .70},
    "Color Organ Polyphonic.fs": {"iAuthor": 8, "note0": True, "note3": True, "note7": True, "note10": True},
    "Diagonal Blur.fs": {"width": .15},
    "Hatch Blur.fs": {"width": .12},
    "Dilate.fs": {"intensity": .74, "radius": 8.0},
    "Erode.fs": {"intensity": .78, "bleedRadius": 8.0},
    "Line Group.fs": {"lineCount": 64.0},
    "Random Lines.fs": {"wobbleAmount": .044, "randomizeWidth": True},
    "Random Shape.fs": {"zoomStart": 1.55, "zoomEnd": 1.4, "rotationStart": -.21, "rotationEnd": -.08,
                        "offsetEnd": [.58, .542], "pointCount": 90., "wobbleAmount": .065,
                        "randomSeed": .246, "randomizeAllPoints": True, "randomizeAlpha": True},
    "Replicate Random.fs": {"randomSeed": .31, "randomizeOpacity": True, "repetitions": 12.0},
}


def create_plates(inputs):
    refs = {}
    for label in ("outgoing", "incoming"):
        folder = inputs / label
        folder.mkdir()
        for index in range(SECONDS * PLATE_FPS):
            base = dancer(index)
            if label == "incoming":
                base = Image.fromarray(np.ascontiguousarray(np.asarray(base)[..., ::-1])).transpose(
                    Image.Transpose.FLIP_LEFT_RIGHT
                )
            base.save(folder / f"{index:08d}.png")
        manifest = write_footage_manifest(folder, PLATE_FPS)
        refs[label] = dict(path=f"{label}/frames.json", sha256=manifest["sha256"])
    return refs


def board(path, keys):
    pic = Image.new("RGB", (WIDTH, HEIGHT), "#101827")
    brush = ImageDraw.Draw(pic)
    brush.text((22, 15), "FRAME RUDIMENTS  /  LEGACY ISF", fill="#eff6ff", font=ImageFont.load_default(size=27))
    brush.text((24, 54), "19 EXACT SOURCE PROFILES  /  NATIVE DESKTOP GL", fill="#9fbad0",
               font=ImageFont.load_default(size=13))
    zones = []
    for index, key in enumerate(keys):
        row, col = divmod(index, 5)
        x, y = 23 + col * 195, 104 + row * 136
        right, bottom = x + TILE[0], y + TILE[1]
        brush.rounded_rectangle((x - 6, y - 19, right + 6, bottom + 4), radius=7,
                                fill="#152235", outline="#415973")
        brush.text((x, y - 17), key.removesuffix(".fs"), font=ImageFont.load_default(size=12), fill="#bed6e8")
        zones.append([x, y, right, bottom])
    pic.save(path)
    return zones


def qualification(upstream, output, local_master):
    upstream = upstream.resolve(strict=True)
    output = output.resolve()
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, _, _, _, clock, audio_source = source_inputs(inputs, local_master)
    plates = create_plates(inputs)
    shaders = output / "shaders"
    shaders.mkdir()
    approved = sorted((t[0], digest) for digest, t in reviewed_profiles().items())
    for name, digest in approved + [("City Lights.vs", CITY_VERTEX_SHA256)]:
        raw = (upstream / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Bad reviewed upstream pin: {name}")
        (shaders / name).write_bytes(raw)
    catalogue = inspect_bank(upstream)
    assert catalogue["matches"] == catalogue["total"] == 327
    assert catalogue["guarded_matches"] == 308 and catalogue["reviewed_profile_matches"] == 19
    write(output / "catalogue.json", catalogue)
    backdrop = inputs / "board.png"
    zones = board(backdrop, [name for name, _ in approved])
    layers = []
    for index, ((name, digest), bounds) in enumerate(zip(approved, zones, strict=True)):
        meta = _metadata((shaders / name).read_bytes(), report_invalid_defaults=True)
        options = dict(
            trusted_shader=True,
            shader=dict(path=f"../shaders/{name}", sha256=digest),
            controls=OVERRIDES.get(name, {}),
        )
        if meta["kind"] == "filter":
            options["input_image"] = dict(footage=dict(manifest=plates["outgoing"], edge="error"))
        elif meta["kind"] == "transition":
            options["transition"] = dict(
                start_image=dict(footage=dict(manifest=plates["outgoing"], edge="error")),
                end_image=dict(footage=dict(manifest=plates["incoming"], edge="error")),
                start_seconds=.35,
                duration_seconds=2.25,
            )
        if name == "City Lights.fs":
            options["vertex"] = dict(path="../shaders/City Lights.vs", sha256=CITY_VERTEX_SHA256)
        layers.append(dict(id=f"legacy-{index}", type="sonic-visualiser", mode="isf-audio", bounds=bounds,
                           isf_audio=options))
    rate = audio_source["sample_rate"]
    project_path = inputs / "gallery.json"
    write(
        project_path,
        dict(schema="framerudiments.project.v1", title="Reviewed Legacy ISF", artist=audio_source["artist"],
             width=WIDTH, height=HEIGHT, fps=FPS, clock=clock, background=dict(image=pin(backdrop)),
             purpose="visualiser", audio=dict(source=pin(audio), sample_rate=rate, start_sample=round(START * rate),
                                             end_sample=round((START + SECONDS) * rate), fade_seconds=0),
             layers=layers, render_quality=dict(enabled=False)),
    )
    project = Project.load(project_path)
    keys = [name for name, _ in approved]
    measurements = {}
    with Image.open(backdrop) as ungraded:
        blank_tiles = [ungraded.convert("RGB").crop(zone).tobytes() for zone in zones]
    indices = (4, 25, 55, 89, 135, SECONDS * FPS - 1)
    with closing(Compositor(project, layer_cache=False)) as comp:
        frames = [comp.frame(index)[0] for index in indices]
        expected = frames[3].tobytes()
        comp.frame(7)
        assert comp.frame(indices[3])[0].tobytes() == expected
        frames[3].save(output / "poster.png")
        for name, layer, zone, blank in zip(keys, comp.layers, zones, blank_tiles, strict=True):
            evidence = layer.isf.evidence
            assert evidence["guard"]["legacy_profile"]["file"] == name
            crops = [im.crop(zone) for im in frames]
            data = [crop.tobytes() for crop in crops]
            assert any(frame != blank for frame in data), f"All qualification crops fully transparent: {name}"
            measurements[name] = dict(
                profile=evidence["guard"]["legacy_profile"],
                passes=[dict(size=p["size"], dtype=p["dtype"], persistent=p["persistent"])
                        for p in evidence["passes"]],
                unique_sampled_frames=len(set(data)),
                crop_sha256=sha256(b"".join(data)).hexdigest(),
                gl_renderer=evidence["gl_renderer"],
            )
    with closing(Compositor(project, layer_cache=False)) as cold:
        assert cold.frame(indices[3])[0].tobytes() == expected
    ffmpeg, ffprobe = binaries()
    render(project, output / "show", ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
    video = output / "show" / "video.mp4"
    _, decoded = decode(video, ffmpeg, ffprobe)
    assert decoded["frames"] == SECONDS * FPS and decoded["fps"] == "60/1"
    write(output / "evidence.json", dict(
        status="passed", reviewed_revision=REVIEWED_REVISION, guards=catalogue["guarded_matches"],
        exact_profiles=measurements, seek_exact=True, sample_indices=indices,
        source=dict(audio_source, source_seconds=[START, START + SECONDS]), video=decoded, pcm_sha256=audio_digest(ffmpeg, video),
    ))
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1"><title>Legacy ISF | FrameRudiments</title>'
        '<style>body{background:#101827;color:#d7e7f5;font:1rem system-ui;max-width:1000px;margin:2rem auto}'
        'a{color:#90cded}video{width:100%}li{margin:.4rem 0}</style><main><h1>Reviewed Legacy ISF</h1>'
        '<p>19 exact upstream files, shown through reviewed desktop compatibility profiles. The remaining '
        '308 catalogue matches use the ordinary structural checker. All files remain unmodified.</p>'
        '<video controls playsinline preload="none" poster="poster.png" src="show/video.mp4"></video>'
        '<p><a href="catalogue.json">Full catalogue</a> · <a href="evidence.json">Native render and seek evidence</a></p>'
        '<ul>' + "".join(f'<li><strong>{escape(name)}</strong>: {escape(row["profile"]["notes"])}</li>'
                         for name, row in measurements.items()) + '</ul></main>',
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path, help="Pinned VIDVOX ISF directory")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualification(args.upstream, args.output, args.local_master)
