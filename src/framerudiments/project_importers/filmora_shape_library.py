"""Installed Filmora preset and endpoint-path library, pinned and locally read."""
from hashlib import sha256
from ..effect_graph import EffectGraph
from ..io import number,parse_json
from ..path_mattes import flatten_cubic_path
from .filmora_catalog_assets import _relative_file,MAX_DESCRIPTOR

FILES={
    "preset_shape.json":("preset_shape_config",("preset_rectangle","preset_circle","preset_triangle",
                         "preset_polygon","preset_arrow","preset_line","preset_star")),
    "shape.json":("shape_config",("arrow","triangle","circle","diamond_arrow","reverse_triangle")),
}
PREFIX="/wfx_effect/desc_service/path_shape/"


def read(folder,name):
    path=_relative_file(folder,name,{".json"})
    if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
        raise ValueError("Shape descriptor exceeds bounds")
    raw=path.read_bytes()
    return parse_json(raw.decode("utf-8-sig")),sha256(raw).hexdigest()


def shape_segments(doc,preset):
    if preset:
        if set(doc) not in ({"name","closed","points"},{"name","close","points"}):
            raise ValueError("Unexpected preset path fields")
        closed=doc.get("closed",doc.get("close"))
        if type(closed) is not bool:
            raise ValueError("Explicit preset path closure required")
    else:
        if set(doc)!={"name","auto_scale","scale_ratio","min_scale","fill","points"} or doc["fill"] is not True or doc["auto_scale"] is not True:
            raise ValueError("Unexpected endpoint shape fields")
        number(doc["scale_ratio"],"scale_ratio",minimum=.001,maximum=100)
        number(doc["min_scale"],"min_scale",minimum=.001,maximum=100)
        closed=True
    points=doc["points"]
    if not isinstance(points,list) or not 2<=len(points)<=64:
        raise ValueError("Expected bounded shape points")
    def point(v):
        if not isinstance(v,list) or len(v)!=2:
            raise ValueError("Shape point must be a pair")
        return [number(x,"path coordinate",minimum=0 if preset else -10000,maximum=1 if preset else 10000) for x in v]
    vertices=[]
    for row in points:
        if set(row) not in ({"pos"},{"pos","right","left"}):
            raise ValueError("Expected shape position and optional paired handles")
        vertices.append({k:point(v) for k,v in row.items()})
    if closed and vertices[0]["pos"]!=vertices[-1]["pos"]:
        vertices.append(vertices[0])
    # Preset handles are attached to each vertex. Endpoint glyph curves store
    # both controls on the arriving row (observed installed circle format).
    segments=[]
    for a,b in zip(vertices,vertices[1:]):
        c1,c2=(a.get("right"),b.get("left")) if preset else (b.get("right"),b.get("left"))
        if (c1 is None)!=(c2 is None):
            raise ValueError("Incomplete cubic pair")
        segments.append([a["pos"],c1,c2,b["pos"]])
    if not preset:
        coords=[p for seg in segments for p in seg if p is not None]
        lo=[min(p[i] for p in coords) for i in range(2)]
        hi=[max(p[i] for p in coords) for i in range(2)]
        if any(b-a<=0 for a,b in zip(lo,hi)):
            raise ValueError("Degenerate endpoint bounds")
        segments=[[[ (v-lo[i])/(hi[i]-lo[i]) for i,v in enumerate(p)] if p is not None else None for p in seg] for seg in segments]
    return segments,closed


def inspect_shape_library(folder):
    try:
        assets={}
        manifests={}
        for filename,(key,names) in FILES.items():
            doc,digest=read(folder,filename)
            if set(doc)!={key} or doc[key]!=[PREFIX+n+".json" for n in names]:
                return None
            manifests[filename]=digest
            for name in names:
                doc,digest=read(folder,name+".json")
                segments,closed=shape_segments(doc,name.startswith("preset_"))
                flatten_cubic_path(segments,closed)
                assets[name]={"sha256":digest,"closed":closed,"shape_name":doc["name"]}
        return {"kind":"installed-service-graph","identity":"path-shape-library","manifest_sha256":manifests,
                "shapes":assets,"comparison_scope":"native-pinned-shape-path-library","input_scope":"explicit-shape-bounds-and-stroke"}
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError):
        return None


def shape_library_graph(folder,recipe,canvas,controls):
    if inspect_shape_library(folder)!=recipe:
        raise ValueError("Installed shape library changed")
    if not isinstance(canvas,(list,tuple)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Shape library needs bounded canvas")
    if not isinstance(controls,dict) or not {"shape","bounds"}<=controls.keys() or set(controls)-{"shape","bounds","stroke_width"}:
        raise ValueError("Explicit installed shape and normalized bounds required")
    shape=controls["shape"]
    if not isinstance(shape,str) or shape not in recipe["shapes"]:
        raise ValueError("Unknown installed shape")
    bounds=controls["bounds"]
    if not isinstance(bounds,list) or len(bounds)!=4:
        raise ValueError("Shape bounds need x, y, width, height")
    x,y,w,h=[number(v,"shape bound",minimum=0,maximum=1) for v in bounds]
    if w<=0 or h<=0 or x+w>1 or y+h>1:
        raise ValueError("Shape bounds must fit normalized canvas")
    doc,digest=read(folder,shape+".json")
    if digest!=recipe["shapes"][shape]["sha256"]:
        raise ValueError("Installed shape changed")
    segments,closed=shape_segments(doc,shape.startswith("preset_"))
    segments=[[[x+p[0]*w,y+p[1]*h] if p is not None else None for p in seg] for seg in segments]
    spec=flatten_cubic_path(segments,closed)
    stroke=controls.get("stroke_width")
    if not closed and stroke is None:
        raise ValueError("Open shape requires explicit stroke_width")
    node={"id":"shape","type":"optical","inputs":["plate"],"optic_amount":1,"optic_path_spec":spec}
    if stroke is None:
        node["optic"]="path_fill_polygon"
    else:
        node.update(optic="path_trim_stroke",optic_path_stroke_width=number(stroke,"stroke_width",minimum=.5,maximum=128))
    graph={"nodes":[{"id":"a","type":"source"},{"id":"plate","type":"procedural_field","inputs":["a"],
                        "field_type":"constant","field_value":1,"field_alpha_source":"opaque"},node],"output":"shape"}
    EffectGraph(graph)
    return graph
