import json

import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.sprite_animation import SpriteSheet
from framerudiments.project_importers import pin
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_animation import IDENTITIES


def descriptor(tmp_path,name):
    rel,guid=IDENTITIES[name]
    f=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"GUID":guid,"NAME":name}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    return f,r,row


@pytest.mark.parametrize("name",["VertMovingBubbleMask","VertMovingBubbleMask2"])
def test_explicit_moving_bubbles(tmp_path,name):
    f,r,row=descriptor(tmp_path,name)
    controls={"bubbles":[{"x":.25,"y":.25,"radius_px":8},{"x":.75,"y":.25,"radius_px":8}],
        "travel_px":32,"invert":False}
    im=Image.new("RGBA",(96,64),(20,80,100,180))
    def frame(progress,c=controls):
        return EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,
            canvas=im.size,progress=progress,visual_controls=c)).render({"a":im})
    start=frame(0)
    end=frame(1)
    assert start.getpixel((24,16))[3]==180 and start.getpixel((24,48))[3]==0
    assert end.getpixel((24,48))[3]==180 and end.getpixel((24,16))[3]==0
    assert frame(0,dict(controls,invert=True)).getpixel((24,16))[3]==0
    assert frame(1,dict(controls,travel_px=128)).getbbox() is None
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        frame(0)


def test_texture_animation_reuses_native_beat_sprite(tmp_path):
    f,r,row=descriptor(tmp_path,"TextureAnimation")
    sheet=tmp_path/"test-sheet.png"
    im=Image.new("RGBA",(20,10),"red")
    im.paste("blue",(10,0,20,10))
    im.save(sheet)
    controls={"sheet_asset":pin(sheet),"sprite_animation":{"columns":2,"rows":1,"cycle_beats":2,"clock":"source"},
              "center":[24,20],"width_px":10}
    plan=catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=(48,40),visual_controls=controls)
    assert plan["kind"]=="native-beat-sprite-texture-plan" and plan["cell_count"]==2
    layer=plan["sprite_layer"]
    with Image.open(layer["asset"]["path"]) as image:
        native=SpriteSheet(image,layer["sprite_animation"])
        assert native.cell(native.loop.index(0)).getpixel((4,4))==(255,0,0,255)
        assert native.cell(native.loop.index(1)).getpixel((4,4))==(0,0,255,255)
        native.close()
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)
