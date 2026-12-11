# Keep karaoke highlights visible through word gaps

A word alignment can include an explicit release before the next word starts.
The lyric line stays visible, but older karaoke rendering cleared its current
colour during that gap. A short first word followed by a longer pause made the
highlight appear to flash off. Progressive captions also lost their completed
word colours during these gaps.

From 1.2.0, highlight/progressive captions keep the previous observed word
coloured until the next consecutive timed word begins in the same visible line:

```json
{
  "captions": {
    "box": [40, 200, 920, 300],
    "font_size": 44,
    "word_mode": "highlight",
    "word_gap_policy": "bridge"
  }
}
```

`bridge` is the default for `highlight` and `progressive`. `hide` retains the
previous acoustic-only appearance. `current` and separate word-caption lanes
default to `hide`; an explicit bridge still requires matching visible line
context. Plain and rich caption appearances share this policy.

The hold never starts before the first timed word or extends beyond the final
word release. A clear, different line identity or repeat stops it. Missing
intermediate word alignment is not invented. Exact onsets, release markers,
source audio and word SRT/ASS exports stay unchanged; `WordTrack.at()` and its
default `state()` continue to report acoustic state. Presentation consumers may
request `state(frame, line, gap_policy="bridge")` separately. Marker/particle
events remain tied to their original observations.

## Actual native demonstration

![Native acoustic-only and bridged highlights during the same first-word release gap](media/word-highlight-gaps.png)

[Play acoustic-only highlighting](media/word-highlight-gaps-hide.mp4) ·
[Play continuous highlighting](media/word-highlight-gaps-bridge.mp4).

These native 60 fps studies use the same authored synthetic words and tone,
with the same line/word onsets and releases. Only the caption gap policy
differs. They contain no private recording or campaign artwork. Source and
encoded checksums are retained in [the media receipt](media/word-highlight-gaps.json).

Reproduce them with a supplied, cleared font:

```sh
python scripts/demo_word_highlight_gaps.py --font /path/to/font.ttf \
  --output local/highlight-gap-demo --ffmpeg /path/to/ffmpeg
```

Focused regressions cover first and later words, exact next-word switching,
progressive colours, acoustic/export preservation, arbitrary seeking, explicit
hiding, line/repeat/clear boundaries, partial alignment and actual native glyph
pixels in plain and rich captions.

Maximum-quality rendering also keeps normalized annular `bar_gap` values
unchanged while increasing physical vector dimensions. An angular ratio is
not a pixel width; earlier supersampling could turn an explicit valid gap into
an invalid value and stop an otherwise valid circular visualiser.
