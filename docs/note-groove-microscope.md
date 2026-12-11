# MIDI groove microscope

The `groove-microscope` note view compares actual MIDI attacks with the
project beat grid. The empty marker sits on the nearest reference cell.
The filled marker stays at the real onset time. Its height magnifies
the signed timing offset: above the lane is early, below it is late.
The display never quantizes the take, moves an onset, synthesizes a
replacement hit or alters the project soundtrack.

```json
{
  "id":"drum-groove","type":"notes","view":"groove-microscope",
  "bounds":[0,0,1920,1080],"channels":[10],
  "file":{"path":"drum-notes.json","sha256":"<NOTE_TIMELINE_SHA>"},
  "groove":{
    "subdivision":2,"swing":0.3333333333,"time_mode":"scroll",
    "offset_limit_ms":85,
    "lanes":[
      {"name":"Kick","keys":[36]},
      {"name":"Snare","keys":[38]},
      {"name":"Hi-hat","keys":[42,44,46]}
    ]
  }
}
```

- The reference is the existing project clock, including pinned StemLab
  evidence, tempo changes, and beat origin when present. Each repeat compares
  with its own copy of the source slice. Targets outside that slice do not
  participate. Ties choose the earlier grid cell, and the original
  clock authority/status remains in the layer evidence.
- Subdivision 2 means eighths, 4 means sixteenths, and 3 means triplets.
  Swing 0 is straight. Swing 1/3 delays every odd cell by one third of a
  subdivision, making a 2:1 pair. Swing requires an even subdivision; it
  changes the comparison grid only. Phase is set in beats with phase_beats.
- Offset is actual minus reference in milliseconds. The color tolerance
  (on_time_ms, default 5) affects only classification. offset_limit_ms
  limits visual displacement; outliers still retain their full measured
  offsets and show a triangle. An optional match_window_ms leaves a distant
  hit unmatched rather than assigning it to a potentially unintended cell.
- Select explicit lanes or group_by key, track or channel. The renderer
  counts zero-length MIDI taps and never merges simultaneous hits.
  time_mode scrolls or shows an overview; MIDI and audio are unchanged.
  Labels use the pinned project font and show the most recent visible
  hit's offset in each lane.

## Compare the two references in the demo

Use the usual pinned FRAMERUDIMENTS_TEST_FONT:

```sh
python integration/qualify_groove_microscope.py --output groove-proof
```

The same four-second fixture is rendered against straight eighths and
against 2:1 swing. It includes a variable-tempo beat grid, a kick 14 ms
early, a snare 23 ms late, and hi-hats on swung eighths. At 120 BPM an
offbeat hi-hat reads about +83.3 ms against straight eighths and 0 ms
against the swung reference. The original hit times are verified equal
in both clips. This is an authored fixture, not a claim about a
particular recorded musician's timing.

[Groove microscope gallery](https://kieransimkin.github.io/FrameRudiments/groove-microscope/).
