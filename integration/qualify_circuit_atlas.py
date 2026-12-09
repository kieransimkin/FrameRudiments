"""Render actual saved master peaks through a cue-routed Circuit Atlas patchbay."""

import argparse
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

REROUTE = 21.50
CASES = (("widescreen", 896, 504), ("portrait", 504, 896))
ROUTES = (
    dict(id="direct", lane="Low", via=["low", "junction", "direct_led", "bus"], travel_seconds=0.82),
    dict(id="fork", lane="Low", via=["low", "junction", "delay", "fork_led", "bus"], travel_seconds=1.18),
    dict(id="air", lane="High", via=["high", "filter", "air_led", "bus"], travel_seconds=0.90),
)
NODES = (
    dict(id="low", label="LOW", at=[0.13, 0.26]),
    dict(id="high", label="HIGH", at=[0.13, 0.76]),
    dict(id="junction", label="ROUTER", at=[0.35, 0.26]),
    dict(id="direct_led", label="DIRECT", at=[0.62, 0.26]),
    dict(id="delay", label="FORK", at=[0.39, 0.53]),
    dict(id="fork_led", label="RETURN", at=[0.64, 0.53]),
    dict(id="filter", label="FILTER", at=[0.40, 0.77]),
    dict(id="air_led", label="AIR", at=[0.65, 0.77]),
    dict(id="bus", label="OUT", at=[0.86, 0.48]),
)


def make_projects(root, local_master, font):
    audio, recording, _, _, clock, source = source_inputs(root, local_master)
    cues = root / "circuit-cues.lrc"
    cues.write_text(f"[00:{REROUTE:05.2f}]Reroute\n", encoding="utf-8")
    source.update(
        cue_sha256=pin(cues)["sha256"],
        visual_cues="One authored routing cue at 21.50 source seconds; not an inferred song section",
        circuit_peak_inputs="The Low and High channels are saved master-band proxies, not separated stems",
    )
    font_path = root / "label-font.ttf"
    shutil.copyfile(font, font_path)
    rate = source["sample_rate"]
    layout = dict(nodes=list(NODES), routes=list(ROUTES), labels=True, afterglow_seconds=0.23)
    stage_track = dict(
        default=dict(route_direct=1, route_fork=0, route_air=0.82),
        cues=dict(Reroute=dict(transition_seconds=0, state=dict(route_direct=0, route_fork=1))),
    )
    template = dict(
        schema="framerudiments.project.v1",
        title="Star Lights Glow: Circuit Atlas",
        artist=source["artist"],
        purpose="visualiser",
        fps=FPS,
        font=pin(font_path),
        audio=dict(
            source=pin(audio),
            sample_rate=rate,
            start_sample=round(START * rate),
            end_sample=round(END * rate),
            fade_seconds=0,
        ),
        clock=clock,
        cues=pin(cues),
        background=dict(colour="#081224"),
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
    )
    projects = {}
    for key, width, height in CASES:
        data = deepcopy(template)
        data.update(
            width=width,
            height=height,
            layers=[
                dict(
                    id="circuit",
                    type="sonic-visualiser",
                    mode="circuit-atlas",
                    bounds=[0, 0, width, height],
                    palette=["#6ae9d6", "#b49aff", "#f4bb72", "#e7f2ff"],
                    peaks=[
                        dict(
                            name="Low",
                            file=pin(recording),
                            axis="low_peak",
                            threshold=0.75,
                            minimum_gap_seconds=0.19,
                        ),
                        dict(
                            name="High",
                            file=pin(recording),
                            axis="band_017",
                            threshold=0.55,
                            minimum_gap_seconds=0.22,
                        ),
                    ],
                    lifetime_seconds=1.6,
                    circuit=layout,
                    stage_track=stage_track,
                ),
            ],
        )
        path = root / f"{key}.json"
        write(path, data)
        projects[key] = Project.load(path)
    return projects, source


def inspect(projects, output):
    cue_frame = round((REROUTE - START) * FPS)
    sampled_frames = sorted(
        {0, cue_frame - 1, cue_frame, cue_frame + 1, *range(7, round((END - START) * FPS), 7)}
    )
    travel_times = {row["id"]: row["travel_seconds"] for row in ROUTES}
    aspects = {}
    expected = None
    for key, project in projects.items():
        hashes, snapshots = {}, {}
        overlaps, arrivals = [], set()
        seen_routes = set()
        with closing(Compositor(project, layer_cache=False)) as comp:
            for i in sampled_frames:
                image, _ = comp.frame(i)
                row = comp.frame_reports()["circuit"]
                now = row["source_seconds"]
                assert abs(now - (START + i / FPS)) < 1e-8
                report = row["circuit"]
                hashes[i] = sha256(image.tobytes()).hexdigest()
                snapshots[i] = report
                old, new = [], []
                for packet in report["packets"]:
                    route = packet["route"]
                    launched, arrived = packet["launch_source_seconds"], packet["arrival_source_seconds"]
                    assert launched <= now + 1e-8, "Circuit packet launched before its source peak"
                    assert abs(arrived - launched - travel_times[route]) < 1e-8
                    assert 0 <= packet["progress"] <= 1
                    seen_routes.add(route)
                    if route in ("direct", "fork"):
                        assert packet["latched_gain"] == 1
                        assert launched < REROUTE if route == "direct" else launched >= REROUTE - 1e-8
                    if now >= arrived - 1e-8:
                        assert packet["phase"] == "arrived"
                        arrivals.add((route, launched, arrived))
                    elif route == "direct" and now >= REROUTE:
                        assert report["route_gains"]["direct"] == 0
                        assert packet["phase"] == "travel"
                        old.append(packet)
                    elif route == "fork":
                        assert packet["phase"] == "travel"
                        new.append(packet)
                if old and new:
                    overlaps.append(
                        dict(frame=i, source_seconds=now, pre_cue_packet=old[0], post_cue_packet=new[0])
                    )
                    if key == "widescreen" and len(overlaps) == 1:
                        image.save(output / "poster.png")
            assert sha256(comp.frame(cue_frame)[0].tobytes()).hexdigest() == hashes[cue_frame]
        assert seen_routes == set(travel_times)
        assert overlaps, "A pre-cue Direct packet and a post-cue Fork packet must coexist in flight"
        assert {route for route, _, _ in arrivals} == seen_routes
        assert len(set(hashes.values())) >= 25
        before, after = snapshots[cue_frame - 1], snapshots[cue_frame]
        assert before["stage"]["name"] == "Default" and after["stage"]["name"] == "Reroute"
        assert after["stage"]["cue_seconds"] == REROUTE
        assert before["route_gains"]["direct"] == after["route_gains"]["fork"] == 1
        assert before["route_gains"]["fork"] == after["route_gains"]["direct"] == 0
        if expected is None:
            expected = snapshots
        else:
            assert expected == snapshots, "Aspects must share the same route and packet timing"
        with closing(Compositor(project, layer_cache=False)) as cold:
            i = overlaps[0]["frame"]
            assert sha256(cold.frame(i)[0].tobytes()).hexdigest() == hashes[i]
        aspects[key] = dict(
            distinct_panel_pixel_hashes=len(set(hashes.values())),
            cue_before=before,
            cue_after=after,
            cross_cue_overlap=overlaps[0],
            arrivals=[dict(route=r, launch=launch, arrival=a) for r, launch, a in sorted(arrivals)],
            deterministic_cold_seek=True,
        )
    return dict(
        sampled_frames=sampled_frames,
        reroute={"source_seconds": REROUTE, "frame": cue_frame},
        aspects=aspects,
    )


def qualify(output, local_master, font):
    temporary_preflight(output.parent)
    output.mkdir()
    projects, source = make_projects(output / "inputs", local_master, font)
    proof = inspect(projects, output)
    ffmpeg, ffprobe = binaries()
    videos = {}
    for key, project in projects.items():
        render(
            project,
            output / key,
            ffmpeg=ffmpeg,
            ffprobe=ffprobe,
            preset="veryfast",
            crf=18,
            chunked=False,
            layer_cache=False,
        )
        video = output / key / "video.mp4"
        _, receipt = decode(video, ffmpeg, ffprobe)
        assert receipt["frames"] == round((END - START) * FPS)
        media = next(s for s in probe(video, ffprobe)["streams"] if s["codec_type"] == "video")
        assert (media["width"], media["height"]) == (project.width, project.height)
        receipt.update(size=[project.width, project.height], pcm_sha256=audio_digest(ffmpeg, video))
        videos[key] = receipt
    assert len({video["pcm_sha256"] for video in videos.values()}) == 1
    result = dict(
        schema="framerudiments.circuit-atlas-gallery.v1",
        status="passed",
        source=source,
        videos=videos,
        identical_pcm=True,
        **proof,
    )
    write(output / "evidence.json", result)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(result), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Circuit Atlas · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#081224;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e9ea}p{max-width:77ch}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}
.portrait{max-width:360px}
</style>
<h1>Circuit Atlas</h1>
<p>Watch a live patchbay react to saved low- and high-frequency peaks from
<em>Star Lights Glow (Mystery Liquid Kick)</em> by Bass Ben &amp; Friends, a bundled StemLab demo.
The visual cue at 21.50 seconds sends new low-band pulses onto the lower Fork route.
Pulses already on the upper Direct route keep moving and reach their original destination.</p>
<section><h2>Native widescreen</h2><video controls playsinline preload="metadata" poster="poster.png"
 src="widescreen/video.mp4" aria-label="Circuit Atlas in widescreen"></video></section>
<section class="portrait"><h2>Native portrait</h2>
<video controls playsinline preload="metadata" src="portrait/video.mp4" aria-label="Circuit Atlas in portrait"></video>
</section>
<p>The inputs are saved frequency bands from the master, not separated instrument stems.
The audio is unretimed and identical in both aspect ratios. The software licence does not relicense the music.</p>
<p><a href="evidence.json">Source, routing, frame and audio checks</a> · <a href="../">All visualisations</a></p>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--master", type=Path, help="Use an exact local copy of the pinned StemLab demo master"
    )
    parser.add_argument(
        "--font",
        type=Path,
        default=Path(
            os.environ.get("FRAMERUDIMENTS_TEST_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        ),
        help="Font file to pin for patchbay labels",
    )
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master, args.font)
