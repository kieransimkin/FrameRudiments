import json

import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_mattes import masked_mix
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_faces import IDENTITIES

AR={"modelType":0,"Scale":1,**{f"{k}_{a}":0 for k in ("Rotate","Position") for a in "XYZ"}}
BEAUTY={"smooth_strength":74,"whiten_strength":30,"redden_strength":36,
        "contrast_strength":5,"saturation_strength":10,"sharpen_strength":0,
        "enlarge_eye_ratio":13,"shrink_face_ratio":11,"shrink_jaw_ratio":10}


def test_masked_mix_preserves_hidden_rgb_alpha_and_exact_endpoints():
    a=Image.new("RGBA",(3,1))
    b=Image.new("RGBA",(3,1))
    m=Image.new("RGBA",(3,1))
    a.putdata([(123,45,6,0),(255,0,0,120),(10,20,30,0)])
    b.putdata([(220,100,99,80),(0,0,255,120),(222,111,2,0)])
    m.putdata([(255,255,255,0),(0,0,0,128),(0,0,0,255)])
    o=masked_mix(a,b,m)
    assert o.getpixel((0,0))==a.getpixel((0,0))
    assert o.getpixel((2,0))==b.getpixel((2,0))
    assert o.getpixel((1,0))==(127,0,128,120)
    assert masked_mix(a,b,m,0).tobytes()==a.tobytes()


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_local_face_descriptor_components(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    defaults=AR if name.startswith("ARFace") else {"Profile":None} if name=="SenseTimeSticker" else BEAUTY
    file.write_text(json.dumps({"GUID":guid,"NAME":name,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in defaults.items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    with pytest.raises(ValueError,match="Explicit"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    a=Image.new("RGBA",(96,64),(30,70,100,160))
    ImageDraw.Draw(a).rectangle((30,24,58,42),fill=(200,100,30,160))
    sources={"a":a}
    if name=="SenseTimeSticker":
        controls={"tracked_plate":True}
        sticker=Image.new("RGBA",a.size)
        ImageDraw.Draw(sticker).rectangle((30,24,58,42),fill="cyan")
        sources["sticker"]=sticker
    else:
        controls={"face_map":True,"amplitude_px":[6,4]}
        fmap=Image.new("RGBA",a.size,(128,128,0,255))
        ImageDraw.Draw(fmap).rectangle((28,20,61,45),fill=(255,128,0,255))
        sources["face-map"]=fmap
        if name.startswith("Sensetime"):
            controls.update(skin_matte=True,smooth_radius_px=2)
            mask=Image.new("RGBA",a.size)
            ImageDraw.Draw(mask).rectangle((28,20,61,45),fill="white")
            sources["skin-matte"]=mask
    g=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls))
    out=g.render(sources)
    assert out.tobytes()!=a.tobytes()
    assert out.getpixel((0,0))==a.getpixel((0,0))
    if name.startswith("Sensetime"):
        assert out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)
