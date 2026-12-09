"""A checked pass graph reuses only nonoverlapping, write-before-read textures."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments import sonic_isf
from framerudiments.isf_metadata import _metadata, shader_inputs
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, footage, scene

fixture = shared
PASS_ROWS = [{"TARGET":"first"}, {"TARGET":"second"}, {"TARGET":"third"}, {}]
MAIN = """void main() {
    if (PASSINDEX == 0) {gl_FragColor=vec4(.2);}
    else if (PASSINDEX == 1) {gl_FragColor=IMG_THIS_NORM_PIXEL(first);}
    else if (PASSINDEX == 2) {gl_FragColor=IMG_THIS_NORM_PIXEL(second);}
    else {gl_FragColor=IMG_THIS_NORM_PIXEL(third);}
}"""


def checked(source=MAIN, rows=PASS_ROWS, size=(1920,1080)):
    raw = ("/*" + json.dumps({"ISFVSN":"2","PASSES":rows})+"*/"+source).encode()
    meta = _metadata(raw)
    targets = [row["target"] for row in meta["pass_plan"] if "target" in row]
    _, report = sonic_isf.compile_fragment(raw,shader_inputs(meta),targets,pass_count=len(rows))
    return sonic_isf.plans(meta,size,pass_reads=report["pass_reads"]), report["pass_reads"]


def test_read_graph_reuses_only_after_last_consumer():
    layout, reads = checked()
    assert reads == [[], ["first"], ["second"], ["third"]]
    assert [row.get("pool_slot") for row in layout] == [0,1,0,None]
    same_pass = MAIN.replace("IMG_THIS_NORM_PIXEL(second)", "IMG_THIS_NORM_PIXEL(second)+IMG_THIS_NORM_PIXEL(third)")
    assert checked(same_pass)[0][2].get("pool_slot") is None
    later = MAIN.replace("IMG_THIS_NORM_PIXEL(third)", "IMG_THIS_NORM_PIXEL(third)+IMG_THIS_NORM_PIXEL(first)")
    assert [row.get("pool_slot") for row in checked(later)[0]] == [0,1,2,None]


def test_persistence_size_and_format_are_never_reused_as_compatible():
    rows = [dict(r) for r in PASS_ROWS]
    rows[0]["PERSISTENT"] = True
    assert checked(rows=rows)[0][0].get("pool_slot") is None
    rows[0].pop("PERSISTENT")
    rows[2]["FLOAT"] = True
    assert checked(rows=rows)[0][2]["pool_slot"] == 2
    rows[2].pop("FLOAT")
    rows[2]["WIDTH"] = 32
    assert checked(rows=rows)[0][2]["pool_slot"] == 2


@pytest.mark.parametrize("source", [
    MAIN.replace("void main() {", "void main(){vec4 v=IMG_THIS_NORM_PIXEL(first);"),
    MAIN.replace("PASSINDEX == 1", "PASSINDEX == 1 && TIME>0."),
    MAIN.replace("else {gl_FragColor=IMG_THIS_NORM_PIXEL(third);}", ""),
    "vec4 sampleIt(){return IMG_THIS_NORM_PIXEL(first);}" + MAIN.replace(
        "gl_FragColor=IMG_THIS_NORM_PIXEL(first);", "gl_FragColor=sampleIt();"),
])
def test_unproved_graph_uses_legacy_allocation(source):
    layout, reads = checked(source, size=(128,128))
    assert reads is None and all("pool_slot" not in row for row in layout)


@pytest.mark.isf_gl
def test_pooled_and_separate_passes_match_frames_and_share_physical_texture(fixture, monkeypatch):
    need_context()
    image = {"footage": {"manifest":footage(fixture[3]),"edge":"error"}}
    p = scene(fixture,image,key="chromatic-bloom-plate")
    with closing(Compositor(p,layer_cache=False)) as c:
        frames = [c.frame(i)[0].tobytes() for i in range(30)]
        isf = c.layers[0].isf
        assert isf.targets["bloomX"][0][0] is isf.targets["bloomDiag"][0][0]
        assert isf.targets["bloomX"][0][0] is not isf.targets["bloomY"][0][0]
        pooled = isf.evidence["working_texture_bytes"]
        assert c.frame(7)[0].tobytes() == c.frame(37)[0].tobytes() == frames[7]
    monkeypatch.setattr(sonic_isf, "_pool_transients", lambda *args: None)
    with closing(Compositor(p,layer_cache=False)) as c:
        assert [c.frame(i)[0].tobytes() for i in range(30)] == frames
        assert c.layers[0].isf.evidence["working_texture_bytes"] > pooled
