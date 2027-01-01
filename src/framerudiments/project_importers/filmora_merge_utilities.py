"""Explicit native channel and nearest-grid comparisons; no undocumented vendor enum mapping."""
from ..effect_graph import EffectGraph


def merge_utility_graph(name,canvas,controls):
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Native merge comparison needs bounded canvas")
    if not isinstance(controls,dict):
        raise ValueError("Explicit native merge controls required")
    if name=="channelControl":
        if set(controls)!={"channel","output"}:
            raise ValueError("Explicit named channel and output required; vendor channel index unverified")
        native={"raster_type":"channel_extract","channel_select":controls["channel"],"channel_output":controls["output"]}
    elif name=="imageResizeNearest":
        if set(controls)!={"grid_width","grid_height"}:
            raise ValueError("Explicit nearest-grid dimensions required; vendor resize selector unverified")
        native={"raster_type":"nearest_grid","nearest_grid_size":[controls["grid_width"],controls["grid_height"]]}
    else:
        raise ValueError("Unknown merge utility")
    graph={"nodes":[{"id":"a","type":"source"},{"id":"effect","type":"raster_effect","inputs":["a"],**native}],"output":"effect"}
    EffectGraph(graph)
    return graph
