# Release Visuals Show Pack

[Compare all four looks on GitHub Pages](https://kieransimkin.github.io/FrameRudiments/release-visuals/).
Each comparison has one soundtrack and four synchronised panels. Both the widescreen
and the portrait panels come from native renders, not crops. The individual demos
remain available from the comparison page.

| Clip time | What to look for |
| --- | --- |
| 1.00 s | [Pressure Emblem](pressure-emblem.md) and [Infinity Shutters](infinity-shutters.md) start the build. |
| 2.35 s | The Infinity Shutters tunnel holds. |
| 3.50 s | The tunnel resumes, the emblem opens up, and [Club Lens](club-lens.md) changes the lighting around its protected subject. |
| 4.50 s | [Circuit Atlas](circuit-atlas.md) redirects new pulses without interrupting pulses already in flight. |

The source is seconds 17 through 24 of StemLab's pinned *Star Lights Glow
(Mystery Liquid Kick)* demo by Bass Ben & Friends. The four cues in the table are
authored for the showcase. The beat grid is estimated, and transient signals are
band-filtered master peaks, not isolated instrument stems.

To reproduce the Pages comparison, generate the four individual gallery outputs
using the corresponding commands in the
[gallery workflow](../.github/workflows/visualisation-gallery.yml), then run:

```sh
python integration/qualify_release_visuals.py --site _site --output _site/release-visuals
```

The output destination must be new. The composer reuses the eight CI videos;
it does not re-run StemLab or the four visualisers. It checks input hashes,
source and analysis provenance, every frame timestamp, and the decoded stereo
soundtrack before generating the comparison. It verifies those clocks and the
unchanged soundtrack again on both outputs, and writes a JSON receipt.
