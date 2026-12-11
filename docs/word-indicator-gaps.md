# Keep the follower moving through word gaps

A sung word can end before the next one begins. The line may remain visible
through that gap. Previously, the word indicator returned before drawing either
its cursor or still-live particles whenever the acoustic word state cleared.
This made a between-word hop blink off in the middle of its path.

FrameRudiments 0.4.49 separates the decorative position from the acoustic state.
The next word still lands on its exact encoded onset. Highlights, source audio,
word releases, line clears and the native beat clock remain unchanged.

The marker policy itself does not extend a highlight. From 1.0.2, caption
highlight continuity has its own independent
[`word_gap_policy`](word-highlight-gaps.md); its display hold does not alter
the acoustic state or marker/particle triggers described here.

```json
{
  "word_indicator": {
    "travel_mode": "between_words",
    "gap_policy": "bridge",
    "travel_frames": 10,
    "travel_arc": 24
  }
}
```

`between_words` defaults to `bridge`. The original `after_hit` mode defaults to
`hide`; either mode accepts an explicit `bridge` or `hide`. During a bridged
gap, the frame report marks `bridged_gap: true` and `sung_word_active: false`.
The reported word identifies the decorative anchor; it does not claim the word
is still being sung. Word/cue bursts fire only on their original event frames.

The cursor waits at the previous word until the existing pre-hit travel window,
then follows the same native smoothstep/arc/bounce to the next onset. Particle
births use that same source-clocked position, so live trails remain visible.
Repeated or backward seeks reconstruct the same particle layout.

Bridging is limited to a real following word within the same visible line and
repeat cycle. It does not paint before the first word, after the final word's
release, after a lyric clear, or through a transition to another lyric line.
Explicit `gap_policy: "hide"` retains the previous gap visibility.

## Verification

![Actual native comparison: the legacy cursor has disappeared during a release gap while the bridged cursor and its trail remain visible](media/word-indicator-gaps.png)

[Play the actual four-second, 60 fps comparison](media/word-indicator-gaps.mp4).
Both sides use the same authored synthetic word ledger and three tone pulses.
Only `gap_policy` differs. At one second both highlights clear, while the right
cursor and live trail continue towards the next onset. The words remain visible.
There is no speech, private recording or campaign artwork in this example.
[Media/source hashes](media/word-indicator-gaps.json).

Reproduce it with a caller-supplied, cleared font:

```sh
python examples/word_indicator_gap_comparison.py --font /path/to/font.ttf \
  --output local/word-gap-comparison --ffmpeg /path/to/ffmpeg
```

Regression coverage checks the cursor and live particles during release gaps,
unchanged acoustic/highlight states, exact next-word landings, arbitrary seek
reconstruction, explicit legacy hiding, and first/last-word, clear, line and
cycle boundaries. Native source and encoded comparison media are generated
from synthetic audio/text; no private recording or artwork belongs in this guide.
