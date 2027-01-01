# Audio graph subject-contour visualisation

Six installed Filmora subject or mask audio visualisation descriptors now
produce native comparison plans. Supply the foreground mask as a same-canvas
luminance matte (for example, from the existing subject-segmentation pipeline).
The effect DAG applies the matte to the source, derives exterior outline
geometry from its alpha, and partitions the outline into frame-centred angular
sectors using native procedural fields and mattes. The programme signal remains
unchanged; bounded independent Biquad filter branches are measured through
native audio graph RMS ports. These ports control the corresponding sector's
width and strength through ordinary effect-graph control bindings. Silence
leaves the original image unchanged. Changing the matte changes the outline.

These are explicitly 2D comparisons, not vendor 3D projection, exact geometry,
FFT, compression or shader parity. Up to eight real band measurements are
used to bound graph work; preserve the descriptor's requested count where
present, and label the eight-slot default when the descriptor does not expose
a count. The contour can be supplied frame-by-frame; no additional segmentation
or rendering engine is needed. A caller may replace each ordinary control's
audio-graph driver with a native DanceRudiments motion or a peak envelope
without changing the visual DAG. The same graph is usable with any foreground
matte, not only a person.
