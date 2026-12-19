"""Source-derived ControlNet selections shared by AI effects and zooms.

Catalogue checks are lazy and do not load inference libraries or model weights.
Prepared depth, pose and other semantic maps need a separate image-input contract;
the existing graph mask inputs retain their original meaning.
"""

from .io import fields


SELECTION_FIELDS = {
    "model", "scale", "start", "end", "preprocessor", "canny_low", "canny_high",
}
REQUIRES_UPDATE = (
    "Source-guided refinement requires RasterMoves 0.9.1 or later with "
    "RefineOptions.controlnets; upgrade RasterMoves in this runtime"
)


def source_controlnets(refinement):
    """Validate saved selections and return canonical, independent JSON objects."""
    values = (refinement.get("options") or {}).get("controlnets", ())
    if not isinstance(values, (list, tuple)):
        raise ValueError("RasterMoves controlnets must be an ordered list of selections")
    for value in values:
        fields(value, SELECTION_FIELDS, "RasterMoves ControlNet selection")
    if not values:
        # Old projects, including an explicit empty list, need no new runtime.
        return ()
    try:
        from rastermoves.conditioning import CONTROLNETS, ControlNetSelection
        from rastermoves.errors import UpscaleError
        from rastermoves.refinement.specs import BUILTINS, RefineOptions
    except ImportError as exc:
        raise ValueError(REQUIRES_UPDATE) from exc
    if "controlnets" not in getattr(RefineOptions, "__dataclass_fields__", {}):
        raise ValueError(REQUIRES_UPDATE)
    refiner = refinement.get("refiner")
    if not isinstance(refiner, str) or refiner not in BUILTINS:
        raise ValueError("Source-guided ControlNets require the sd15-tile or sdxl-tile refiner")
    selections = []
    for value in values:
        try:
            selection = ControlNetSelection(**value).validate(BUILTINS[refiner].family)
        except (TypeError, UpscaleError) as exc:
            raise ValueError(f"RasterMoves ControlNet selection: {exc}") from exc
        condition = CONTROLNETS[selection.model].condition
        if not (condition == "tile" and selection.preprocessor == "none"
                or selection.preprocessor == "canny"):
            raise ValueError(
                "AI zoom and AI detail derive controls from the current image: choose a Tile model "
                "with preprocessor=none or a compatible model with preprocessor=canny; "
                "prepared depth, pose and other maps need an explicit control image"
            )
        selections.append(selection.to_dict())
    return tuple(selections)


def normalize_source_controlnets(refinement):
    """Normalize an owned refinement copy, retaining the legacy empty-list path."""
    options = refinement.get("options", {})
    if "controlnets" in options:
        selections = source_controlnets(refinement)
        if selections:
            options["controlnets"] = list(selections)
        else:
            options.pop("controlnets")
    return refinement
