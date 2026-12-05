"""Compatibility entrypoint for the shared source-clocked material bindings."""

from .hydro_weather import WATER_CONTROL_RANGES
from .material_modulation import MaterialModulations


WATER_LAYER_CONTROLS = {"drive", "progress", "opacity"}
WATER_TARGETS = set(WATER_CONTROL_RANGES) | WATER_LAYER_CONTROLS


class WaterModulations(MaterialModulations):
    def __init__(self, project, configs, context_at):
        super().__init__(project, configs, context_at, kind="water")
