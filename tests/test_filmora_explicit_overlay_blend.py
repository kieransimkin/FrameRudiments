import json
import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_blend import BLEND_MODES,composite_blend
from framerudiments.pinned_overlay import _blend_overlay
from framerudiments.project_importers.filmora_catalog_assets import EXPLICIT_BLEND_PAIRS,inspect_asset_recipe
from framerudiments.project_importers.filmora_catalog import scan_installed_catalog,annotate_native_comparisons,catalog_preview_graph
from test_filmora_catalog import fixture_catalog
from test_project_importers import paired_overlay_videos


@pytest.mark.parametrize("mode",sorted(BLEND_MODES))
def test_pinned_overlay_named_blends(mode):
    base=Image.new("RGBA",(5,3),(80,140,210,127))
    color=Image.new("RGB",base.size,(200,70,120))
    opaque=base.convert("RGB").convert("RGBA")
    reference=composite_blend(opaque,color.convert("RGBA"),mode)
    alpha=Image.new("L",base.size,255)
    got=_blend_overlay(base,color,alpha,1,mode)
    assert got.getpixel((0,0))[3]==127
    assert all(abs(a-b)<=1 for a,b in zip(got.getpixel((0,0))[:3],reference.getpixel((0,0))[:3]))
    alpha.paste(0,(0,0,2,3))
    got=_blend_overlay(base,color,alpha,1,mode)
    assert got.getpixel((0,0))==base.getpixel((0,0))


@pytest.mark.parametrize("guid,codes",EXPLICIT_BLEND_PAIRS.items())
def test_real_code_shapes_require_explicit_native_mode(tmp_path,guid,codes):
    root,install,_=fixture_catalog(tmp_path)
    package=root/"Download"/"Filmora"/"overlay"/"4_Custom"
    data=package/"Data"
    data.mkdir(parents=True)
    (package/"resinfo.json").write_text(json.dumps({"type":4,"id":12345,"slug":"Custom","titles":{"en":"Fixture"}}))
    color,alpha=paired_overlay_videos(data)
    (data/"filter.xml").write_text(f"<Filter><GUID>{guid}</GUID><Name>Fixture</Name><Transition>0</Transition><VideoOverlay><VideoFile>{color.name}</VideoFile><BlendType>{codes[0]}</BlendType><MultiLayer>layers.ml</MultiLayer></VideoOverlay></Filter>")
    markup=f'<Layers><Layer File="{alpha.name}" AlphaLayer="1" BlendType="{codes[1]}"/></Layers>'
    (data/"layers.ml").write_text(markup)
    rec=inspect_asset_recipe(data)
    assert rec["blend"]=="explicit" and rec["vendor_blend_codes"]==list(codes)
    report=annotate_native_comparisons(scan_installed_catalog(install,root))
    row=next(r for r in report["entries"] if r["key"]=="resource:4:12345")
    with pytest.raises(ValueError,match="Explicit native blend_mode"):
        catalog_preview_graph(report,row["key"],.25,profile_root=root)
    a=Image.new("RGBA",(32,32),(80,140,210,127))
    def render(mode):
        graph=catalog_preview_graph(report,row["key"],.25,profile_root=root,visual_controls={"blend_mode":mode})
        return EffectGraph(graph).render({"a":a})
    assert render("screen").tobytes()!=render("multiply").tobytes()
    assert render("hard_light").getchannel("A").tobytes()==a.getchannel("A").tobytes()
    (data/"layers.ml").write_text(markup+" ")
    with pytest.raises(ValueError,match="descriptor changed"):
        render("screen")
