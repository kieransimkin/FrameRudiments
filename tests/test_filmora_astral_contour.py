import json

import numpy as np
import pytest
from PIL import Image,ImageDraw

from framerudiments import optics
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_nested import IDENTITIES,CONTOUR_IDENTITIES

DEFAULTS={
    "Astral":{"density":60,"size":50,"alpha":100},
    "Beam Saber FireRandom":{"uRadius":.41,"uZoomStartNode":0,"uZoomEndNode":0,"uAlphaStartNode":0,
         "uAlphaEndNode":1,"duration":.07,"uEclosion":57,"segment":13.7,"uSectionLength":1,"uShowRatio":1,
         "color":16777215,"randomColor":1,"uShowCoreLine":0,"isMutiHuman":0,"relativeVideoPath":""},
}
CONTROLS={"palette":["#fd2400","#ffb200","#2cd8ff"],"colour_cell_px":24,"seed":7}


def test_density_independent_from_alpha_and_size():
    im=Image.new("RGBA",(128,96),(10,20,30,255))
    c={"optic":"sparkles","optic_amount":1,"optic_size":.3,"optic_phase":.4}
    full=optics.render(im,c)
    assert optics.render(im,dict(c,optic_sparkle_density=1)).tobytes()==full.tobytes()
    assert optics.render(im,dict(c,optic_sparkle_density=0)).tobytes()==im.tobytes()
    half=optics.render(im,dict(c,optic_sparkle_density=.5))
    assert half.tobytes()!=full.tobytes()
    assert np.asarray(half)[:,:,:3].sum()<np.asarray(full)[:,:,:3].sum()
    assert half.getchannel("A").tobytes()==im.getchannel("A").tobytes()


@pytest.mark.parametrize("name", sorted(DEFAULTS))
def test_installed_effects(tmp_path,name):
    rel,guid=(IDENTITIES|CONTOUR_IDENTITIES)[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    controls=CONTROLS if name.startswith("Beam") else None
    im=Image.new("RGBA",(128,96),"black" if controls is None else (0,0,0,0))
    if controls:
        ImageDraw.Draw(im).rectangle((45,30,85,65),fill="white")
        with pytest.raises(ValueError,match="Explicit palette"):
            catalog_preview_graph(r,row["key"],install_root=tmp_path)
    def result(progress,controls):
        return EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=im.size,
            progress=progress,visual_controls=controls)).render({"a":im})
    out=result(.4,controls)
    assert out.tobytes()!=im.tobytes() and out.getbbox()
    assert result(.4,controls).tobytes()==out.tobytes()
    assert result(.7,controls).tobytes()!=out.tobytes()
    if controls:
        assert out.getpixel((64,48))==im.getpixel((64,48))
        assert result(.4,dict(controls,seed=18)).tobytes()!=out.tobytes()
        assert out.getpixel((0,0))[3]==0
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)
