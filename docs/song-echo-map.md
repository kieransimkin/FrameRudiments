# Song Echo Map

Two recurrence maps of the same source timeline. **Harmony** connects windows
with similar sequences of pitch-class energy. **Rhythm** connects windows with
similar patterns of onsets in three frequency ranges. The two lanes are ranked
independently. Bright arcs connect the current window to other intervals;
the straight playhead line is at the exact source time of the rendered frame.

[Watch the native comparison](https://kieransimkin.github.io/FrameRudiments/song-echo-map/).
The demo displays a full-song analysis of the pinned StemLab demo *Star Lights
Glow (Mystery Liquid Kick)* under a seven-second excerpt. Its windows approximate
four beats at **one estimated BPM** and one estimated starting phase. That
estimate only sets the analysis windows and does not retime the audio.

## Prepare an analysis

The renderer reads JSON only. To compile it, install `framerudiments[echo_analysis]`
and use an actual mono or stereo master. The compiler uses
[librosa chroma](https://librosa.org/doc/0.11.0/generated/librosa.feature.chroma_stft.html)
and [multiband onset strength](https://librosa.org/doc/0.11.0/generated/librosa.onset.onset_strength_multi.html)
after harmonic/percussive separation. It compares ordered subwindows by cosine
similarity, ignores silent or undersized windows, skips immediate neighbours,
and retains at most three ranked links per window in each lane.

```sh
python -m framerudiments.sonic_echo_analysis master.wav echo.json --window-seconds 2 --anchor-seconds 0
```

Window size is 1–12 s. The anchor defines the phase of the fixed window grid.
Use `--gap-windows`, `--harmony-min`, or `--rhythm-min` to tune the results.
The tool leaves the master untouched, limits analysis to ten minutes and 640
windows, and records the original source SHA-256, native sample rate, absolute
sample boundaries, method, and similarity thresholds. These links are
suggestions, not detected choruses, named chords, or duplicate sections.
Differences in tempo, transposition, instrumentation and window placement can
affect the scores; the compiler does not silently time-warp or transpose tracks.

## Render

```json
{
  "type": "sonic-visualiser",
  "id": "echo",
  "mode": "song-echo-map",
  "bounds": [24, 100, 1056, 500],
  "echo_map": {
    "file": {"path": "echo.json", "sha256": "<analysis hash>"},
    "lanes": ["harmony", "rhythm"],
    "maximum_links": 120,
    "minimum_score": {"harmony": 0.80, "rhythm": 0.68}
  }
}
```

The file must match the pinned master hash and sample rate, and its window
boundaries must cover the project excerpt. Trimming the render or repeating an
excerpt retains the full map and uses source time, rather than restarting the
graph axis. Filter out a lane, raise a display threshold, or lower the link
count to make a dense chart easier to read. The display cap retains the highest
scoring links; it does not re-analyse the audio. Active links reported on each
frame include the linked window's exact start time and score.

The gallery verifies distinct harmony and rhythm matches, exact timeline
reading, cold seeking, and unchanged audio between widescreen and portrait.
Tests also use controlled chord and onset patterns to ensure each lane
can recognise a match the other does not.
