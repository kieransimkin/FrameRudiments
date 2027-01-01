import json
import pytest
from PIL import Image,ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_visual import IDENTITIES,MATTE_REQUIRED,inspect_visual_recipe


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_native_visual_comparison_graphs_use_existing_nodes(tmp_path,name):
    folder=tmp_path/name
    data=folder/"Data"
    data.mkdir(parents=True)
    filename,guid=IDENTITIES[name]
    defaults={"color":16711680,"thickness":30,"opacity":100,"Source_Width":.7,
              "Pos_X":.3,"Pos_Y":.15,"Rot_Z":20,"RGB_Separate":1,"Motion_Blur":1,
              "PositionXX1":50,"PositionYY1":50,"DecolorPosX":50,"DecolorPosY":50,
              "amplitud":3,"percent":50,"centerX":50,"centerY":50}
    (data/filename).write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in defaults.items()]}))
    recipe=inspect_visual_recipe(folder,name)
    assert recipe
    row={"key":"effect","kind":"video-effect","name":name,"availability":"installed-builtin",
         "location":folder.name,"visual_recipe":recipe}
    report=annotate_native_comparisons({"entries":[row]})
    assert row["native_status"]=="requires-local-visual-descriptor"
    image=Image.new("RGBA",(96,64),(18,48,86,255))
    ImageDraw.Draw(image).rectangle((17,15,72,45),fill=(255,155,20,255))
    matte=Image.new("RGBA",image.size,"black")
    ImageDraw.Draw(matte).ellipse((20,10,60,52),fill="white")
    if name in MATTE_REQUIRED:
        with pytest.raises(ValueError,match="Explicit source matte"):
            catalog_preview_graph(report,"effect",install_root=tmp_path)
    plan=catalog_preview_graph(report,"effect",.4,install_root=tmp_path,canvas=image.size,source_matte=True)
    sources={"a":image}
    if name in MATTE_REQUIRED:
        sources["source-matte"]=matte
    with EffectGraph(plan).render(sources) as out:
        assert out.size==image.size
    (data/filename).write_text((data/filename).read_text()+" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,"effect",install_root=tmp_path,canvas=image.size,source_matte=True)
