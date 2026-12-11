"""Original relit geometry with depth-clocked and rectangular time regions."""

from copy import deepcopy
from hashlib import sha256


def depth_echo_demo_projects(base, plate, snare_cues):
    """Return untouched, rectangular and moving-camera-depth projects."""
    width, height = base["width"], base["height"]
    scene = dict(
        id="echo-camera", type="sonic-visualiser", mode="relight-the-set", bounds=[0, 0, width, height],
        relight=dict(
            native=dict(animate=True, style=dict(
                geometry="torus", camera_distance=3.15, orbit=106, rings=8, segments=16,
                background="#00000000", ambient=0.8, metallic=0.32,
                colours=["#a780fb", "#e16ccb", "#5688ec", "#67dafa"],
            )),
            reactive=False,
        ),
    )
    common = deepcopy(base)
    common.update(layers=[deepcopy(plate), scene],
                  cues=dict(path=str(snare_cues), sha256=sha256(snare_cues.read_bytes()).hexdigest()))
    settings = dict(rejoin_cues=["Drop"], rejoin_grid_beats=1, rejoin_hold_beats=1)
    rect = dict(settings, regions=[
        dict(id="middle", rect=[0, 0, .43, 1], delay_beats=.5),
        dict(id="far", rect=[.57, 0, 1, 1], hold_cue="Snare"),
    ])
    depth = dict(settings, depth_source=dict(layer="echo-camera"), regions=[
        dict(id="middle", depth=[2.5, 3.5], delay_beats=.5),
        dict(id="far", depth=[3.5, 10], hold_cue="Snare"),
        dict(id="no-surface", background=True, hold_cue="Snare"),
    ])
    variants = [("Original", common)]
    for label, effect in (("Rectangular Beat Prism", rect), ("Camera-depth echo", depth)):
        doc = deepcopy(common)
        doc["post_effects"] = dict(temporal_fx=dict(beat_prism=effect))
        variants.append((label, doc))
    return variants
