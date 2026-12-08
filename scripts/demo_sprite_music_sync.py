"""Render short sprite-control examples from three exact bundled StemLab tracks."""

import argparse
from hashlib import sha256
from html import escape
import importlib.metadata
import json
from pathlib import Path
import shutil
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.io import sha256 as hash_file
from framerudiments.motion import Motion

STEMLAB_RELEASE = "1.15.0"
STEMLAB_COMMIT = "893422b14c319f61d1bbb09dd840f7d16d851f59"
ASSETS = {
    "arcadians": ("Arcadians", "Kieran Simkin", "arcadians/Arcadians - 320kbps.mp3",
                  "5a3d17d8b5b27d62a6bb9fa1f654c403db0341da826d650cc282dfa5758ee6de", 105., 145.),
    "star-lights": ("Star Lights Glow (Mystery Liquid Kick)", "Bass Ben & Friends",
                    "star-lights-glow-mystery-liquid-kick/master.mp3",
                    "48393fbb5ef5a1afc184ea388ce760612fe0c249c5c2f7caa57e563c6bd2e098", 44., None),
    "truth": ("The Truth Is a Virus", "Kieran Simkin", "the-truth-is-a-virus/master.mp3",
              "b11ac7c48df227ac51d94c05a245d3138acf1a002f851c55d98fd7fb7f0de510", 25., None),
}
CONSENSUS = "a4ea6f305bf02f8f0bc7156e7a5cf5cd7aea0872d902e9a47a207a7636a4bb78"
DURATION = 5


def acquire(root, remote, expected, fixture_root):
    if fixture_root:
        content = (fixture_root / remote).read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/kieransimkin/stemlab/{STEMLAB_COMMIT}/examples/{quote(remote)}"
        with urlopen(url, timeout=45) as response:
            content = response.read(20*1024*1024+1)
    if len(content) > 20*1024*1024 or sha256(content).hexdigest() != expected:
        raise ValueError(f"StemLab demo asset does not match its pinned bytes: {remote}")
    root.write_bytes(content)


def pin(path):
    return {"path": path.name, "sha256": hash_file(path)}


def save_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf8")


def rhythm(root, audio, start, key, known, fixture_root):
    import soundfile as sf
    info = sf.info(str(audio))
    if key == "truth":
        from stemlab.beat_map import export_document, seed_from_consensus

        digest = hash_file(audio)
        evidence = root / digest
        (evidence / ".source").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(audio, evidence / ".source/upload.mp3")
        (evidence / "beats").mkdir(exist_ok=True)
        consensus = evidence / "beats/consensus.json"
        acquire(consensus, "the-truth-is-a-virus/beats/consensus.json", CONSENSUS, fixture_root)
        path = root / "beat-timeline.json"
        timeline = export_document(seed_from_consensus(evidence, digest))
        save_json(path, timeline)
        bpm = float(json.loads(consensus.read_text(encoding="utf8"))["tempo_bpm"])
        origin_frame = next(b["frame"] for b in timeline["beats"] if b["beat"] == timeline["origin_beat"])
        return (dict(beat_timeline=pin(path), authority="Bundled StemLab BeatThis / BeatNet consensus",
                     status="estimated"), bpm, origin_frame/info.samplerate, path)

    # Neither source bundles an artist-approved phase map. Analyse a bounded
    # original-master range with a CPU tracker solely for the demonstration.
    from librosa import beat, frames_to_time

    warmup = int((start-5)*info.samplerate)
    y, sr = sf.read(str(audio), start=warmup, frames=16*info.samplerate, dtype="float32", always_2d=True)
    tempo, anchors = beat.beat_track(y=y.mean(axis=1), sr=sr, bpm=known, trim=False)
    if len(anchors) < 6:
        raise ValueError(f"Not enough detected beats in {key} demo interval")
    times = (frames_to_time(anchors, sr=sr) + warmup/sr).tolist()
    if sum(start <= t <= start+DURATION for t in times) < 5:
        raise ValueError(f"Not enough detected beats in the actual {key} excerpt")
    bpm = float(known) if known is not None else float(tempo.item())
    path = root / "beat-grid.json"
    save_json(path, dict(beats=times, model="librosa CPU beat tracker", review_status="estimated",
                         source_sha256=hash_file(audio), bpm=bpm, canonical_bpm_supplied=known is not None))
    return dict(beat_grid=pin(path), authority="Estimated CPU beat track on bundled master",
                status="estimated"), bpm, times[0], path


def picture(root, title, artist, clock):
    canvas = Image.new("RGB", (800,480), "#081421")
    d = ImageDraw.Draw(canvas)
    d.text((16,9), title, fill="#f0f5ff", font=ImageFont.load_default(size=21))
    d.text((16,35), f"{artist}  /  {clock}", fill="#b5c8dc", font=ImageFont.load_default(size=13))
    for (label, colour), (x,y) in zip(
        [("01  BEAT GRID", "#79dac8"), ("02  STEMLAB BASS FFT", "#93bcff"),
         ("03  STEMLAB PEAKS", "#ffaa80"), ("04  NATIVE RUDIMENT + TIMED CUE", "#d9b1ff")],
        [(8,54), (404,54), (8,266), (404,266)],
    ):
        d.rounded_rectangle((x,y,x+388,y+204), radius=12, fill="#102538", outline="#294c68")
        d.text((x+12,y+9), label, fill=colour, font=ImageFont.load_default(size=16))
    canvas.save(root / "back.png")
    for name, colour in zip(("beat","bass","peak","rudiment","predator"),
                            ("#77e9d3","#81b6ff","#ffba84","#d1a1ff","#ff554a")):
        sprite = Image.new("RGBA", (44,22))
        d = ImageDraw.Draw(sprite)
        d.polygon([(0,1),(13,6),(26,3),(43,10),(34,18),(15,16),(0,21),(5,11)], fill=colour)
        d.ellipse((33,8,37,12), fill="#13283f")
        sprite.save(root / f"{name}.png")


def render_song(root, ffmpeg, key, fixture_root):
    import soundfile as sf
    from dancerudiments_authoring.recording import write_recording
    from stemlab.analysis.rudiment_recordings import AxisSpec, EnvelopeBank, fourier_axes

    title, artist, remote, digest, start, known = ASSETS[key]
    root.mkdir(parents=True, exist_ok=True)
    audio = root / "master.mp3"
    acquire(audio, remote, digest, fixture_root)
    clock, bpm, origin, beat_file = rhythm(root, audio, start, key, known, fixture_root)
    sr = sf.info(str(audio)).samplerate
    bank = EnvelopeBank([audio], bpm=bpm, bpm_source=clock["authority"], bpm_status=(
        "confirmed" if known is not None else "estimated"), beat_zero_seconds=origin, phase_status="estimated",
        start_seconds=start-.5, end_seconds=start+DURATION+.2)
    axes = [AxisSpec("peak", audio), *fourier_axes(audio, bands=16, minimum=35, maximum=10000, spacing="log")]
    recording = bank.compose(axes, name="sprite_music_demo", normalization="per-axis")
    bank.verify_sources()
    rec = root / "stemlab-recording.json"
    write_recording(rec, recording)

    beat = dict(kind="beat-envelope", subdivision_beats=.5, accents=[1,.38,.78,.38],
                swing=.13, attack=.015, hold=.04, release=.22)
    analysis = dict(kind="analysis", file=pin(rec), source_sha256=digest, outside="quiet")
    bass = dict(analysis, frequency_hz=[35,180], reducer="rms")
    peak = dict(analysis, axes=["peak"], response="pulse", threshold=.024, gain=6,
                rise_seconds=.05, hold_seconds=.055, release_seconds=.13)
    named = dict(kind="named", pattern="circle", rate=.5, interpolate=True)
    def drive(target, source, axis, lo, hi, **extras):
        return dict(motion=source, axis=axis, target=target, range=[lo,hi], **extras)
    bounds = [[16,84,388,250], [412,84,784,250], [16,296,388,462], [412,296,784,462]]
    modes = ["school","double-eddy","shoal","ring-orbit"]
    mods = [
        [drive("style.speed", beat, "pulse", .15, .58), drive("style.width", beat, "pulse", 13, 23)],
        [drive("style.speed", bass, "value", .08,.72), drive("style.field_strength", bass, "value", .3,5.7)],
        [drive("style.width", peak, "value", 14,24)],
        [drive("style.flow_x", named, "x", -1.6,1.6), drive("style.flow_y", named, "y", -1.6,1.6),
         drive("style.target_orbit", beat, "pulse", 1.1,3.1)],
    ]
    picture(root, title, artist, "saved StemLab consensus" if key == "truth" else "estimated beat phase")
    layers = [
        dict(id=name, type="sprite-group", mode=mode, asset=pin(root / f"{name}.png"), seed=26+i,
             width=17, count=13, bounds=box, modulations=bindings)
        for i, (name, mode, box, bindings) in enumerate(zip(
            ("beat","bass","peak","rudiment"), modes, bounds, mods))
    ]
    layers[2]["predator"] = dict(asset=pin(root / "predator.png"), width=35, spawn_mode="signal",
        trigger_threshold=.37, cooldown_beats=.45, lifetime_beats=.85,
        modulations=[drive("predator.trigger_level", peak, "value", 0,1)])
    def mark(seconds):
        minutes, rest = divmod(seconds, 60)
        return f"[{int(minutes):02}:{rest:05.2f}]"

    timed = root / "sprite-structure.lrc"
    timed.write_text(f"{mark(start)}Orbit\n{mark(start+2.5)}Break out\n", encoding="utf8")
    layers[3]["cue_file"] = pin(timed)
    layers[3]["cue_actions"] = {
        "Break out": {"style": {"mode":"scatter-burst", "target_flee":3.9, "count":18},
                      "individuals": [{"index":0, "controls":{"width":29}}]},
    }
    data = dict(schema="framerudiments.project.v1", purpose="visualiser",
                width=800,height=480,fps=60, render_quality=dict(temporal_samples=1),
                audio=dict(source=pin(audio), sample_rate=sr, start_sample=round(start*sr),
                           end_sample=round((start+DURATION)*sr), fade_seconds=.025),
                background=dict(image=pin(root / "back.png")), clock=clock, layers=layers)
    project = Project(data, root)
    comp = Compositor(project, layer_cache=False)
    bounds_evidence = {}
    try:
        comp.frame(92)[0].save(root / "poster.png")
        for name, cfg, axis in [("beat",beat,"pulse"), ("bass",bass,"value"), ("peaks",peak,"value"),
                                 ("rudiment",named,"x")]:
            probe = Motion(cfg, root, project.clock)
            idx = probe.value_dimensions.index(axis)
            samples = [probe.values(c.source_seconds, continuous_beat=c.beat)[idx]
                       for c in (comp.context(frame) for frame in range(300))]
            bounds_evidence[name] = [min(samples),max(samples)]
            if max(samples)-min(samples) < .05:
                raise ValueError(f"{key}: {name} has insufficient measured variation")
        peak_layer = comp.layers[2]
        predator_entries = sorted({p.birth for t in range(300) for p in peak_layer._state(t).predators})
        if not predator_entries:
            raise ValueError(f"{key}: peak input did not trigger a predator")
        opening = comp.layers[3]._style(0)[0]["mode"]
        cut = comp.layers[3]._style(150)[0]["mode"]
        if (opening, cut) != ("ring-orbit", "scatter-burst"):
            raise ValueError(f"{key}: timed cue did not produce the authored mode change")
    finally:
        comp.close()
    render(project, root / "encoded", ffmpeg=ffmpeg, preset="veryfast",
           chunked=False, layer_cache=False, progress_interval_seconds=5)
    save_json(root / "evidence.json", dict(title=title, artist=artist, stemlab_release=STEMLAB_RELEASE,
        stemlab_fixture_commit=STEMLAB_COMMIT, source_path=remote, source_sha256=digest,
        source_seconds=[start,start+DURATION], beat_source=clock["authority"], beat_file_sha256=hash_file(beat_file),
        estimated_phase=True, consensus_parent_sha256=CONSENSUS if key=="truth" else None,
        recording_sha256=hash_file(rec), recording_axes=list(recording.dimensions), signals=bounds_evidence,
        timed_cue=dict(source_seconds=start+2.5, from_mode=opening, to_mode=cut, sha256=hash_file(timed)),
        peak_driven_predator_beats=predator_entries))


def pages(root, site):
    site.mkdir(parents=True, exist_ok=True)
    cards = []
    for key, (title, artist, *_rest) in ASSETS.items():
        target = site / key
        target.mkdir(exist_ok=True)
        for source, name in [("encoded/video.mp4","video.mp4"),("poster.png","poster.png"),
                             ("evidence.json","evidence.json")]:
            shutil.copyfile(root / key / source, target / name)
        cards.append(f'<section><h2>{escape(title)}</h2><p>{escape(artist)}</p>'
                     f'<video controls preload="metadata" poster="{key}/poster.png" '
                     f'aria-label="{escape(title)} beat and sprite-motion demo">'
                     f'<source src="{key}/video.mp4" type="video/mp4"></video>'
                     f'<p><a href="{key}/evidence.json">Source and analysis evidence</a></p></section>')
    html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StemLab music controls · FrameRudiments</title><style>
body{background:#081522;color:#e5efff;font:1.05rem system-ui;margin:2rem auto;padding:0 1rem;max-width:56rem}
a{color:#82efdb}video{display:block;width:100%;border-radius:.65rem;background:#102538}
section{margin:2rem 0}h2{margin-bottom:0}section p{margin:.4rem 0 1rem}
</style><h1>When the music moves the sprites</h1>
<p>Four panels compare beat-grid accents, measured bass energy, rising peaks that spawn
predators, and native DanceRudiment steering with a timed behaviour change on the same track. StemLab analysed the
actual bundled demo masters. Beat phase is estimated in all three examples;
The Truth Is a Virus uses its saved StemLab consensus. No phase is presented as artist-approved.</p>
<p>Short demonstration excerpts only. The software licence does not relicense the music.
<a href="../">Back to the visualisation gallery</a></p>"""
    (site / "index.html").write_text(html+"".join(cards)+"</html>", encoding="utf8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--ffmpeg", type=Path, required=True)
    p.add_argument("--pages", type=Path, required=True)
    p.add_argument("--stemlab-examples", type=Path, help="Read the same pinned examples from a local checkout")
    args = p.parse_args()
    if importlib.metadata.version("danceflow-stemlab") != STEMLAB_RELEASE:
        raise RuntimeError(f"Expected released StemLab {STEMLAB_RELEASE}")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix="probe-") as folder:
        p = Path(folder) / "write-test"
        p.write_bytes(b"ok")
        if p.read_bytes() != b"ok":
            raise RuntimeError("Temporary directory preflight failed")
        p.rename(p.with_name("renamed"))
    for key in ASSETS:
        render_song(root / key, args.ffmpeg, key, args.stemlab_examples)
    pages(root, args.pages)


if __name__ == "__main__":
    main()
