"""SRT is a plain UTF-8 delivery file, not an HTML transport."""

from fractions import Fraction

from framerudiments.subtitles import export_subtitles


def test_srt_preserves_punctuation_unicode_and_literal_text(tmp_path):
    text = 'Café — it\'s "ready" & <literal>\n日本語 🐝'
    events = [{"frame": 3, "text": text}, {"frame": 90, "text": ""}]

    export_subtitles(events, Fraction(60), 120, tmp_path, 1920, 1080)

    assert (tmp_path / "captions.srt").read_text(encoding="utf-8") == (
        f"1\n00:00:00,050 --> 00:00:01,500\n{text}\n"
    )


def test_export_does_not_decode_source_entities_or_change_frame_intervals(tmp_path):
    events = [
        {"frame": 0, "text": "discarded at the same frame"},
        {"frame": 0, "text": "Literal &#x27; stays literal"},
        {"frame": 60, "text": ""},
        {"frame": 90, "text": "Next {line}\\N"},
        {"frame": 120, "text": "outside"},
    ]

    export_subtitles(events, Fraction(60), 120, tmp_path, 1920, 1080)

    assert (tmp_path / "captions.srt").read_text(encoding="utf-8") == (
        "1\n00:00:00,000 --> 00:00:01,000\nLiteral &#x27; stays literal\n\n"
        "2\n00:00:01,500 --> 00:00:02,000\nNext {line}\\N\n"
    )
    ass = (tmp_path / "captions.ass").read_text(encoding="utf-8")
    assert "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,Literal &#x27; stays literal" in ass
    assert "Dialogue: 0,0:00:01.50,0:00:02.00,Default,,0,0,0,,Next \\{line\\}\\\\N" in ass
