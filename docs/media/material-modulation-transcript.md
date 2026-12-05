# Music-driven weather and fire: demonstration description

Actual four-second synthetic FrameRudiments output at 960×540 and 60 fps,
with 240 distinct encoded frames. Playback is user-controlled.

The audio combines a 110 Hz bass tone and a higher 1800 Hz tone with half-second
pulses. Previously exported StemLab FFT/peak recordings are reused only after
their source and recording hashes match.

| Panel | FFT bass band | Peak envelope | Native DanceRudiments circle |
| --- | --- | --- | --- |
| Top left: rain | Density | Shutter/streak length | Wind |
| Top right: fog | Density | Visible intensity | Contrast |
| Bottom left: snow | Visible particle density | Particle size | Visible intensity |
| Bottom right: fire | Flame height | Glow | Warmth |

All use original source time and three-frame past smoothing. The demo uses
actual GPU rain/fog/snow and pinned-atlas fire. It includes no artist audio or
private artwork. It demonstrates artistic appearance controls, not measured
weather, combustion physics, a new beat detector or a repeated model analysis.

Flame source: the bundled CC0 University of Marburg gas-burner atlas. Its
source manifest retains the original footage rate and conversion; the completed
composition's measured 60 fps does not change that source provenance.
