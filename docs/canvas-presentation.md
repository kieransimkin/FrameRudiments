# Canvas presentation and translucent layers

Native Canvas renders retain every coded frame at the selected frame rate.
When the audio loop ends between frame boundaries, version 0.4.42 shortens the
MP4 video track presentation edit to the audio duration before technical QA.
For example, 62 coded frames at 60 fps span 1.033333 seconds, while a 1.02-second
loop presents for 1.02 seconds. The last frame is held for the remaining
fraction of a frame. This does not repeat frames, resample audio, or change
compressed audio/video packets.

![Actual synthetic 60 fps test frame; no artist media](media/canvas-presentation.png)

The focused FFmpeg integration compares compressed packet hashes before and
after the edit and verifies the frame count, frame clock and container duration.
The illustration above is an actual encoded synthetic fixture frame. A separate
video demonstration adds no useful evidence for a metadata-only operation;
the existing [60 fps weather demonstration](media/weather.mp4) shows the motion
compositor that benefits from the separate opacity improvement.

Only a bounded `moov` box is loaded. Ordinary native MP4 candidates must have
one video track with one forward media edit. Unsupported or malformed metadata
fails validation before any write. Movie, video track and video edit durations
use movie timescale ticks. Audio track edits, media timescales, sample tables,
media offsets and the `mdat` payload remain intact. Any movie-timescale
quantisation is retained in `canvas_presentation` within the verification
receipt. Other track durations are respected when setting movie duration.

The format's duration semantics are documented by Apple for the
[track header duration](https://developer.apple.com/documentation/quicktime-file-format/track_header_atom/duration)
and [edit list](https://developer.apple.com/documentation/quicktime-file-format/edit_list_atom).

Alpha-only `VisualStyle` processing now uses a Pillow alpha lookup table instead
of a Python loop over every pixel. It retains the scalar path's rounding and
RGB bytes, including invisible RGB. Colour grading and opaque background
sentinels keep their existing path. Regression coverage spans every byte alpha,
several opacities, transforms, blur/glow and the sentinel/colour cases.

Colour blends over opaque backdrops also avoid redundant alpha arithmetic and
strided RGBA arrays. The float32 colour operation order remains unchanged;
all supported blend modes are checked against the general alpha-aware formula
with every source alpha and deterministic random colours across tile boundaries.
