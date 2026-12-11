"""Authored Relight the Set comparison for the music visualisation gallery."""


def relight_demo_layer(bounds, spectrum_pin, peaks, *, reactive=True, cue=None):
    """Native camera AOV scene for gallery A/B or a minimal project example."""
    names = {p["name"] for p in peaks}
    return dict(
        id="relight",
        type="sonic-visualiser",
        mode="relight-the-set",
        bounds=bounds,
        spectrum=dict(file=spectrum_pin),
        peaks=peaks,
        relight=dict(
            native=dict(),
            reactive=reactive,
            protected=[[0.39, 0.20, 0.61, 0.31]],
            lights=dict(
                near=dict(peak_lane="Vocal" if "Vocal" in names else None),
                rim=dict(peak_lane="Snare" if "Snare" in names else None),
            ),
        ),
        stage_track=(
            dict(cues={cue: dict(transition_seconds=0.45, state=dict(rim=1.6, sweep=52))}) if cue else {}
        ),
    )
