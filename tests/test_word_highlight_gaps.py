"""Display continuity must not alter acoustic word observations or exports."""

from copy import deepcopy
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments.compositor import Compositor, TextBlock
from framerudiments.word_timing import WordTrack, word_export_ledger


def row(frame, text, index=None, *, line=0, order=0, cycle=0):
    return dict(frame=frame, text=text, word_index=index, line_frame=line if text else None,
                line_order=order if text else None, source_order=frame, cycle=cycle)


@pytest.fixture
def words():
    return [row(5, "First", 0), row(10, ""), row(30, "words", 1), row(40, ""),
            row(60, "glow", 2), row(80, "")]


LINE = dict(frame=0, source_order=0, cycle=0, text="First words glow")


@pytest.mark.parametrize("frame,expected", [(10, 0), (29, 0), (40, 1), (59, 1)])
def test_bridge_keeps_first_and_later_highlights_without_retiming(words, frame, expected):
    original = deepcopy(words)
    ledger = word_export_ledger(words, [LINE])
    track = WordTrack(words)
    assert track.at(frame, LINE) is None
    assert track.state(frame, LINE)["active"] is None
    state = track.state(frame, LINE, gap_policy="bridge")
    assert state["active"] == expected
    assert state["completed"] == tuple(range(expected))
    assert words == original and word_export_ledger(words, [LINE]) == ledger


@pytest.mark.parametrize("frame", [0, 4, 80, 90])
def test_bridge_does_not_extend_first_onset_or_last_release(words, frame):
    assert WordTrack(words).state(frame, LINE, gap_policy="bridge")["active"] is None


def test_bridge_lands_on_the_exact_following_word_and_preserves_random_seek(words):
    track = WordTrack(words)
    assert track.state(29, LINE, gap_policy="bridge")["active"] == 0
    assert track.state(30, LINE, gap_policy="bridge")["active"] == 1
    assert track.state(60, LINE, gap_policy="bridge")["active"] == 2
    assert track.state(20, LINE, gap_policy="bridge")["active"] == 0


@pytest.mark.parametrize("change", [{"line_frame": 25}, {"line_order": 1}, {"cycle": 1}])
def test_bridge_never_crosses_a_line_identity_or_repeat(words, change):
    words[2].update(change)
    assert WordTrack(words).state(20, LINE, gap_policy="bridge")["active"] is None


def test_bridge_never_guesses_an_unaligned_intervening_word(words):
    words[2]["word_index"] = 2
    assert WordTrack(words).state(20, LINE, gap_policy="bridge")["active"] is None


def test_no_line_and_explicit_line_clear_remain_empty(words):
    track = WordTrack(words)
    assert track.state(20, gap_policy="bridge")["active"] is None
    assert track.state(20, dict(LINE, text=""), gap_policy="bridge")["active"] is None


@pytest.mark.parametrize("policy", [None, False, "extend", [], {}])
def test_invalid_gap_policy_is_rejected(words, policy):
    with pytest.raises(ValueError, match="gap_policy"):
        WordTrack(words).state(20, LINE, gap_policy=policy)


@pytest.mark.parametrize("rich", [False, True])
def test_compositor_uses_display_policy_for_plain_and_rich_highlights(words, rich):
    calls = []
    caption = SimpleNamespace(word_mode="highlight", word_gap_policy="bridge", rich={} if rich else None,
                              draw_styled=lambda image, text, **state: calls.append(state))
    comp = SimpleNamespace(words=WordTrack(words), caption=caption,
                           project=SimpleNamespace(lyrics=[LINE]))
    context = SimpleNamespace(frame=20, lyric=LINE)
    Compositor._caption_draw(comp, None, LINE["text"], context)
    assert calls[-1]["active"] == 0
    caption.word_gap_policy = "hide"
    Compositor._caption_draw(comp, None, LINE["text"], context)
    assert calls[-1]["active"] is None


def test_text_block_defaults_and_explicit_acoustic_policy():
    project = SimpleNamespace(width=100, height=100, font_ref={"path": "unused"})
    for mode, expected in [("highlight", "bridge"), ("progressive", "bridge"), ("current", "hide"), ("off", "hide")]:
        config = dict(box=[0, 0, 100, 100], word_mode=mode)
        assert TextBlock(project, config, label="test").word_gap_policy == expected
        assert TextBlock(project, dict(config, word_gap_policy="hide"), label="test").word_gap_policy == "hide"
    with pytest.raises(ValueError, match="word_gap_policy"):
        TextBlock(project, dict(config, word_gap_policy=[]), label="test")


@pytest.mark.parametrize("rich", [False, True])
def test_composited_pixels_keep_the_first_word_highlighted_in_a_gap(words, rich):
    from test_rich_subtitles import font_file
    project = SimpleNamespace(width=320, height=100, font_ref={"path": str(font_file())})
    config = dict(box=[0, 0, 320, 100], font_size=24, stroke=0,
                  colour="#ffffff", word_colour="#00ffff", word_mode="highlight")
    if rich:
        config["effects"] = {"bevel": {"depth": 1}}
    block = TextBlock(project, config, label="test")
    project.lyrics = [LINE]
    comp = SimpleNamespace(words=WordTrack(words), caption=block, project=project)

    def paint(frame):
        image = Image.new("RGBA", (320, 100))
        Compositor._caption_draw(comp, image, LINE["text"], SimpleNamespace(frame=frame, lyric=LINE))
        return image.tobytes()

    assert paint(5) == paint(20) == paint(29)
    assert paint(30) != paint(29)
    assert paint(80) != paint(20)
