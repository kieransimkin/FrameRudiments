import json

from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.hue_curves import HueCurves
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS
from framerudiments.project_importers.filmora_catalog_curves import IDENTITIES
from framerudiments.project_importers.filmora_huecurve import _curve

OBSERVED = {'cc_hue2hue': [{'NAME': 'xLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 360}, {'NAME': 'xUBound', 'TYPE': 'float', 'DEFAULT': 360, 'MIN': 0, 'MAX': 360}, {'NAME': 'xStep', 'TYPE': 'float', 'DEFAULT': 1, 'MIN': 1, 'MAX': 360}, {'NAME': 'yLBound', 'TYPE': 'float', 'DEFAULT': -180, 'MIN': -180, 'MAX': 180}, {'NAME': 'yUBound', 'TYPE': 'float', 'DEFAULT': 180, 'MIN': -180, 'MAX': 180}, {'NAME': 'yStep', 'TYPE': 'float', 'DEFAULT': 1, 'MIN': 1, 'MAX': 360}], 'cc_hue2lum': [{'NAME': 'xLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 360}, {'NAME': 'xUBound', 'TYPE': 'float', 'DEFAULT': 360, 'MIN': 0, 'MAX': 360}, {'NAME': 'xStep', 'TYPE': 'float', 'DEFAULT': 1, 'MIN': 1, 'MAX': 360}, {'NAME': 'yLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 2}, {'NAME': 'yUBound', 'TYPE': 'float', 'DEFAULT': 2, 'MIN': 0, 'MAX': 2}, {'NAME': 'yStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 2}], 'cc_hue2sat': [{'NAME': 'xLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 360}, {'NAME': 'xUBound', 'TYPE': 'float', 'DEFAULT': 360, 'MIN': 0, 'MAX': 360}, {'NAME': 'xStep', 'TYPE': 'float', 'DEFAULT': 1, 'MIN': 1, 'MAX': 360}, {'NAME': 'yLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 2}, {'NAME': 'yUBound', 'TYPE': 'float', 'DEFAULT': 2, 'MIN': 0, 'MAX': 2}, {'NAME': 'yStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 2}], 'cc_lum2sat': [{'NAME': 'xLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 1}, {'NAME': 'xUBound', 'TYPE': 'float', 'DEFAULT': 1, 'MIN': 0, 'MAX': 1}, {'NAME': 'xStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 1}, {'NAME': 'yLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 2}, {'NAME': 'yUBound', 'TYPE': 'float', 'DEFAULT': 2, 'MIN': 0, 'MAX': 2}, {'NAME': 'yStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 2}], 'cc_sat2lum': [{'NAME': 'xLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 0.5}, {'NAME': 'xUBound', 'TYPE': 'float', 'DEFAULT': 0.5, 'MIN': 0, 'MAX': 0.5}, {'NAME': 'xStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 0.5}, {'NAME': 'yLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 2}, {'NAME': 'yUBound', 'TYPE': 'float', 'DEFAULT': 2, 'MIN': 0, 'MAX': 2}, {'NAME': 'yStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 2}], 'cc_sat2sat': [{'NAME': 'xLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 0.5}, {'NAME': 'xUBound', 'TYPE': 'float', 'DEFAULT': 0.5, 'MIN': 0, 'MAX': 0.5}, {'NAME': 'xStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 0.5}, {'NAME': 'yLBound', 'TYPE': 'float', 'DEFAULT': 0, 'MIN': 0, 'MAX': 2}, {'NAME': 'yUBound', 'TYPE': 'float', 'DEFAULT': 2, 'MIN': 0, 'MAX': 2}, {'NAME': 'yStep', 'TYPE': 'float', 'DEFAULT': 0.1, 'MIN': 0.1, 'MAX': 2}]}


def native_constant(value):
    return {"offset":"0","curve":{"knots":[["0",value],["1",value]],
            "first_controls":[["1/3",value]],"second_controls":[["2/3",value]]}}


def wfp_record(channel):
    hue=channel.startswith("hue_")
    span=360 if hue else 1 if channel.startswith("lum_") else .5
    lo,hi=(-180,180) if channel=="hue_hue" else (0,2)
    value=60 if channel=="hue_hue" else .5
    end=span/2 if hue else span
    return json.dumps({"curveType":1,"xLBound":0,"xUBound":span,"xStep":1,"yLBound":lo,"yUBound":hi,"yStep":1,
        "selectedPointIdx":-1,"points":[{"pos":0,"val":value},{"pos":end,"val":value}],
        "leftCtrlPoints":[{"pos":-end/2,"val":value},{"pos":end/2,"val":value}],
        "rightCtrlPoints":[{"pos":end/2,"val":value},{"pos":end+end/2,"val":value}]})+"\0"


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_installed_curve_scope(tmp_path,name):
    filename,guid,channel=IDENTITIES[name]
    path=tmp_path/BUILTIN_GROUPS["colour-curve"]/name/filename
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID":guid,"NAME":name,"PARAMS":OBSERVED[name]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-curve-descriptor"
    assert row["curve_recipe"]["channel"]==channel
    assert row["curve_recipe"]["authored_curve_present"] is False
    assert report["native_coverage"]["colour-curve"]["requires-local-curve-descriptor"]==1
    parent=next(r for r in report["entries"] if r["name"]=="CurveColor")
    assert parent["native_status"]=="inventory-container"
    with pytest.raises(ValueError,match="Explicit authored"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
    a=Image.new("RGBA",(64,32),(255,0,0,180))
    neutral=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls={"neutral":True}))
    with neutral.render({"a":a}) as out:
        assert out.tobytes()==a.tobytes()
    entry=native_constant("2/3" if channel=="hue_hue" else "1/4")
    record=wfp_record(channel)
    for controls,expected in (({"native_curve":entry},entry),({"curve_record":record},_curve(channel,record))):
        graph=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls))
        with graph.render({"a":a}) as out,HueCurves({"channels":{channel:expected}}).apply(a) as result:
            assert out.tobytes()==result.tobytes() and out.tobytes()!=a.tobytes()
            assert out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls={"neutral":True})
