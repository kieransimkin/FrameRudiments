# Show Effects Pack

Twelve procedural looks in three families, plus [Depth Echo](depth-echo.md) for
depth-based temporal regions. Compare them in the
[Show Effects gallery](https://kieransimkin.github.io/FrameRudiments/show-effects/).

| Family | Mode | What moves |
| --- | --- | --- |
| Optics | `moire-gate` | Overlapping apertures slide through a moving interference grille. |
| Optics | `diffraction-fan` | Slit-like rays spread into coloured fans. |
| Optics | `polarisation-weave` | Crossed grids uncover alternating coloured threads. |
| Optics | `mirror-choir` | Reflective wedges repeat around a faceted centre. |
| Matter | `foil-fold` | Alternating bright and dark faces make a foil surface fold. |
| Matter | `ferrofluid-bloom` | Bass and onsets pull coloured spikes out of glossy contours. |
| Matter | `crystal-faults` | Prismatic clusters split along emerging fractures. |
| Matter | `woven-metal` | Alternating over-under cords buckle and shine. |
| Kinetic | `orbit-engraver` | Indexed needles draw layered curved engravings. |
| Kinetic | `afterimage-tiles` | Cells reconstruct their own earlier procedural poses. |
| Kinetic | `glass-chimes` | Frequency groups flex hanging panes at distinct rates. |
| Kinetic | `kinetic-zippers` | Interlocking teeth travel and open along the long display axis. |
| Temporal | [Depth Echo](depth-echo.md) | Near geometry can stay live while middle depth trails and background holds. |

The three generator families use existing `sonic-visualiser` layers. Optics
requires the optional NumPy dependency (`pip install 'framerudiments[materials]'`);
matter and kinetic art use Pillow. The repeatable output is drawn from the
authored clock, saved signal and stable seed. Afterimage Tiles reconstructs
earlier poses; it does not feed previous compositor frames back into the layer.
Glass Chimes uses frequency groups, not inferred MIDI notes.

For image treatments that sample the artwork beneath them and time their
payoff to music, see [Artwork impacts on the music](impact-effects.md).

## Configuration

```json
{
  "id": "foil",
  "type": "sonic-visualiser",
  "mode": "foil-fold",
  "bounds": [0, 0, 1920, 1080],
  "spectrum": {"file": {"path": "stemlab.json", "sha256": "<sha256>"}},
  "peaks": [{
    "name": "Snare",
    "file": {"path": "stemlab.json", "sha256": "<sha256>"},
    "axis": "snare_peak",
    "threshold": 0.55
  }],
  "show_effect": {
    "amount": 0.8,
    "speed": 0.48,
    "density": 0.62,
    "phase": 0,
    "beat_clock": "source",
    "peak_lanes": ["Snare"],
    "band_gains": [1, 0.8, 0.4],
    "modulations": [{
      "target": "style.phase",
      "motion": {"kind": "named", "pattern": "circle", "repeat_clock": "source"},
      "axis": "x",
      "range": [0, 1],
      "combine": "set"
    }]
  },
  "stage_track": {
    "cues": {"Drop": {"transition_beats": 0.5, "state": {"density": 0.8}}}
  }
}
```

The four named controls are normalized 0–1 and change the artwork's intensity,
motion, density and phase. Static controls set the baseline, cue states
interpolate, and native modulations apply last. Set `beat_clock` to `source` to
repeat the same phase each cycle, or `continuous` (default) to carry phase
across cycles. `reactive: false` bypasses built-in spectrum and peak response;
it does not turn off authored cues, beat motion or explicitly attached drivers.
Use aligned [StemLab FFT and peak recordings](sonic-visualisers.md) for real
song inputs. A peak lane can refer to a separately pinned stem; the gallery
uses filtered master bands and an estimated grid, not isolated stems.

The gallery compares 60 fps native widescreen and portrait layouts against the
same excerpt. It verifies backward and cold seeking, each generator's
audio-on/off pixel difference and an unchanged common decoded soundtrack.
