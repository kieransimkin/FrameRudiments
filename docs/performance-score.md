# Performance Score

Layer a source-cued visual arrangement, native DanceRudiments controls and an
optional saved MIDI or OSC take on the **same existing effect graph**. For
example, one outline can hold a cool colour through the opening, build toward
orange at the next cue and flare on the drop. A brief MIDI gesture can override
that colour, then release back into the currently running arrangement.

## Author the arrangement

Use a pinned project `cues` file with named LRC or CUE events and an existing
`effect_graph`. Add `performance_score` to the same project:

```json
"performance_score": {
  "default": {"colour": {"progress": 0.08}, "motif": {"opacity": 0.54}},
  "cues": {
    "Build": {
      "transition_seconds": 1.2,
      "state": {"colour": {"progress": 0.6}, "motif": {"opacity": 0.84}}
    },
    "Drop": {
      "transition_seconds": 0.12,
      "state": {"colour": {"progress": 1}, "motif": {"opacity": 0.99}}
    },
    "Breakdown": {
      "transition_seconds": 0.6,
      "state": {"motif": {"opacity": 0.4}}
    }
  }
}
```

Each state maps node IDs to native property names, including properties with
dots, such as `warp_amplitude.x`. Only animatable numeric and integer graph
properties are admitted. Omitted defaults use the graph's authored value;
omitted cue properties return to the score default. Transitions use the
existing [Stage Track](pressure-emblem.md#source-cue-scene-track) smoothstep on
native source seconds. A new cue during a ramp begins at the actual current
value; a zero-duration cue switches immediately. Integers round half-up;
graph validation still checks valid combinations. Topology and categorical
properties are not changed by this track.

Cue timing wraps with the underlying source excerpt, including a state already
in effect before its first rendered sample. The score evaluates at each
subframe, while a recorded take holds for its normal encoded-frame interval.
A pinned absolute cue does not move if the beat grid changes.

## Start on the grid or time a fade in beats

Each Performance Score cue can keep `transition_seconds` or instead set
`transition_beats`. Use `quantize_beats` independently to move **only the
visual cue** forward onto the next grid point. For example:

```json
"Drop": {
  "quantize_beats": 4,
  "phase_beats": 0,
  "transition_beats": 0.5,
  "state": {"colour": {"progress": 1}, "motif": {"opacity": 0.99}}
}
```

The example starts on the next point of the authored four-beat grid and
completes after half a beat. An on-grid cue stays where it is. A fractional
grid is allowed; `phase_beats` shifts the grid and must be less than the grid
interval. These settings don't infer the song's bars or change its timing.
At variable tempo, the interpolation advances by musical phase rather than
elapsed seconds. A new cue that interrupts a fade starts at its current
value, and an exact source repeat retains the same cue phase. A quantized cue
that would cross the source cut is omitted; conflicting resolved cues are
rejected instead of picking a winner.

Existing seconds cues are unchanged. Neither the pinned cue file nor the
audio moves. Imported `--cue-markers` still match the original cue time.
Use `--score-cue-markers` to follow the resolved visual start instead. The
render report retains both the authored and resolved times.

[Compare seconds and beat-clocked fades](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/#beat-ramp).
Both panels use the same excerpt and cue file.

## Add a saved performance

Attach an existing [finite MIDI take](midi-controls-m15.md) or [finite OSC
take](osc-controls-m15.md), as before. The precedence is authored graph → cue
base → native motion → active take. Native `add`, `multiply` and weighted
`set` use the cue state as their base. The existing finite-take guard still
disallows recording onto a native motion target; **both can independently
overlay cue targets**. After an event's configured lease expires, playback
resumes the *current* cue state at the elapsed phase, not the value before the
gesture. Cue edits do not force retaking an otherwise source/graph-compatible
absolute gesture. One MIDI or OSC take can be attached at a time; normal
rendering opens no device or socket.

To import a device-free performance from a Standard MIDI File, use the existing
optional `framerudiments[notes]` Mido extra and write a finite take:

```shell
framerudiments-midi import-controls source-project.json gesture.mid \
  --bindings cc-bindings.json --offset-seconds 0 --lease-frames 18 \
  --output performance-take.json
```

`cc-bindings.json` uses the [existing MIDI binding list](midi-controls-m15.md#capture-from-the-existing-media-owner),
for example:

```json
[
  {"message":"cc","channel":1,"controller":16,"node":"colour",
   "property":"progress","minimum":0,"maximum":1}
]
```

Add the returned file pin as `midi_control_take` to the project and use the
normal `plan`, `preflight` or `render` command. The imported take is portable
and does not require Mido to replay. The evidence names the original SMF SHA,
parser, tempo-change count and explicit alignment; keep the original SMF for
future edits, not as a render dependency.

SMF timing is the exact merged PPQN tempo map for type 0/1, including changes
in a separate conductor track. Supply an explicit **output-time offset** for
SMF tick zero (negative values trim preroll). An event lands on the first
encoded frame not earlier than its time. The last matching event for each
address on each frame wins in track/event order. Only bound CC 0–119 and
pitch bend are used. Neither the SMF nor the take re-times the project's
clock, audio, lyrics, or structural cues. The take progresses in encoded
output time even when the source is repeated; duplicate an SMF gesture
explicitly if it should replay on each cycle.

The suite demonstration shows the same motif and audio with cue-only and
cue-plus-MIDI renders. Its CC gestures are authored for comparison, not a
physical capture or learned analysis. Native picture and audio are qualified
separately; a published clip is not implied by a local run.

## Lock the gesture to a song's beat map

Use `--offset-beats 0` **instead of** `--offset-seconds 0` in the import
command to put MIDI tick zero at the first beat coordinate of the selected
programme (including that first sample's fractional beat phase). Use a
positive or negative fractional offset to place the gesture later or trim
its preroll. For example, `--offset-beats 4` places tick zero four beats
after the programme starts, not necessarily on a bar line.

Each quarter note in the MIDI tick grid becomes one continuous project beat.
The file's conductor tempo is validated but does not set the playback speed
in this mode. A saved variable-tempo StemLab beat map controls where each
movement falls, including across source repeats; there are no duplicate
gestures on repeats. An event goes to the first encoded frame on or after
its beat, and out-of-programme messages are counted and omitted. The
`--lease-frames` expiry and ordinary replay semantics stay unchanged.
Changing a tempo map requires re-importing the gesture with that map.

The [gallery comparison](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/#performance-score)
uses the same cue score and authored MIDI file throughout: cues alone,
original MIDI-file tempo, beat-grid alignment, and section-marker alignment.
Audio is identical in all four panels.


## Tie gestures to named sections

Use `--cue-markers` instead of either offset switch to align a saved MIDI take
to a different arrangement. Add at least two Standard MIDI **marker** events
named `FR:<cue name>`, for example `FR:Build`, `FR:Drop` and
`FR:Breakdown`. Each name must match one case-sensitive cue within the
selected source excerpt. Markers without the `FR:` prefix are ignored.
Duplicate, missing or out-of-order matches fail rather than guess.

A marker lands on the first encoded frame at or after its cue. Between markers,
the MIDI control positions stretch or compress in **beats**, following the
project's variable tempo along the way. Before the first marker and after the
last, one MIDI quarter note equals one project beat; events outside the render
are dropped. The anchors refer to the first source cycle. Tail events can
continue through a repeat, but the importer does not duplicate a gesture.
Audio and structural cues are never moved. Cue-aligned takes pin the cue file
as well as the project clock. Re-import after editing cues or the beat map.


## Start MIDI and the visual cue together

Choose `--score-cue-markers` instead of `--cue-markers` or either offset
to have `FR:` markers follow **resolved Performance Score starts**. Each
marked name must match a single authored cue within the excerpt and be used
by the score. If its visual cue is snapped forward, the attached MIDI
gesture follows. The time warp between marked positions is still measured
in musical beats. The audio, original cue file, and existing fade durations
don't move.

```shell
framerudiments-midi import-controls scene.json gesture.mid \
  --score-cue-markers --bindings cc-bindings.json --lease-frames 18 \
  --output performance-take.json
```

Replay checks the source clock, cue file and the specific visual starts in
the take. Re-import if you change a matched start; edits to fade durations
or scored values alone don't require re-import. The original
`--cue-markers` mode remains unchanged.

[Compare original versus resolved cue alignment](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/#cue-sync).


## Hold and release in beats

For imported MIDI controls, you can use `--lease-beats` instead of
`--lease-frames`. Add `--release-beats` to ease back to the running score:

```shell
framerudiments-midi import-controls scene.json gesture.mid \
  --score-cue-markers --bindings cc-bindings.json \
  --lease-beats 0.5 --release-beats 0.25 --output performance-take.json
```

The hold starts at the first encoded sample of each MIDI event. In this
example it stays at full strength for half a beat, then smoothsteps back
to the **current** cue or graph value over a quarter beat. It won't revert
to a value saved at the start of the gesture. Holds follow the project's
continuous beat grid through tempo changes and source repeats. A newer
event for the same control takes over; it does not layer an older release
underneath it. Integer controls use the graph's whole-number values.
Release weights can be evaluated at native render subframes.

Omit `--release-beats` for an immediate return after the beat-length hold.
`--lease-frames` and existing fixed-frame takes still work as before;
live capture and OSC are unchanged. Nothing retimes the audio or the cues.

[Compare abrupt and smooth returns](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/#midi-release).
