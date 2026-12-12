# M15.5 — Record a longer span on one RTP/TCP connection

`record-rtp` uses the same explicitly consented [H.264 RTP/TCP source](rtp-tcp-m15.md)
as `capture-live`, but keeps up to **2,048 decoded frames** on one GStreamer
receiver clock. Unlike [restartable sessions](rtp-session-m15.md), it opens
one connection, never retries, and publishes nothing if that connection ends
before the requested frame count.

```sh
framerudiments-gstreamer record-rtp --output ./recording \
  --allow-network --rtp-host 192.168.1.42 --rtp-port 5600 \
  --width 640 --height 360 --frames 600 --timeout 45
```

Use a trusted sender on a network you control. The source must provide RFC
4571-framed H.264 RTP with payload type 96, a 90 kHz RTP clock, and in-band
codec configuration. The receiver requires another buffer after the last
retained frame to stop itself, unless the sender closes cleanly after the
requested count. Use `inspect-ingest` to check native plugin availability.

The new output directory contains RGB PNGs and a SHA-256 ledger with their
strictly increasing receiver PTS in nanoseconds. `--timeout` is 1–600 seconds;
both planned RGB and verified PNG bytes are bounded by the existing 512 MiB
limits, so resolution can lower the admissible frame count. A leaky queue
can drop pictures under pressure; the receiver never fills gaps or treats
the frame index as a timestamp. This is not lossless network acquisition,
unbounded recording, audio capture, or a continuous timebase across separate
runs. It does not modify project or audio clocks. No additional DanceFlow
tool is needed for this capture-only workflow.

The native CI fixture requests 270 frames (beyond the original 256-frame
cap), verifies every frame pin and the PTS against independently parsed RTP
ticks, then confirms that a deliberately incomplete recording leaves no output.
Loopback qualification does not verify physical LAN or camera performance.