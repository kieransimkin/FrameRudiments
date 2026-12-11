"""Exercise native sprite-sheet loops through the render entry points."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import Compositor, FireRenderer, Project
from framerudiments.compositor import FrameContext
from framerudiments.io import sha256
from framerudiments.rudiment_renderers import RudimentFrame, RudimentSample
from framerudiments.sprite_animation import BeatSpriteLoop, SpriteSheet
from framerudiments.sprite_renderers import SpriteRenderer
from test_fire_methods import atlas  # noqa: F401 - fixture
from test_note_visualisers import interval, project_with, source, write_notes  # noqa: F401 - fixture
from test_particle_engine import FakeProject, layer
from test_rich_subtitles import block, font_file, indicator, project  # noqa: F401 - fixture
from test_sprite_groups import fixture  # noqa: F401 - fixture


COLORS = ((244, 0, 0, 255), (0, 244, 0, 255), (0, 0, 244, 255), (244, 244, 0, 255))
GRID = dict(columns=4, rows=1, cycle_beats=1)


@pytest.fixture
def sheet(tmp_path):
    path = tmp_path/"sheet.png"
    image = Image.new("RGBA", (80, 20))
    for index, colour in enumerate(COLORS):
        image.paste(colour, (index*20, 0, (index+1)*20, 20))
    image.save(path)
    return dict(path=str(path), sha256=sha256(path))


def test_phase_wrap_prebeat_offsets_and_authored_sequence():
    loop = BeatSpriteLoop(dict(cycle_beats=2, phase_beats=.5, frames=[3, 0, 2, 0],
                               offset_step=1, offsets={"2": -1, "6:1": 2}), 4)
    assert loop.index(-1) == 0
    assert loop.index(-.5) == 3
    assert loop.index(-.5, slot=3) == 0
    assert loop.index(-.5, slot=2) == 0
    assert loop.index(-.5, slot=1, birth=6) == 2
    assert loop.index(1.5) == 3
    jit = BeatSpriteLoop(dict(offset_jitter=13), 8)
    positions = [jit.index(10, slot=0, birth=i, seed=4) for i in range(28)]
    assert len(set(positions)) > 1
    assert positions == [jit.index(-5, slot=0, birth=i, seed=4) for i in range(28)]


@pytest.mark.parametrize("config", [dict(cycle_beats=0), dict(frames=[4]), dict(frames=[]), dict(clock="fps"),
                                    dict(offsets={"01": 2}), dict(offsets={"1": .25}), dict(columns=3)])
def test_invalid_assets_and_loop_fields_fail_closed(config):
    with pytest.raises(ValueError):
        SpriteSheet(Image.new("RGBA", (80, 20), COLORS[0]), {**GRID, **config})


@pytest.mark.parametrize("scope,repeated", [("source", 0), ("continuous", 3)])
def test_sprite_cache_seek_variable_tempo_and_repeat(fixture, sheet, scope, repeated):  # noqa: F811
    payload, _, _, root = fixture
    grid = root/"grid.json"
    grid.write_text('{"beats":[0,0.6,1.2,1.6,2.0]}', encoding="utf-8")
    cfg = dict(id="test", type="sprite", center=[120, 75], width=25, asset=sheet,
               sprite_animation=dict(GRID, clock=scope))
    p = Project(dict(payload, layers=[cfg],
                     clock=dict(status="confirmed", authority="test",
                                beat_grid=dict(path=str(grid), sha256=sha256(grid))),
                     audio=dict(payload["audio"], end_sample=12000, repeats=2)), root)
    with closing(Compositor(p)) as comp, closing(Compositor(p, layer_cache=False)) as cold:
        for frame, cell in [(36, 0), (39, 1), (45, repeated), (9, 2), (0, 0), (39, 1)]:
            assert comp.frame(frame)[0].getpixel((120, 75)) == COLORS[cell][:3]
            assert comp.frame(frame)[0].tobytes() == cold.frame(frame)[0].tobytes()


def test_school_and_predator_offsets_follow_cued_updates(fixture, sheet):  # noqa: F811
    data, cfg, _, root = fixture
    cues = root/"offsets.lrc"
    cues.write_text("[00:00.50][BURST]\n", encoding="utf-8")
    cfg.update(asset=sheet, count=3, sprite_animation=dict(GRID, offset_step=1),
               individuals=[dict(index=2, controls=dict(animation_frame_offset=1))],
               cue_file=dict(path=str(cues), sha256=sha256(cues)),
               cue_actions={"[BURST]": {"individuals": [{"index": 1, "controls": {"animation_frame_offset": -1}}]}},
               predator=dict(asset=sheet, sprite_animation=dict(GRID, frame_offset=3), every_beats=1))
    p = Project(dict(data, layers=[cfg]), root)
    with closing(Compositor(p)) as owner:
        at = owner.frame(15)[0].tobytes()
        report = owner.frame_reports()["group"]["animation_cells"]
        assert (report["style.0"], report["style.1"], report["style.2"]) == (0, 0, 3)
        assert 3 in [value for key, value in report.items() if key.startswith("predator.")]
        owner.frame(9)
        assert owner.frame(15)[0].tobytes() == at


def test_generic_particles_preserve_per_birth_offsets_and_seek(tmp_path, sheet, monkeypatch):
    p = FakeProject(tmp_path)
    emitter = layer(p, kind="particles", style=dict(rate=60, lifetime=.22, fade_in=0),
                    particle_sprite=sheet, sprite_animation=dict(GRID, offsets={"1": 1, "0:0": 3}))
    cells = []
    original = emitter._stamp

    def stamp(*args, cell=None, **options):
        cells.append(cell)
        return original(*args, cell=cell, **options)

    monkeypatch.setattr(emitter, "_stamp", stamp)
    with closing(emitter):
        def render(frame):
            img = Image.new("RGBA", (p.width, p.height))
            emitter.draw(img, p.context(frame))
            assert img.getbbox()
            return img.tobytes()
        first = render(0)
        assert cells == [3, 1]
        cells.clear()
        render(1)
        assert cells == [3, 1, 0, 1]
        assert render(0) == first


def test_lyric_cursor_and_word_bursts_use_their_own_loops(project, sheet, monkeypatch):  # noqa: F811
    view = indicator(project, block(project), sprite=sheet, sprite_animation=GRID,
                     particles=dict(mode="word", burst_count=2, speed=0, sprite=sheet,
                                    sprite_animation=dict(GRID, offset_step=1)))
    cells = []
    original = view.particle_sheet.cell

    def cell(index):
        cells.append(index)
        return original(index)

    monkeypatch.setattr(view.particle_sheet, "cell", cell)
    with closing(view):
        for frame, expected in [(5, 0), (8, 1), (5, 0)]:
            img = Image.new("RGBA", (project.width, project.height))
            view.draw(img, project.context(frame))
            assert view.frame_report["animation_cell"] == expected
            assert cells[-2:] == [expected, expected+1]
            assert img.getbbox()


def test_lyric_art_shares_the_native_layer_path(fixture, sheet):  # noqa: F811
    data, _, _, root = fixture
    lyrics = root/"lyrics.lrc"
    lyrics.write_text("[00:00.00]sprite only\n", encoding="utf-8")
    font = font_file()
    p = Project(dict(data, font=dict(path=str(font), sha256=sha256(font)),
                     lyrics=dict(path=str(lyrics), sha256=sha256(lyrics)),
                     captions=dict(box=[10, 10, 230, 140], font_size=24),
                     lyric_art=dict(placement=dict(center=[120, 75], width=25, sprite_animation=GRID),
                                    items=[dict(text="sprite only", asset=sheet)])), root)
    with closing(Compositor(p)) as owner:
        assert owner.frame(0)[0].getpixel((120, 75)) == COLORS[0][:3]
        assert owner.frame(4)[0].getpixel((120, 75)) == COLORS[1][:3]


def test_meteor_uses_head_and_historical_echo_phase(fixture, sheet):  # noqa: F811
    data, _, _, root = fixture
    p = Project(dict(data, layers=[dict(id="meteor", type="shooting-star", asset=sheet, width=22,
                                       sprite_animation=GRID, cycle_beats=2, origin=[.7,.3],
                                       origin_jitter=[0,0], travel=[-.4,.2])]), root)
    with closing(Compositor(p)) as owner:
        owner.frame(11)
        events = owner.frame_reports()["meteor"]["events"]
        assert {e["kind"] for e in events} == {"head", "echo"}
        assert len({e["animation_cell"] for e in events}) > 1


def test_visualiser_selects_global_sequence_and_per_stamp_offsets(sheet):
    renderer = SpriteRenderer((180, 140), dict(sprite_asset=sheet, sprite_columns=4, sprite_rows=1,
                                               sprite_animation=dict(frames=[0,2], offset_step=1)),
                              "sprite-motion-trails")
    renderer.prepare(SimpleNamespace(ref=lambda pin: pin, inputs=[]))
    context = FrameContext(0, 0, 0, 0, None, None)
    # Instrument the actual renderer's tile allocation, keeping native paint.
    draws = []
    original = renderer.bank.tile

    def tile(index, *args, **kwargs):
        draws.append(index)
        return original(index, *args, **kwargs)

    renderer.bank.tile = tile
    canvas = Image.new("RGBA", (180,140))
    renderer.render(RudimentFrame(context, ("x", "y"), (.5,.4), (RudimentSample(context, (.5,.4)),), 2, 1))
    renderer._stamps = 0
    renderer._stamp(canvas, 35, 35)
    renderer._stamp(canvas, 85, 35)
    assert draws[-2:] == [0, 2]
    assert canvas.getpixel((35,35)) == COLORS[0] and canvas.getpixel((85,35)) == COLORS[2]


def test_note_bursts_read_the_song_clock(source, sheet, monkeypatch):  # noqa: F811
    pin = write_notes(source, [interval(start=.25, end=.7)])
    p = project_with(source, pin, "note-impacts", impacts=dict(
        particle_sprite=sheet, sprite_animation=dict(GRID, offset_step=1), particles_per_note=2))
    with closing(Compositor(p)) as owner:
        emitter = owner.layers[0].extra.emitter
        cells = []
        original = emitter._stamp

        def stamp(*args, cell=None, **options):
            cells.append(cell)
            return original(*args, cell=cell, **options)

        monkeypatch.setattr(emitter, "_stamp", stamp)
        owner.frame(20)
        expected = emitter.sprite_loop.index(owner.context(20).beat)
        assert cells and cells[0] == expected
    edited = deepcopy(p.data)
    edited["clock"]["bpm"] *= .5
    with closing(Compositor(p)) as original, closing(Compositor(Project(edited, p.base))) as altered:
        assert original.layer_surfaces.dependencies != altered.layer_surfaces.dependencies


@pytest.mark.parametrize("method", ["footage", "sprites"])
def test_fire_atlas_methods_use_beats_not_simulation_age(atlas, method):  # noqa: F811
    with closing(FireRenderer((80, 68), method, asset=atlas, sprite_animation=dict(cycle_beats=1))) as fire:
        a, b = fire.render(.6, beat=0), fire.render(.6, beat=.5)
        assert a.getbbox() and b.getbbox()
        assert a.tobytes() != b.tobytes() and a.tobytes() == fire.render(.6, beat=1).tobytes()
        card = Image.new("RGBA", fire.size, "white")
        assert fire.burn(card, .6, .3, beat=0).tobytes() != fire.burn(card, .6, .3, beat=.5).tobytes()
