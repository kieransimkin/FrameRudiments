"""Water targets for the existing source-clocked DanceRudiments modulators."""
from pathlib import Path

from .hydro_weather import WATER_CONTROL_RANGES, validate_water_controls
from .io import fields, number, sha256
from .modulation import MAX_MODULATORS, RudimentModulations


WATER_LAYER_CONTROLS = {"drive", "progress", "opacity"}
WATER_TARGETS = set(WATER_CONTROL_RANGES) | WATER_LAYER_CONTROLS


class WaterModulations:
    def __init__(self, project, configs, context_at):
        if not isinstance(configs, list) or len(configs) > MAX_MODULATORS:
            raise ValueError("Water modulations must be a list with <=32 entries")
        # Reject structural/unknown targets before opening any recording or GPU.
        for row in configs:
            target = row.get("target") if isinstance(row, dict) else None
            if not isinstance(target, str) or target not in {"style." + key for key in WATER_TARGETS}:
                raise ValueError("Unknown or non-continuous water modulation target: " + str(target))
        self.native = RudimentModulations(project, configs, context_at)
        self.files, self.evidence = self.native.files, self.native.evidence
        project.ref({"path": str(Path(__file__).resolve()), "sha256": sha256(__file__)})

    def apply(self, context, base):
        fields(base, WATER_TARGETS, "water modulation base")
        values, _, report = self.native.apply(context, base, {})
        controls = validate_water_controls({key: value for key, value in values.items()
                                            if key in WATER_CONTROL_RANGES})
        controls.update({key: number(values[key], "water " + key, minimum=0, maximum=1)
                         for key in WATER_LAYER_CONTROLS})
        return controls, report
