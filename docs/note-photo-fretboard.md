# MIDI over a guitar or bass photo

The photo-fretboard note view shows source-timed string and fret markers on a
still photograph. It uses the same pinned note timeline and audio clock as
tablature. It does not change the photograph, track a moving camera or
automatically detect an instrument.

```json
{
  "id":"bass-photo", "type":"notes", "view":"photo-fretboard",
  "bounds":[0,0,1920,1080], "tracks":[1],
  "file":{"path":"bass-notes.json","sha256":"<NOTE_TIMELINE_SHA>"},
  "photo_fretboard":{
    "photo":{"path":"bass.jpg","sha256":"<PHOTO_SHA>"},
    "landmarks":[
      {"fret":0,"first":[0.81,0.22],"last":[0.78,0.19]},
      {"fret":12,"first":[0.47,0.63],"last":[0.43,0.61]}
    ],
    "fingering":{"tuning":[43,38,33,28],"fret_count":24},
    "fit":"contain"
  }
}
```

1. At two or more visible fret wires, record where the first and last strings
   meet each wire. Points are normalized to [0,1] in the full EXIF-oriented
   photograph, measured from the upper-left. Enter landmarks in increasing fret
   order. They need not start at the nut, which helps when a hand covers it.
2. String 1 is normally the highest string. Keep its side consistent at each
   landmark even if the photo is mirrored. Use 64,59,55,50,45,40 for standard
   six-string tuning or 43,38,33,28 for standard four-string bass tuning.
   With a capo, count fret numbers relative to the capo.
3. Add more landmarks if needed; each interval uses its own projective
   mapping. Optional string_offsets lets you enter unequal normalized spacing
   from 0 to 1. Use show_calibration: true to inspect the wires. The marker
   goes just behind the fret wire, rather than at an equally spaced grid cell.
4. An optional crop [left,top,right,bottom] reframes in the original normalized
   photo coordinates; fit can be contain or cover. Off-camera or uncalibrated
   notes are reported rather than drawn at guessed positions.

Supply notes_sha256 and explicit positions inside fingering for the actual
performance's string/fret mapping. Otherwise, the existing constrained
tablature solver suggests playable positions for the tuning. This does not
establish which string an artist actually played. marker_size controls the
size of the highlight; labels: false removes the string:fret labels.

## Examples

Run both public gallery demos with the usual pinned FRAMERUDIMENTS_TEST_FONT:

```sh
python integration/qualify_photo_fretboard.py --public-gallery --output photo-fretboard-proof
```

GitHub Pages contains the generated calibration board and the supplied Purple
Squier Stratocaster reference. Their clips, posters and timing reports are
published; no other instrument images are part of the gallery. The Squier’s
pinned gallery-resolution image is kept out of PyPI artifacts. To make a
private clip, replace --public-gallery with --profile profile.json. A profile contains
photo (relative to the profile), title, tuning, fret_count, landmarks and
cues as [[string,fret],...]. Optional fields are capo, crop, fit,
string_offsets and marker_size. The qualifier synthesizes a short example
from the cue notes rather than claiming a song transcription.

[Public calibration demo](https://kieransimkin.github.io/FrameRudiments/photo-fretboard/).
