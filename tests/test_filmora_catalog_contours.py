"""Real descriptor defaults, native graph and alpha-derived contour tests."""
import json
from PIL import Image, ImageDraw
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups, annotate_native_comparisons, catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_nested import CONTOUR_IDENTITIES

DEFAULTS = {'Beam Edge Flow1': {'uRadius': 3.53, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 26, 'color_r': 52, 'color_g': 139, 'color_b': 33, 'segment': 13.7, 'uSectionLength': 0.06, 'color': 3800852, 'uShowRatio': 1, 'randomColor': 0, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Arc': {'uRadius': 3.416, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 92, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'distortion_intensity': 3.559, 'distortion_density': 1.281, 'color': 274687, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Burning': {'uRadius': 1.566, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 36, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'distortion_intensity': 1.783, 'distortion_density': 2.378, 'glow_intensity': 5, 'glow_density': 4.591, 'color': 16737792, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Cellular': {'uRadius': 2.42, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 40, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'distortion_intensity': 1.21, 'distortion_density': 1.566, 'glow_intensity': 1.868, 'glow_density': 2.811, 'color': 32767, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Default': {'uRadius': 2.28, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 33, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 0.179, 'color': 551882, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Energize': {'uRadius': 1, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 70, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'distortion_intensity': 1.21, 'distortion_density': 1.566, 'glow_intensity': 4.573, 'glow_density': 2.811, 'color': 16762368, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Fire': {'uRadius': 3.41, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 57, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'color': 5380625, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Saber Fog': {'uRadius': 1, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'duration': 0.07, 'uEclosion': 27, 'segment': 13.7, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'distortion_intensity': 1, 'distortion_density': 1.566, 'glow_intensity': 0.854, 'glow_density': 1.495, 'color': 63471, 'isMutiHuman': 0, 'relativeVideoPath': ''}, 'Beam Text Saber Default': {'uRadius': 3.454, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'animation_duration': 2, 'uEclosion': 70, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'isHuman': 0, 'uShowCoreLine': 1, 'uEnhance': 0.133, 'uBlackBase': 0, 'color': 255, 'color1': 16777215, 'threshold': 20, 'uIsNeedVectorPath': 1}, 'Beam Text Saber Line Arc': {'uRadius': 3.454, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'animation_duration': 2, 'uEclosion': 92, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'uBlackBase': 0, 'distortion_intensity': 1, 'distortion_density': 1, 'isHuman': 0, 'color': 274687, 'threshold': 20, 'blendAlpha': 1, 'uIsNeedVectorPath': 1}, 'Beam Text Saber Line Default': {'uRadius': 3.454, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'animation_duration': 2, 'uEclosion': 70, 'uSectionLength': 1, 'uShowRatio': 1, 'randomColor': 0, 'isHuman': 0, 'uShowCoreLine': 1, 'uEnhance': 0.133, 'uBlackBase': 0, 'color': 255, 'color1': 16777215, 'threshold': 20, 'blendAlpha': 1, 'uIsNeedVectorPath': 1}, 'Beam Text Saber Line Fire': {'uRadius': 3.454, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'animation_duration': 2, 'uEclosion': 57, 'uSectionLength': 1, 'uShowRatio': 1, 'color': 5380625, 'randomColor': 0, 'uShowCoreLine': 1, 'uEnhance': 1, 'uBlackBase': 1, 'isHuman': 0, 'threshold': 20, 'blendAlpha': 1, 'uIsNeedVectorPath': 1}}

@pytest.mark.parametrize("name", sorted(set(CONTOUR_IDENTITIES)&set(DEFAULTS)))
def test_contour_recipe(tmp_path, name):
    rel,guid=CONTOUR_IDENTITIES[name]
    path=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="alpha-contour-core-and-glow-only"
    assert row["output_parity"]=="unverified"
    graph=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=(160,128))
    a=Image.new("RGBA",(160,128),(220,30,10,0))
    ImageDraw.Draw(a).rectangle((65,48,95,80),fill="#d0e0f0")
    with EffectGraph(graph).render({"a":a}) as out:
        assert out.getpixel((80,64))==a.getpixel((80,64))
        assert out.getpixel((64,64))[3]>0
        assert out.getpixel((0,0))[3]==0
    empty=Image.new("RGBA",a.size)
    with EffectGraph(graph).render({"a":empty}) as out:
        assert out.getbbox() is None
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
