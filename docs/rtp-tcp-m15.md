# M15.5 — finite H.264 RTP/TCP capture

**Status:** development increment. This is a receiver for one explicitly
consented stream, not a network service or a new project input type.

```sh
framerudiments-gstreamer inspect-ingest
framerudiments-gstreamer capture-live --source rtp-tcp \
  --allow-network --rtp-host 192.168.1.42 --rtp-port 5600 \
  --width 1280 --height 720 --fps 30 --frames 90 --timeout 15 --retries 1 \
  --output ./capture
```

Specify the sender's actual dimensions. The receiver accepts `127.0.0.1` or a
literal RFC 1918 IPv4 address (10/8, 172.16/12, 192.168/16), and one explicit
TCP port (1–65535). Use only a trusted sender on a network you control: private
addressing is not authentication, and the stream is neither encrypted nor
sandboxed. No DNS names, credentials, discovery, listeners, multicast or remote
RTSP are enabled. No project load, render or capability probe connects.

The sender must provide one [RFC 4571](https://www.rfc-editor.org/rfc/rfc4571)
length-framed H.264 RTP stream (payload type 96, 90 kHz clock), with in-band
codec configuration and decodable keyframes. This is not RTSP, RTP over UDP,
RTCP, an MPEG transport stream, or an arbitrary TCP byte stream.
`inspect-ingest` reports the optional `rtp_tcp` elements separately; plugin
presence does not qualify any sender, platform or network. FrameRudiments
neither installs nor redistributes those native plugins.

The [GStreamer receiver](https://gstreamer.freedesktop.org/documentation/rtp/rtpstreamdepay.html)
uses a 120 ms RTP jitter window and a four-buffer leaky decoded queue. The
ledger stores the actual strictly increasing receiver PTS in nanoseconds, not
wall-clock or source-audio time. `--fps` is nominal metadata; the receiver
does not change cadence, fill drops, resample audio, or establish A/V sync.
Width/height are checked without resizing. The output is a finite set of pinned
RGB PNGs plus `index.json`, not a CFR manifest. Successful receipts indicate
the protocol but omit the private endpoint; native errors may mention it.

The existing live frame/size caps, 1–120 second per-attempt timeout, and at most
two retries apply. A short or failed attempt is discarded in full. Only the
complete final attempt is published; its PTS are not spliced to earlier data.
Use [restartable capture sessions](rtp-session-m15.md) to retain multiple
completed captures from the same endpoint across program exits.

## Qualification

The native [GStreamer workflow](../.github/workflows/gstreamer-m15.yml) sends
generated H.264 over a real owned loopback socket. It forces a short first
connection, checks that no partial pixels enter the retry, and compares the
delivered receiver PTS deltas to independently parsed RTP clock ticks. The
fixture intentionally declares a different nominal capture FPS to catch
accidental retiming. The receipt and hashed RGB output are CI artifacts, not
proof of a physical LAN, camera, lossy-link performance or perceptual approval.

The adapter uses FrameRudiments' existing GStreamer capture and ledger path;
no StemLab analysis, DanceRudiments movement, timeline authoring, asset or
publishing component is needed to receive and verify this synthetic stream.