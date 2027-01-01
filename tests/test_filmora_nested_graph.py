import pytest
from framerudiments.project_importers.filmora_nested import nested_timeline_graph


def clip(kind,begin,end,trim,out,target=None):
    return {"type":kind,"tlBegin":begin,"tlEnd":end,"inPoint":trim,"outPoint":out,
            **({"timelineId":target} if target is not None else {})}


def timeline(i,tracks,kind=0):
    return {"timelineId":i,"type":kind,
            "trackInfos":[{"trackType":t,"clipList":c} for t,c in tracks]}


def test_explicit_compound_occurrence_and_pairing():
    child=timeline(4,[(1,[clip(1,0,200,0,200)])])
    root=timeline(1,[(2,[clip(16,100,230,20,150,4)]),(1,[clip(6,100,230,20,150,4)])])
    other=timeline(9,[(1,[clip(1,0,50,0,50)])],kind=8)
    graph=nested_timeline_graph({"currentTimelineId":1},[root,child,other])
    assert not graph["errors"]
    assert graph["directly_reachable"]==[1,4] and graph["not_directly_reached"]==[9]
    assert graph["paired_occurrences"][0]["paired"] is True
    assert graph["edges"][0]["offset_ticks"]==80
    assert graph["edges"][0]["source_ticks"]==[20,150]


@pytest.mark.parametrize("target,end",[(3,100),(2,300),(1,100)])
def test_invalid_compound_reference(target,end):
    root=timeline(1,[(1,[clip(6,0,end,0,end,target)])])
    child=timeline(2,[(1,[clip(1,0,200,0,200)])])
    result=nested_timeline_graph({"currentTimelineId":1},[root,child])
    assert result["status"]=="blocked" and result["errors"]


def test_duplicate_timeline_identity():
    t=timeline(1,[(1,[clip(1,0,100,0,100)])])
    assert nested_timeline_graph({"currentTimelineId":1},[t,t])["status"]=="blocked"



def test_compound_graph_does_not_assert_unit_speed_from_equal_spans():
    parent=clip(6,0,100,0,100,2)
    parent["speed"]={"offset":0,"offsetEnd":.001,"reverse":True,"speedParam":"{}"}
    graph=nested_timeline_graph({"currentTimelineId":1},[
        timeline(1,[(1,[parent])]),timeline(2,[(1,[clip(1,0,200,0,200)])])])
    assert not graph["errors"]
    assert graph["edges"][0]["speed_class"]=="reverse"
