# Subtitle text and delivery

The SRT exporter writes the frame ledger's text directly in UTF-8. Apostrophes,
quotation marks, ampersands, angle brackets, Unicode punctuation and line breaks
are content. It does not HTML-escape them or decode entity-shaped source text.
YouTube documents its basic SRT input as
[plain UTF-8 without styling markup](https://support.google.com/youtube/answer/2734698?hl=en).

![The same source text goes to the raster caption and plain UTF-8 SRT](media/subtitle-text.svg)

*Generated explanatory diagram, not a screenshot of a caption service. The focused
export tests verify actual file bytes; no new animation is introduced by this fix.*

For example, source text `It's "ready" — café & tea` must keep those characters
in the `.srt` file. HTML escaping can instead put literal codes such as `&#x27;`
in a player's captions. The ASS exporter retains its separate escaping for
backslashes, override delimiters and line breaks.

The existing frame-interval rules are unchanged: the last event at a frame wins,
clears stop a caption, and timestamps are derived from the same frame ledger.
The regression in `tests/test_subtitle_plain_text.py` checks punctuation, Unicode,
literal entity-shaped text, simultaneous events, clears and ASS output.

## Existing delivery files

An exporter fix does not change files already delivered to a platform. Compare
the current saved caption track with its exact delivery source before preparing
a replacement. Preserve the original bytes and timestamps, correct only confirmed
encoding errors, then compare every cue after the platform saves the replacement.
Verify an affected caption in the public player as a separate check.

Do not indiscriminately HTML-decode an arbitrary lyric source. An entity-shaped
sequence may be intentional content. Keep historical render manifests intact
and record a corrected subtitle derivative separately when the original delivery
is immutable. Uploading a subtitle file does not replace the video or its audio.
