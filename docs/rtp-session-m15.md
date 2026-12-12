# M15.5 — Restartable RTP/TCP capture sessions

Use `capture-session` when one [finite capture](rtp-tcp-m15.md) isn't enough.
Each segment uses one fresh H.264 RTP/TCP connection to the same explicitly
consented host and port. The sender must accept a new connection and provide
codec configuration and a decodable keyframe each time.

```sh
# Capture just the first of four segments for now.
framerudiments-gstreamer capture-session --output ./session \
  --allow-network --rtp-host 192.168.1.42 --rtp-port 5600 \
  --width 640 --height 360 --frames-per-segment 90 --segments 4 \
  --max-new-segments 1 --timeout 15

# Inspect the committed prefix without GStreamer or a network connection.
framerudiments-gstreamer inspect-session ./session

# Resume with the same endpoint, dimensions, FPS and fixed session extent.
framerudiments-gstreamer capture-session --output ./session \
  --allow-network --rtp-host 192.168.1.42 --rtp-port 5600 \
  --width 640 --height 360 --frames-per-segment 90 --segments 4 \
  --timeout 15 --retries 1
```

If a segment fails, earlier segments remain intact. Resume rechecks their
ledger pins, frame pins, and timestamp order before connecting. It starts at
the first missing segment; rerunning a complete session only verifies it.
`session.json` defines the fixed capture settings and records a hash of the
endpoint, not its address in plaintext. That hash prevents accidental mixing;
it does not hide a guessable address or authenticate the sender. Inspect and
capture take the same exclusive lease, so do not run them concurrently.

Each `segment-NNNN/` contains the normal `index.json`, pinned RGB PNGs, and a
`commit.json` binding the ledger to the exact session descriptor and ordinal.
The directory becomes visible only after its full segment is verified. These
local pins detect mismatches, not deliberate edits by someone who can replace
both the media and its receipts. Use a trusted local filesystem and avoid
editing a session in place. Interrupted staging is never considered a segment;
a hard-killed process can leave a `.fr-m15-session-stage-*` directory beside
the session. Remove such staging manually only after confirming that its owner
has stopped. No stage is automatically adopted or deleted on restart.

The cap is 64 segments, up to 256 frames per segment, with separate 1 GiB
limits for planned RGB bytes and committed PNG bytes. Staging for the current
segment needs additional disk space. Each attempt keeps the finite receiver's
1–120 second timeout and up to two opt-in retries. There is no daemon or
background recording between segments.

**Each segment has its own receiver PTS.** A capture ordinal says where a PNG
sits in the sequence, not when it played. Even adjacent segments can restart
at the same PTS. There is no continuous recording guarantee, cross-connection
timebase, audio muxing, or change to the project format or source clock.
For a longer span on **one** connection, use [bounded RTP/TCP recording](rtp-recording-m15.md).
That command cannot resume a partial take.

The GStreamer CI fixture cuts the second connection short, starts a separate
CLI process, and checks that the first segment stays byte-identical and the
replacement's PTS follow its own RTP ticks. The fixture uses generated media
over IPv4 loopback; it does not qualify a physical LAN or camera. No additional
DanceFlow adapter is needed: this step reuses FrameRudiments' capture, pin and
lease mechanisms and does not analyse or author media.