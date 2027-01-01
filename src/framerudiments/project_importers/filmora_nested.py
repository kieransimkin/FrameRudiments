"""Bounded direct compound-sequence dependency and occurrence audit."""

from collections import Counter, defaultdict
from .filmora_metadata import speed_kind

MAX_NODES=256
MAX_EDGES=4096


def nested_timeline_graph(document,timelines):
    """Discover explicit type-6 visual / type-16 audio references only.

    Non-explicit template/title relationships are not inferred from absence
    of edges, and no clip is flattened or marked parity-qualified here.
    """
    errors=[]
    nodes={}
    if not isinstance(timelines,list) or not 1<=len(timelines)<=MAX_NODES:
        return {"status":"blocked","errors":["Invalid timeline inventory"]}
    for timeline in timelines:
        ident=timeline.get("timelineId")
        if type(ident) is not int or ident<0 or ident in nodes:
            errors.append("Duplicate or invalid timeline identity")
            continue
        tracks=timeline.get("trackInfos",[])
        clips=[c for track in tracks for c in track.get("clipList",[])]
        ends=[c.get("tlEnd") for c in clips]
        if any(type(end) is not int or end<0 for end in ends):
            errors.append("Invalid nested timeline clip extent")
        nodes[ident]={"id":ident,"type":timeline.get("type"),"clip_count":len(clips),
                      "observed_extent_ticks":max([x for x in ends if type(x) is int and x>=0],default=0)}
    root=document.get("currentTimelineId")
    if root is None and len(timelines)==1:
        root=timelines[0].get("timelineId")
    if type(root) is not int or root not in nodes:
        errors.append("Missing or ambiguous root timeline identity")
    edges=[]
    graph=defaultdict(set)
    pairs=Counter()
    for timeline in timelines:
        parent=timeline.get("timelineId")
        if type(parent) is not int or parent not in nodes:
            continue
        for i,track in enumerate(timeline.get("trackInfos",[])):
            for j,c in enumerate(track.get("clipList",[])):
                kind=c.get("type")
                target=c.get("timelineId")
                if target is None and kind not in (6,16):
                    continue
                if (kind,track.get("trackType")) not in ((6,1),(16,2)) or type(target) is not int or target not in nodes:
                    errors.append("Unknown or dangling compound sequence reference")
                    continue
                times=[c.get(k) for k in ("tlBegin","tlEnd","inPoint","outPoint")]
                if any(type(v) is not int or v<0 for v in times):
                    errors.append("Invalid compound sequence interval")
                    continue
                a,b,x,y=times
                if a>=b or x>=y or b-a!=y-x or y>nodes[target]["observed_extent_ticks"]:
                    errors.append("Compound source interval exceeds observed extent or has unequal raw spans")
                    continue
                if len(edges)>=MAX_EDGES:
                    errors.append("Compound reference count exceeds bound")
                    break
                role="visual" if kind==6 else "audio"
                edge={"parent":parent,"child":target,"track_index":i,"clip_index":j,"role":role,
                      "timeline_ticks":[a,b],"source_ticks":[x,y],"offset_ticks":a-x,
                      "speed_class":speed_kind(c)}
                edges.append(edge)
                pairs[(parent,target,a,b,x,y,role)]+=1
                graph[parent].add(target)
    state={}
    def visit(n):
        if state.get(n)==1:
            errors.append("Compound timeline cycle")
            return
        if state.get(n)==2:
            return
        state[n]=1
        for child in sorted(graph[n]):
            visit(child)
        state[n]=2
    for n in nodes:
        visit(n)
    direct=set()
    def reach(n):
        if n in direct:
            return
        direct.add(n)
        for child in graph[n]:
            reach(child)
    if type(root) is int and root in nodes:
        reach(root)
    paired=[]
    for k in sorted({k[:-1] for k in pairs}):
        v,a=pairs[k+("visual",)],pairs[k+("audio",)]
        paired.append({"parent":k[0],"child":k[1],"timeline_ticks":list(k[2:4]),"source_ticks":list(k[4:6]),
                       "visual_occurrences":v,"audio_occurrences":a,"paired":v==a==1})
    return {"status":"blocked" if errors else "explicit-dependency-inventory-editor-parity-unverified",
            "root":root,"nodes":list(nodes.values()),"edges":edges,"paired_occurrences":paired,
            "directly_reachable":sorted(direct),"not_directly_reached":sorted(set(nodes)-direct),
            "errors":sorted(set(errors)),
            "scope":"Explicit compound links only; title/template references and nested render/audio parity not established"}
