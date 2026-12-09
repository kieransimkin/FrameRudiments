# Stem Conversation

Stem Conversation is a scrolling, source-timed view of detected onsets in
two to eight named lanes. Use saved StemLab peak axes from aligned stems
or use named master-frequency proxies when separated stems aren't available.

- **Dots** retain the original peak timestamps. Strength sets their size.
- **Vertical marks** group peaks on different lanes within the together
  tolerance. A group starts at the earliest hit, so a train of slightly
  spaced hits does not chain into one long group.
- **Curves** link adjacent groups with disjoint lane sets when the second
  follows the first within the reply window. The link appears after the
  later group closes. A repeated hit on the same lane is not a reply.
- **Shaded spans** mark time without a detected onset. A sustained voice can
  still be audible through that gap; it does not mean the mix is silent.

These are timing relationships, not a claim about musical intent. The scene
does not quantize, separate or modify the audio. No future hits are drawn;
history restarts at the beginning of each repeated excerpt.

```json
{
  "id": "conversation",
  "type": "sonic-visualiser",
  "mode": "stem-conversation",
  "bounds": [0, 0, 1920, 1080],
  "conversation": {
    "window_seconds": 3.0,
    "together_seconds": 0.045,
    "reply_seconds": 0.75,
    "gap_seconds": 0.35
  },
  "peaks": [
    {
      "name": "Bass",
      "axis": "bass_peak",
      "file": {"path": "analysis.json", "sha256": "<recording hash>"},
      "source_sha256": "<bass stem audio hash>"
    },
    {
      "name": "Drums",
      "axis": "drum_peak",
      "file": {"path": "analysis.json", "sha256": "<recording hash>"},
      "source_sha256": "<drum stem audio hash>"
    }
  ]
}
```

`window_seconds` is 0.5–12, `together_seconds` is 0–0.2,
`reply_seconds` is at least the together window and at most 2,
and `gap_seconds` is 0.04–4. Labels default to on when a pinned project
font is supplied. Shared source hashes, per-axis offsets, thresholds,
minimum peak gaps and palette work as in the [other sonic layers](sonic-visualisers.md).
For dense material, the view retains the most recent 128 visible hits and
48 visible groups. Its frame report distinguishes omitted hits and records the
actual times and lane names for visible relationships.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/stem-conversation/)
uses four filtered master-audio lanes from the same *Arcadians* excerpt,
not isolated instrument stems. Reproduce it with
`python integration/qualify_stem_conversation.py --output conversation-proof`.
