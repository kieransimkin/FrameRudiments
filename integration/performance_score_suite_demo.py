"""Make matched cue-only and recorded-performance projects for the suite CI."""

from copy import deepcopy
from hashlib import sha256
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Project
from framerudiments.midi_control_import import import_midi_controls


def _pin(path):
    return {"path": str(path.resolve()), "sha256": sha256(path.read_bytes()).hexdigest()}


def _motif(path, colour, hot):
    # Original paired registration patterns. Keeping the centre stable makes
    # changes in the palette and outer geometry instantly comparable.
    size = 408
    image = Image.new("RGBA", (size, size))
    ink = ImageDraw.Draw(image)
    half = size / 2
    for j, extent in enumerate((74, 102, 131, 154, 184)):
        box = (half - extent, half - extent, half + extent, half + extent)
        for i in range(12):
            start = i * 30 + j * (9 if hot else 4)
            span = (24 if j % 2 else 15) if hot else (9 if j % 2 else 20)
            ink.arc(box, start, start + span, fill=colour, width=1 + 2 * (hot or j % 2 == 0))
    for i in range(12):
        a = math.tau * i / 12 - math.pi / 2
        lengths = (151, 192) if hot else (173, 193)
        a0, a1 = (
            (half + r * math.cos(a), half + r * math.sin(a)) for r in lengths
        )
        ink.line((*a0, *a1), fill=colour, width=3 if hot else 2)
    text = "D R O P" if hot else "P H A S E"
    ink.text((half, half - 8), text, fill=colour, font=ImageFont.load_default(size=20), anchor="mm")
    ink.text((half, half + 22), "S T A R  L I G H T S", fill="#f6f3ff",
             font=ImageFont.load_default(size=12), anchor="mm")
    image.save(path)


def _smf(path):
    # This open, authored control gesture is not a performer recording or an
    # inferred stem. It intentionally changes tempo at PPQN tick 960.
    from mido import Message, MetaMessage, MidiFile, MidiTrack

    midi = MidiFile(type=1, ticks_per_beat=480, tracks=[
        MidiTrack([MetaMessage("set_tempo", tempo=500000, time=0),
                   MetaMessage("marker", text="FR:Build", time=864),
                   MetaMessage("set_tempo", tempo=400000, time=96),
                   MetaMessage("marker", text="FR:Drop", time=2172),
                   MetaMessage("marker", text="FR:Breakdown", time=1368)]),
        MidiTrack([Message("control_change", control=16, value=value, time=ticks)
                   for ticks, value in [(672, 92), (192, 123), (708, 15), (600, 53), (960, 114), (480, 27),
                                        (888, 18), (960, 115), (480, 72)]])
    ])
    midi.save(path)


def performance_demo_projects(root, aspect, base, plate):
    """Return two ordinary native project documents; caller owns export."""
    root = Path(root) / f"performance-{aspect}"
    root.mkdir(parents=True)
    cool, warm, midi = (root / x for x in ("cool.png", "warm.png", "gesture.mid"))
    _motif(cool, "#82ebf9", False)
    _motif(warm, "#ff9774", True)
    _smf(midi)
    cue_only = deepcopy(base)
    width, height = cue_only["width"], cue_only["height"]
    layers = list(cue_only.get("layers", []))
    for layer in plate if isinstance(plate, (tuple, list)) else [plate] if isinstance(plate, dict) else []:
        if layer.get("id") not in {row.get("id") for row in layers}:
            layers.append(deepcopy(layer))
    sources = ["background", *(f"layer:{layer['id']}" for layer in layers)]
    cue_only["layers"] = [*layers, *[
        {"id": f"performance-{name}", "asset": _pin(path),
         "center": [width // 2, round(height * .49)], "width": round(min(width, height) * .76)}
        for name, path in [("cool", cool), ("warm", warm)]
    ]]
    cue_only["effect_graph"] = {
        "nodes": [
            *({"id": node, "type": "source"} for node in [*sources, "layer:performance-cool", "layer:performance-warm"]),
            {"id": "performance-colour", "type": "transition",
             "inputs": ["layer:performance-cool", "layer:performance-warm"], "progress": 0},
            {"id": "performance-amount", "type": "copy", "inputs": ["performance-colour"], "opacity": .62},
            {"id": "performance-mix", "type": "composite", "inputs": [*sources, "performance-amount"], "mode": "over"},
        ],
        "output": "performance-mix",
    }
    cue_only["performance_score"] = {
        "default": {"performance-colour": {"progress": .03}, "performance-amount": {"opacity": .52}},
        "cues": {
            "Build": {"state": {"performance-colour": {"progress": .48},
                                "performance-amount": {"opacity": .8}}, "transition_seconds": 1.15},
            "Drop": {"state": {"performance-colour": {"progress": 1},
                               "performance-amount": {"opacity": .98}}, "transition_seconds": .18},
            "Breakdown": {"state": {"performance-colour": {"progress": 0},
                                    "performance-amount": {"opacity": .61}}, "transition_seconds": .55},
        },
    }
    # Both panels retain this authored native cue score. The second panel
    # additionally overrides the colour target only while each CC value is leased.
    project = Project(cue_only, root.parent)
    bindings = [{"message": "cc", "channel": 1, "controller": 16, "node": "performance-colour",
                 "property": "progress", "minimum": 0, "maximum": 1}]
    result = [("Cue score only", cue_only)]
    for label, mode, alignment in (
        ("MIDI file tempo", "seconds", {"offset_seconds": 0}),
        ("StemLab beat grid", "beats", {"offset_beats": 0}),
        ("Cue markers", "markers", {"cue_markers": True}),
    ):
        take = import_midi_controls(project, _pin(midi), bindings=bindings, lease_frames=20, **alignment)
        if mode == "markers":
            events = {event["frame"] for event in take.document()["events"]}
            start = project.start_sample / project.sample_rate
            marked_frames = {
                math.ceil((cue["source_seconds"] - start) * project.fps - 1e-9)
                for cue in take.evidence["capture"]["cue_anchors"]
            }
            if len(marked_frames) != 3 or not marked_frames <= events:
                raise ValueError("Every authored marker needs a control event on its matching cue frame")
        result.append((label, dict(deepcopy(cue_only), midi_control_take=take.write(root / f"take-{mode}.json"))))
    return result


def score_synced_demo_projects(root, aspect, data):
    """Same beat-clocked score with raw-cue and resolved-score MIDI timing."""
    root = Path(root)
    assets = root / f"performance-{aspect}"
    project = Project(data, root)
    bindings = [{"message": "cc", "channel": 1, "controller": 16, "node": "performance-amount",
                 "property": "opacity", "minimum": 0, "maximum": 1}]
    return [
        (label, dict(data, midi_control_take=import_midi_controls(
            project, _pin(assets / "gesture.mid"), bindings=bindings, lease_frames=10, **{option: True},
        ).write(assets / f"{option}.json")))
        for label, option in [("MIDI follows original cue", "cue_markers"),
                              ("MIDI follows visual cue", "score_cue_markers")]
    ]


def midi_release_demo_projects(root, aspect, data):
    """Same score-synchronised gesture with fixed-frame and musical holds."""
    root = Path(root)
    assets = root / f"performance-{aspect}"
    project = Project(data, root)
    bindings = [{"message": "cc", "channel": 1, "controller": 16, "node": "performance-amount",
                 "property": "opacity", "minimum": 0, "maximum": 1}]
    controls = [
        ("Fixed frames, hard return", {"lease_frames": 10}, "fixed-hold"),
        ("Half beat, quarter-beat release", {"lease_beats": 0.5, "release_beats": 0.25}, "beat-hold"),
    ]
    return [(label, dict(data, midi_control_take=import_midi_controls(
        project, _pin(assets / "gesture.mid"), bindings=bindings, score_cue_markers=True, **hold
    ).write(assets / f"{key}.json"))) for label, hold, key in controls]
