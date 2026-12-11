"""Use actual native camera depth to test observed temporal compositing."""

from contextlib import closing

import numpy as np
import pytest

from framerudiments import Compositor, Project
from framerudiments.depth_echo import depth_mask
from test_beat_prism import project_docs as project_docs


def test_depth_mask_obeys_visibility_and_depth_edges():
    here = np.array([[0., 2., 3., 4., 5.]], dtype=np.float32)
    was = np.array([[3., 2., 4., 2., 5.]], dtype=np.float32)
    earlier = np.array([[0., 2., 3., 4., 5.]], dtype=np.float32)
    mask = depth_mask(here, [was, earlier], {"depth": (3., 5.), "opacity": .5})
    assert np.asarray(mask).ravel().tolist() == [0, 0, 128, 0, 0]
    assert depth_mask(here, [was], {"background": True, "opacity": 1}) is None


def _projects(fixture):
    root, doc, _ = fixture
    doc.update(width=80, height=72)
    doc["layers"][0]["bounds"] = [0, 0, 80, 72]
    doc["layers"].append(dict(
        id="camera", type="sonic-visualiser", mode="relight-the-set", bounds=[0, 0, 80, 72],
        relight=dict(native=dict(animate=True, style=dict(
            camera_distance=3.3, orbit=106, rings=9, segments=16, background="#00000000",
            ambient=.8, colours=["#af60c8", "#51b6e0", "#a594ce"],
        )), reactive=False),
    ))
    matched = dict(depth_source={"layer": "camera"}, rejoin_cues=["Drop"],
                   rejoin_grid_beats=2, rejoin_hold_beats=.25, regions=[
                       dict(id="mesh", depth=[2.6, 7], delay_beats=.5),
                       dict(id="back", background=True, hold_cue="Snare"),
                   ])
    return root, doc, dict(doc, post_effects=dict(temporal_fx=dict(beat_prism=matched)))


def test_native_camera_depth_echo_and_cue_rejoin(project_docs):
    root, original, echo = _projects(project_docs)
    with (
        closing(Compositor(Project(original, root), layer_cache=False)) as live,
        closing(Compositor(Project(echo, root), layer_cache=False)) as effect,
    ):
        a = np.asarray(live.frame(9)[0])
        out, ctx = effect.frame(9)
        report = effect.post_pipeline.last_report["temporal_fx"]
        assert ctx.source_seconds == .9 and report["sources"] == [6, 7, 9]
        assert report["stages"][-1] == dict(effect="depth_echo", drawn_regions=["mesh", "back"], rejoin_cue=None,
                                           depth_source="camera", visibility="current_and_history_camera_z")
        layer = live.layers[1].relight
        current, earlier = (layer.camera_aov(t).depth for t in (.9, .7))
        assert not np.array_equal(current, earlier)
        near_live = (current > 0) & (current < 2.6)
        protected_background = (current == 0) & (earlier > 0)
        changed = np.any(a != np.asarray(out), axis=-1)
        assert near_live.any() and not changed[near_live].any()
        assert protected_background.any() and not changed[protected_background].any()
        assert (changed & (current > 0)).any()
        assert (changed & (current == 0)).any()
        for index in (10, 11, 30):
            assert effect.frame(index)[0].tobytes() == live.frame(index)[0].tobytes()
        assert effect.frame(9)[0].tobytes() == out.tobytes()
    with closing(Compositor(Project(echo, root), layer_cache=False)) as cold:
        assert cold.frame(9)[0].tobytes() == out.tobytes()


def test_depth_echo_requires_an_aligned_real_camera(project_docs):
    root, _, effect = _projects(project_docs)
    effect["layers"][1]["bounds"] = [0, 0, 79, 72]
    with pytest.raises(ValueError, match="full-frame relight"):
        Compositor(Project(effect, root), layer_cache=False)
