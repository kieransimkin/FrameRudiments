"""Bounded single-plate Lottie transform comparison, not a general Lottie player."""
from fractions import Fraction
from hashlib import sha256
import math

from ..effect_graph import EffectGraph
from ..io import number, parse_json
from ..keyframes import cubic_bezier_ease
from ..plane_projection import project_world_points, rotation_matrix
from .filmora_catalog_assets import _relative_file, _within, MAX_DESCRIPTOR

IDENTITIES={
    "AE Bodymovin Json Node":("Data/AE Bodymovin Json Node.conf","7D320877-91E0-4B26-8C3F-15C177DC77DF"),
    "Animated Overlay":("Data/Animated Overlay.conf","0255A708-7E4E-45FD-8D23-E57D251EE06A"),
}
JSON_FILES={"AE Bodymovin Json Node":("JsonPath","data_1.json"),"Animated Overlay":("Json Path","keyframes.json")}


def vector(value,count):
    if count==1 and type(value) in (int,float):
        value=[value]
    if not isinstance(value,list) or len(value)!=count:
        raise ValueError("Unexpected Lottie vector size")
    return [number(v,"Lottie component",minimum=-100000,maximum=100000) for v in value]


def easing(row,component,count):
    values=[]
    for key in ("o","i"):
        for axis in ("x","y"):
            v=row[key][axis]
            if isinstance(v,list) and len(v)==count:
                v=v[component]
            elif isinstance(v,list) and len(v)==1:
                v=v[0]
            values.append(Fraction(str(number(v,"Lottie ease",minimum=0 if axis=="x" else -8,
                                                   maximum=1 if axis=="x" else 8))))
    return values


def track(prop,count,frame,*,spatial=False):
    if not isinstance(prop,dict) or set(prop)-{"a","k","ix","l"} or prop.get("a") not in (0,1):
        raise ValueError("Unsupported Lottie transform property")
    if prop["a"]==0:
        return vector(prop["k"],count)
    keys=prop["k"]
    if not isinstance(keys,list) or not 1<=len(keys)<=128:
        raise ValueError("Expected bounded Lottie transform keys")
    times=[]
    starts=[]
    for i,row in enumerate(keys):
        if set(row)-{"t","s","e","i","o","h","to","ti"}:
            raise ValueError("Unsupported Lottie key")
        t=number(row["t"],"key time",minimum=-10000,maximum=100000)
        if times and t<=times[-1]:
            raise ValueError("Lottie keys must increase")
        times.append(t)
        starts.append(vector(row["s"],count))
        if "e" in row:
            vector(row["e"],count)
        if i+1<len(keys) and row.get("h",0)!=1:
            for c in range(count):
                easing(row,c,count)
            if ("to" in row)!=("ti" in row) or (("to" in row) and not spatial):
                raise ValueError("Unsupported Lottie tangent")
            if "to" in row:
                vector(row["to"],count)
                vector(row["ti"],count)
    if frame<=times[0]:
        return starts[0]
    if frame>=times[-1]:
        return starts[-1]
    i=next(i for i,t in enumerate(times[1:]) if frame<t)
    row=keys[i]
    a,b=starts[i],vector(row["e"],count) if "e" in row else starts[i+1]
    if row.get("h",0)==1:
        return a
    u=Fraction(str((frame-times[i])/(times[i+1]-times[i])))
    ts=[float(cubic_bezier_ease(u,*easing(row,c,count))) for c in range(count)]
    if spatial and "to" in row:
        # Native reference samples the authored spatial cubic, not the
        # vendor player's arc-length lookup or auto-orientation algorithm.
        t=ts[0]
        outgoing=vector(row["to"],count)
        incoming=vector(row["ti"],count)
        return [(1-t)**3*x+3*(1-t)**2*t*(x+o)+3*(1-t)*t*t*(y+n)+t**3*y
                for x,y,o,n in zip(a,b,outgoing,incoming)]
    return [x+(y-x)*t for x,y,t in zip(a,b,ts)]


def animation_data(folder,name,defaults):
    key,filename=JSON_FILES[name]
    if defaults[key]!=filename:
        raise ValueError("Unrecognized animation file selection")
    path=_relative_file(_within(folder,"Data"),filename,{".json"})
    if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
        raise ValueError("Animation descriptor exceeds bounds")
    raw=path.read_bytes()
    doc=parse_json(raw.decode("utf-8-sig"))
    three=name=="AE Bodymovin Json Node"
    if set(doc)-{"v","fr","ip","op","w","h","nm","ddd","assets","layers","markers","props"}:
        raise ValueError("Unsupported composition metadata")
    w,h=(int(number(doc[k],k,minimum=16,maximum=8192)) for k in ("w","h"))
    start,end=(number(doc[k],k,minimum=0,maximum=100000) for k in ("ip","op"))
    number(doc["fr"],"Lottie frame rate",minimum=1,maximum=240)
    if end-start<1 or len(doc["assets"])!=1 or len(doc["layers"])!=1:
        raise ValueError("Expected one bounded animation plate")
    asset,layer=doc["assets"][0],doc["layers"][0]
    if (set(layer)-{"ddd","ind","ty","nm","cl","refId","sr","ks","ao","ip","op","st","bm","w","h"}
            or layer["ty"]!=(2 if three else 0) or layer["ddd"]!=int(three)
            or layer["refId"]!=asset["id"] or layer["sr"]!=1 or layer["st"]!=0
            or layer["bm"]!=0 or layer["ip"]!=start or layer["op"]!=end or layer["ao"] not in (0,1)):
        raise ValueError("Unsupported animation layer")
    if three:
        if set(asset)-{"id","w","h","u","p","e"} or asset["e"]!=0:
            raise ValueError("Explicit external image plate required")
        size=[asset["w"],asset["h"]]
    else:
        if set(asset)-{"id","nm","fr","layers"} or asset["layers"]!=[] or defaults["Overlay"] or defaults["Overlay Mask"]:
            raise ValueError("Explicit empty-precomp and overlay/mask plates required")
        size=[layer["w"],layer["h"]]
    size=[number(v,"plate size",minimum=1,maximum=8192) for v in size]
    ks=layer["ks"]
    fields={"o":1,"p":3,"a":3,"s":3,**({"rx":1,"ry":1,"rz":1,"or":3} if three else {"r":1})}
    if set(ks)!=set(fields):
        raise ValueError("Unsupported transform tracks")
    for k,count in fields.items():
        track(ks[k],count,start,spatial=k=="p")
    recipe={"animation_sha256":sha256(raw).hexdigest(),"animation_file":filename,
            "animation_canvas":[w,h],"plate_size":size,"animation_frames":[start,end],
            "animation_fps":doc["fr"],"comparison_scope":"native-explicit-plate-animated-transform-reference",
            "unverified_components":["vendor animation clock and auto-orientation","vendor spatial arc-length and blur","vendor camera and media binding"]}
    return recipe,layer


def animation_graph(folder,name,recipe,progress,canvas,controls):
    import numpy as np
    fresh,layer=animation_data(folder,name,recipe["observed_defaults"])
    if any(recipe[k]!=v for k,v in fresh.items()):
        raise ValueError("Animation descriptor changed")
    three=name=="AE Bodymovin Json Node"
    required={"camera_fov"} if three else {"matte_channel"}
    if not isinstance(controls,dict) or set(controls)!=required:
        raise ValueError("Explicit camera_fov or matte_channel required for animation plate")
    if not three and controls["matte_channel"] not in ("alpha","luminance"):
        raise ValueError("Explicit overlay mask channel required")
    w,h=fresh["animation_canvas"]
    if canvas[0]*h!=canvas[1]*w:
        raise ValueError("Animation comparison canvas must match composition aspect")
    start,end=fresh["animation_frames"]
    frame=start+(end-1-start)*progress
    ks=layer["ks"]
    def sample(k,count):
        return track(ks[k],count,frame,spatial=k=="p")
    pos=np.array(sample("p",3))
    anchor=np.array(sample("a",3))
    scale=np.array(sample("s",3))/100
    opacity=number(sample("o",1)[0],"animated opacity",minimum=0,maximum=100)/100
    if min(abs(scale[:2]))<1e-6:
        raise ValueError("Degenerate animated plate scale")
    pw,ph=fresh["plate_size"]
    angles=[sample(k,1)[0] for k in ("rx","ry","rz")] if three else [0,0,sample("r",1)[0]]
    if three and sample("or",3)!=[0,0,0]:
        raise ValueError("Nonzero orientation track unsupported")
    vertices=(np.array([[0,0,0],[pw,0,0],[pw,ph,0],[0,ph,0]])-anchor)*scale
    vertices=vertices@rotation_matrix(angles).T+pos
    if three:
        fov=number(controls["camera_fov"],"reference camera fov",minimum=5,maximum=90)
        world_scale=40*math.tan(math.radians(fov/2))/h
        world=(vertices-[w/2,h/2,0])*[world_scale,-world_scale,-world_scale]
        corners=project_world_points(canvas,world,{"plane_fov":fov})
    else:
        corners=vertices[:,:2]/[w,h]
    nodes=[{"id":"a","type":"source"},{"id":"animation-plate","type":"source"}]
    source="animation-plate"
    if not three:
        nodes.extend([{"id":"animation-mask","type":"source"},
                      {"id":"masked","type":"matte","inputs":[source,"animation-mask"],"matte_channel":controls["matte_channel"]}])
        source="masked"
    # At the exact edge-on orientation there is no projected plate area.
    u,v=corners[1]-corners[0],corners[2]-corners[1]
    cross=u[0]*v[1]-u[1]*v[0]
    if abs(float(cross))<=1e-8:
        nodes.append({"id":"transformed","type":"opacity","inputs":[source],"opacity":0})
    else:
        nodes.append({"id":"transformed","type":"spatial_warp","inputs":[source],
                      "warp_type":"corner_pin","warp_border":"transparent",
                      **{"warp_"+name:point.tolist() for name,point in zip(
                          ("top_left","top_right","bottom_right","bottom_left"),corners)}})
    nodes.extend([{"id":"fade","type":"opacity","inputs":["transformed"],"opacity":opacity},
                  {"id":"result","type":"composite","inputs":["a","fade"],"mode":"over"}])
    graph={"nodes":nodes,"output":"result"}
    EffectGraph(graph)
    return graph
