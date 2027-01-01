import hashlib
import xml.etree.ElementTree as E
import wave

import pytest
from PIL import Image
from framerudiments.project_importers import filmora_downloaded_titles as title
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons, catalog_preview_graph
from framerudiments.project import Project
from framerudiments.compositor import Compositor
from test_native_timeline_group import native_document, subtitle_font, asset


@pytest.mark.parametrize("identity", title.TITLES)
def test_title_slot_plan(tmp_path, monkeypatch, identity):
    folder = tmp_path / "package" / "Data"
    folder.mkdir(parents=True)
    count = title.TITLES[identity][1]
    root = E.Element("TimeLine")
    for i in range(count):
        t = E.SubElement(root, "TimeLine")
        p = E.SubElement(t, "Properties")
        for k, v in {"Render.Framerate": "[25, 1]: 25.0000000 ", "Render.RangeFrameNumber": "Start:0, End:124",
                     "Transform.CenterPoint": "x:.5,y:.8", "Transform.ResizeScale": "x:.3,y:.3",
                     "Text.Section.CaptionData": "<NLETitleArray><NLETitleItem/></NLETitleArray>"}.items():
            E.SubElement(p, "Property", key=k, value=v)
    raw = E.tostring(root)
    f = folder / "data.xml"
    f.write_bytes(raw)
    monkeypatch.setitem(title.TITLES, identity, (hashlib.sha256(raw).hexdigest(), count))
    recipe = title.inspect_title(folder, identity)
    typ, rid, slug = identity
    row = {"key": "title", "kind": "resource-type-1", "resource_type": typ, "resource_id": rid,
           "slug": slug, "availability": "downloaded-payload", "local_package": "package",
           "title_recipe": {**recipe, "data_directory": "Data"}}
    report = annotate_native_comparisons({"entries": [row]})
    font = asset(subtitle_font())
    controls = {"native_slots": [{"text": "Title", "style": {"font": font,"box":[0,i*20,96,(i+1)*20],
                  "font_size":12,"stroke":0,"colour":"#ffffff"}} for i in range(count)]}
    plan = catalog_preview_graph(report,"title",profile_root=tmp_path,visual_controls=controls)
    assert plan["output_parity"]=="unverified" and len(plan["layer"]["cues"])==count
    doc = native_document(tmp_path)
    sound = tmp_path/"silence.wav"
    with wave.open(str(sound),"wb") as s:
        s.setparams((1,2,48000,0,"NONE","not compressed"))
        s.writeframes(bytes(2*240000))
    doc["audio"].update(source=asset(sound),end_sample=240000)
    doc.update(width=96,height=64,layers=[plan["layer"]])
    comp=Compositor(Project(doc,tmp_path),layer_cache=False)
    try:
        with comp.frame(62)[0] as rendered:
            assert rendered.tobytes()!=Image.new("RGBA",rendered.size,"black").tobytes()
            assert len(comp.frame_reports()["filmora-title"]["active_cues"])==count
    finally:
        comp.close()
    f.write_bytes(raw+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,"title",profile_root=tmp_path,visual_controls=controls)


@pytest.mark.parametrize("identity",title.BOUNDARIES)
def test_unrendered_template_is_boundary(tmp_path,monkeypatch,identity):
    filename,_,kind=title.BOUNDARIES[identity]
    raw=b"synthetic descriptor"
    (tmp_path/filename).write_bytes(raw)
    monkeypatch.setitem(title.BOUNDARIES,identity,(filename,hashlib.sha256(raw).hexdigest(),kind))
    assert title.inspect_title(tmp_path,identity)["reference_required"]
