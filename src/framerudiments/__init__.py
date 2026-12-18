"""Offline frame composition on a traceable musical clock."""

__version__ = "1.12.0"

from .project import Project
from .render import render, preflight
from .compositor import Compositor
from .layer_frame_cache import LayerFrameCache
from .note_timeline import NoteTimeline
from .midi_notes import MIDINoteCapture, import_midi_notes
from .natural_materials import NaturalMaterial
from .fire_renderer import FireRenderer
from .weather_renderer import WeatherRenderer
from .hydro_weather import HydroWeatherRenderer
from .water_surface import WaterSurface
from .layer_transitions import render_layer_transition
from .transforms import affine_rgba, place_rgba, sample_rgba_tile, transform_rgba
from .cellular_automata import AUTOMATA as CELLULAR_AUTOMATA
from .fractals import (
    ESCAPE_FRACTAL_FAMILIES,
    FRACTAL_FAMILIES,
    GEOMETRIC_FRACTAL_FAMILIES,
    geometric_fractal_field,
    escape_time_field,
    julia_constant,
    julia_escape_field,
    newton_fractal_field,
    normalized_turn_radians,
)

from .orbit_traps import OrbitTrap
from .planar_maps import ADVANCED_PLANAR_FAMILIES, advanced_planar_field

from .rudiment_renderers import (
    RendererRegistry,
    RudimentRenderer,
    RudimentFrame,
    RudimentSample,
    default_renderers,
)

__all__ = [
    "Project",
    "Compositor",
    "LayerFrameCache",
    "NoteTimeline",
    "MIDINoteCapture",
    "import_midi_notes",
    "render",
    "preflight",
    "__version__",
    "RendererRegistry",
    "RudimentRenderer",
    "RudimentFrame",
    "RudimentSample",
    "default_renderers",
    "NaturalMaterial",
    "FireRenderer",
    "WeatherRenderer",
    "HydroWeatherRenderer",
    "WaterSurface",
    "render_layer_transition",
    "affine_rgba", "place_rgba", "sample_rgba_tile", "transform_rgba",
    "julia_escape_field",
    "julia_constant",
    "escape_time_field",
    "OrbitTrap",
    "ADVANCED_PLANAR_FAMILIES",
    "advanced_planar_field",
    "newton_fractal_field",
    "ESCAPE_FRACTAL_FAMILIES",
    "FRACTAL_FAMILIES",
    "GEOMETRIC_FRACTAL_FAMILIES",
    "CELLULAR_AUTOMATA",
    "geometric_fractal_field",
    "normalized_turn_radians",
]
