"""Map the existing, qualified Pressure Emblem master to three virtual displays."""

import argparse
from pathlib import Path
import shutil

from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.stage_surfaces import SCHEMA, export
from qualify_sonic_visualisers import pin, write


def qualify(master, output):
    temporary_preflight(output.parent)
    output.mkdir()
    source = output / "master.mp4"
    shutil.copyfile(master, source)
    setup = output / "layout.json"
    write(
        setup,
        dict(
            schema=SCHEMA,
            source=pin(source),
            preview=dict(size=[1280, 600], background="#10182c"),
            surfaces=[
                dict(
                    id="left-wing",
                    label="LEFT WING",
                    size=[256, 448],
                    crop=[0.20, 0, 0.48, 1],
                    quad=[[0.07, 0.25], [0.241, 0.16], [0.241, 0.76], [0.07, 0.68]],
                ),
                dict(
                    id="centre",
                    label="CENTRE SCREEN",
                    size=[896, 504],
                    crop=[0, 0, 1, 1],
                    quad=[[0.278, 0.18], [0.724, 0.18], [0.724, 0.714], [0.278, 0.714]],
                ),
                dict(
                    id="right-wing",
                    label="RIGHT WING",
                    size=[256, 448],
                    crop=[0.52, 0, 0.80, 1],
                    quad=[[0.76, 0.16], [0.93, 0.25], [0.93, 0.68], [0.76, 0.76]],
                ),
            ],
        ),
    )
    rendered = output / "screens"
    result = export(setup, rendered)
    assert result["frame_count"] == 420 and result["fps"] == "60"
    assert result["source_pcm_sha256"]
    assert result["outputs"]["preview"]["soundtrack"]
    assert [k for k, row in result["outputs"].items() if not row["soundtrack"]] == [
        "left-wing",
        "centre",
        "right-wing",
    ]
    (output / "index.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Stage Map | FrameRudiments</title>
<style>
body{background:#10182c;color:#edf7ff;font:1rem/1.55 system-ui;max-width:66rem;margin:auto;padding:1rem}
a{color:#8fedde} video,img{display:block;width:100%} .screens{display:flex;gap:1rem;align-items:start;flex-wrap:wrap}
</style><main><h1>Stage Map</h1>
<p>One native Pressure Emblem programme mapped to an LED-style centre screen and two angled wings.
The virtual stage preview carries the original <i>Star Lights Glow (Mystery Liquid Kick)</i> stereo audio.
All three display files are silent and begin on the same frame.</p>
<video controls playsinline preload="none" poster="screens/poster.png" src="screens/preview.mp4"></video>
<h2>Individual display files</h2>
<ul><li><a href="screens/left-wing.mp4">Left wing</a></li><li><a href="screens/centre.mp4">Centre screen</a></li>
<li><a href="screens/right-wing.mp4">Right wing</a></li></ul>
<h2>Mapping guide</h2>
<img src="screens/calibration.png" alt="Three labelled display quadrilaterals with numbered corners">
<p><a href="layout.json">Layout JSON</a> · <a href="../pressure-emblem/widescreen/video.mp4">Master programme
(save as master.mp4 for the JSON)</a> · <a href="screens/evidence.json">Frame and soundtrack proof</a> ·
<a href="../">All visualisations</a></p></main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    qualify(args.source, args.output)
