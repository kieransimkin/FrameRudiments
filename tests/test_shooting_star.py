"""Source-clock/path/alpha regression coverage; all fixtures are synthetic."""
from types import SimpleNamespace
from hashlib import sha256

from PIL import Image
import pytest

from framerudiments.shooting_star import ShootingStarLayer
from framerudiments.io import file_ref


@pytest.fixture
def meteor(tmp_path):
    path = tmp_path / "meteor.png"
    Image.new("RGBA", (30, 10), (80, 255, 150, 255)).save(path)
    project = SimpleNamespace(width=320, height=180, ref=lambda ref: file_ref(ref, tmp_path),
                              clock=SimpleNamespace(beat_at=lambda t: t*2))
    cfg = dict(id="meteor", type="shooting-star", asset=dict(path=str(path), sha256=sha256(path.read_bytes()).hexdigest()), width=30,
               origin=[.8, .1], origin_jitter=[.05, .05], travel=[-.5, .3])
    return project, cfg


def context(phase, *, source_seconds=None):
    return SimpleNamespace(frame=0, source_seconds=phase*4 if source_seconds is None else source_seconds,
                           source_beat=phase*8, cue=None)


def test_head_echo_identity_and_pass_order(meteor):
    layer = ShootingStarLayer(*meteor)
    assert layer.events(context(.05)) == []
    rows = layer.events(context(.3))
    head = next(row for row in rows if row["kind"] == "head")
    assert head["position"] == layer.position(0, head["sample"])
    echoes = [row for row in rows if row["kind"] == "echo"]
    assert echoes and all(row["sample"] < head["sample"] for row in echoes)
    assert all(row["position"] == layer.position(0, row["sample"]) for row in echoes)
    after = layer.events(context(.45))
    assert len(after) == 8 and all(row["kind"] == "echo" for row in after)
    assert layer.events(context(.99)) == []


def test_seek_pixels_seed_source_clock_and_distinct_cadence(meteor):
    project, cfg = meteor
    layer = ShootingStarLayer(project, cfg)
    def render(phase):
        image = Image.new("RGBA", (320, 180))
        layer.draw(image, context(phase))
        return image.tobytes()
    first = render(.25)
    render(7.8)
    assert first == render(.25)
    assert first != render(.25+1/240)
    other = ShootingStarLayer(project, dict(cfg, seed=1))
    assert other.position(0, .5) != layer.position(0, .5)
    assert layer.position(0, .5) != layer.position(1, .5)
    assert layer.events(context(.25, source_seconds=100))[0]["cycle"] == 0
    layer.close()
    other.close()


def test_cross_cycle_echoes_and_source_gates(meteor):
    project, cfg = meteor
    layer = ShootingStarLayer(project, dict(cfg, echo_fade=1.2))
    assert any(row["cycle"] == 0 for row in layer.events(context(1.05)))
    gated = ShootingStarLayer(project, dict(cfg, start_seconds=1, end_seconds=2))
    assert gated.events(context(.1)) == []
    assert gated.events(context(.6)) == []


def test_aspect_local_anchor_and_clip(meteor):
    project, cfg = meteor
    layer = ShootingStarLayer(project, dict(cfg, anchor=[1, .5], bounds=[100, 20, 200, 100]))
    image = Image.new("RGBA", (320, 180))
    bounds = layer.draw(image, context(.25))
    assert bounds and bounds[0] >= 100 and bounds[2] <= 200 and bounds[3] <= 100
    assert image.getchannel("A").getbbox() == bounds
    assert image.getchannel("A").getextrema()[0] == 0


@pytest.mark.parametrize("change", [dict(cycle_beats=0), dict(head_end=.01), dict(seed=True),
    dict(echoes=33), dict(echo_fade=0), dict(travel=[0, 0]), dict(anchor=[2, .5]),
    dict(width=8192), dict(origin=[float("nan"), 0]), dict(unknown=1)])
def test_strict_bounds(meteor, change):
    project, cfg = meteor
    with pytest.raises(ValueError):
        ShootingStarLayer(project, dict(cfg, **change))


def test_native_compositor_seek_cache_and_source_interval(meteor, tmp_path):
    import wave
    from framerudiments import Project, Compositor
    project, cfg = meteor
    audio = tmp_path / "silence.wav"
    with wave.open(str(audio), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        out.writeframes(b"\x00\x00" * 64000)
    data = dict(schema="framerudiments.project.v1", width=320, height=180, fps=60,
                purpose="visualiser", audio=dict(source=dict(path=str(audio), sha256=sha256(audio.read_bytes()).hexdigest()),
                sample_rate=8000, start_sample=8000, end_sample=40000, fade_seconds=0),
                clock=dict(bpm=120, authority="synthetic", status="synthetic"), layers=[cfg])
    comp = Compositor(Project(data, tmp_path))
    try:
        first, _ = comp.frame(0)
        comp.frame(180)
        again, _ = comp.frame(0)
        following, _ = comp.frame(1)
        assert first.tobytes() == again.tobytes()
        assert first.tobytes() != following.tobytes()
        assert comp.frame_reports()["meteor"]["clock"] == "source_beat"
        assert comp.evidence()["motions"] == {}
        assert comp.evidence()["shooting_stars"]["meteor"]["seed"] == 0
    finally:
        comp.close()
