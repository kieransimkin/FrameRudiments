"""Subject-contour spectral comparison using existing matte, field and style DAG nodes."""
from ..effect_graph import EffectGraph


def subject_contour_graph(recipe,audio,bands,colours,canvas):
    d=recipe["defaults"]
    count=len(bands)
    # Radius and projection are comparison settings, not vendor shader units.
    max_width=min(64,max(1,min(canvas)*.12*float(d.get("intensity",1))/float(d["audio_max"])))
    strength=float(d.get("alpha",100))/100
    nodes=[{"id":"a","type":"source"},{"id":"source-matte","type":"source"},
           {"id":"subject","type":"matte","inputs":["a","source-matte"],"matte_channel":"luminance"}]
    controls=[]
    results=[]
    for j,band in enumerate(bands):
        # A frame-centred angular field partitions the actual matte edge.
        # No image-to-subject matching, vendor 3D projection or FFT is implied.
        lo,hi=j/count,(j+1)/count
        eps=min(.015,(hi-lo)/4)
        points=[(0,0)] if lo>0 else []
        if lo>0:
            points.extend([(lo-eps,0),(lo,1)])
        else:
            points.append((0,1))
        if hi<1:
            points.extend([(hi-eps,1),(hi,0),(1,0)])
        else:
            points.append((1,1))
        # The first low boundary can coincide with 0 only if there is one band;
        # strictly monotonic distinct stops are required by the field engine.
        palette=[{"id":f"stop-{i}","position":x,"color":"#ffffff","opacity":v}
                 for i,(x,v) in enumerate(points)]
        field=f"sector-{j}"
        halo=f"contour-{j}"
        masked=f"sector-contour-{j}"
        color=colours[round(j*(len(colours)-1)/max(1,count-1))]
        nodes.extend([
            {"id":field,"type":"procedural_field","inputs":["a"],"field_type":"angular",
             "field_output":"color","field_palette":palette,"field_scale":[min(canvas)]*2},
            {"id":halo,"type":"layer_style","inputs":["subject"],"style_type":"outline",
             "style_output":"effect","style_color":color,"style_width":0,"style_strength":0},
            {"id":masked,"type":"matte","inputs":[halo,field],"matte_channel":"alpha"},
        ])
        motion={"kind":"audio-graph","scope":"master","node":band["port"]}
        controls.extend([
            {"node":halo,"property":"style_width","motion":motion,"axis":"rms","range":[0,max_width]},
            {"node":halo,"property":"style_strength","motion":motion,"axis":"rms","range":[0,strength]},
        ])
        results.append(masked)
    nodes.append({"id":"result","type":"composite","inputs":["a",*results],"mode":"over"})
    graph={"nodes":nodes,"output":"result"}
    EffectGraph(graph)
    return {"kind":"native-matte-contour-band-visual","audio_effect_graph":audio,"effect_graph":graph,
            "effect_graph_controls":controls,"band_layout":bands,"rendered_band_count":count,
            "requested_band_count":recipe["requested_band_count"],
            "analysis":"causal Biquad RMS filter bands driving alpha contour sectors; not FFT",
            "source_requirement":"explicit luminance foreground matte, same canvas",
            "comparison_scope":"2D frame-centred contour sectors; vendor 3D, geometry and compression unverified",
            "output_parity":"unverified"}
