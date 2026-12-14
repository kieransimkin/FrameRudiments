from types import SimpleNamespace

import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import _stack_identity
from test_raster_detail_motion import graph


def conf():
    return dict(
        refinement=dict(refiner="sd15-tile", options=dict(prompt="fractal", prompt_to="knot", seed=10)),
        timeline=dict(clock="output_seconds", keyframes=[
            dict(at=0, set={"refinement.options.prompt_mix": 0, "refinement.options.prompt": "fractal"}),
            dict(at=2, set={"refinement.options.prompt_mix": 1}),
            dict(at=3, set={"refinement.options.prompt": "smoke", "refinement.options.prompt_to": "glass",
                            "refinement.options.prompt_mix": 0}),
        ]),
    )


def test_text_tracks_hold_and_prompt_mix_is_continuous_and_seekable():
    g = EffectGraph(graph(conf()))
    def at(t):
        c = SimpleNamespace(output_seconds=t)
        return g._resolved_configs(context=c)["cam"]["rastermoves_zoom"]["refinement"]["options"]
    assert at(1) == dict(prompt="fractal", prompt_to="knot", seed=10, prompt_mix=.5)
    assert at(2)["prompt"] == "fractal"
    assert at(3)["prompt"] == "smoke"
    assert at(3)["prompt_to"] == "glass"
    assert at(3)["prompt_mix"] == 0
    assert at(1)["prompt_mix"] == .5
    assert "rastermoves_zoom.refinement.options.prompt_mix" in g.control_descriptors("cam")


def test_stack_identity_depends_on_prompt_blend():
    a = conf()
    b = conf()
    a["refinement"]["options"]["prompt_mix"] = .25
    b["refinement"]["options"]["prompt_mix"] = .75
    assert _stack_identity(a) != _stack_identity(b)


def test_text_track_refuses_number():
    c = conf()
    c["timeline"]["keyframes"][0]["set"]["refinement.options.prompt"] = 12
    with pytest.raises(ValueError, match="must be text"):
        EffectGraph(graph(c))
