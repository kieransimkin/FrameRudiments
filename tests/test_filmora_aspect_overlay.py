import json
from pathlib import Path
import subprocess
import pytest
from PIL import Image
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog_assets import ASPECT_OVERLAYS,inspect_aspect_overlay_recipe
from framerudiments.project_importers.filmora_catalog import scan_installed_catalog,annotate_native_comparisons,catalog_preview_graph
from test_filmora_catalog import fixture_catalog


@pytest.mark.parametrize("guid,identity",ASPECT_OVERLAYS.items())
def test_exact_aspect_selection_and_visual_stack(tmp_path,guid,identity):
    title,filename,code,variants=identity
    root,install,_=fixture_catalog(tmp_path)
    package=root/"Download"/"Filmora"/"filter"/"3_Aspect"
    data=package/"Data"
    data.mkdir(parents=True)
    (package/"resinfo.json").write_text(json.dumps({"type":3,"id":12345,"slug":"Aspect","titles":{"en":"Fixture"}}))
    p=data/"filter.xml"
    p.write_text(f"<Filter><GUID>{guid}</GUID><Name>{title}</Name><Transition>0</Transition><VideoOverlay><VideoFile>{filename}</VideoFile><BlendType>{code}</BlendType><BlendMode>0</BlendMode>"+
                 "".join(f"<Resolution>{v}</Resolution>" for v in variants)+"</VideoOverlay></Filter>")
    for variant in variants:
        w,h=(int(x)*16 for x in variant[1:].split("x"))
        # Synthetic upper red plate and lower opaque white luminance mask.
        im=Image.new("RGB",(w,h*2),"white")
        im.paste((200,30,60),(0,0,w,h))
        out=data/(Path(filename).stem+variant+Path(filename).suffix)
        subprocess.run(["ffmpeg","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{w}x{2*h}","-r","25","-i","pipe:0",
                        "-an","-c:v","libx264","-pix_fmt","yuv420p","-threads","1",str(out)],input=im.tobytes()*2,check=True)
    rec=inspect_aspect_overlay_recipe(data)
    assert set(rec["variants"])=={v[1:] for v in variants}
    report=annotate_native_comparisons(scan_installed_catalog(install,root))
    row=next(r for r in report["entries"] if r["key"]=="resource:3:12345")
    assert row["native_kind"]=="pinned_overlay"
    with pytest.raises(ValueError,match="blend_mode"):
        catalog_preview_graph(report,row["key"],profile_root=root,canvas=(160,90))
    with pytest.raises(ValueError,match="aspect"):
        catalog_preview_graph(report,row["key"],profile_root=root,canvas=(80,96),visual_controls={"blend_mode":"normal"})
    for variant in variants:
        w,h=(int(x)*16 for x in variant[1:].split("x"))
        g=catalog_preview_graph(report,row["key"],profile_root=root,canvas=(w,h),visual_controls={"blend_mode":"normal"})
        assert Path(g["nodes"][-1]["overlay_asset"]["path"]).name==rec["variants"][variant[1:]]
        a=Image.new("RGBA",(w,h),(10,20,30,127))
        out=EffectGraph(g).render({"a":a})
        assert out.getpixel((w//2,h//2))==pytest.approx((200,30,60,127),abs=3)
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError,match="descriptor changed"):
        catalog_preview_graph(report,row["key"],profile_root=root,canvas=(160,90),visual_controls={"blend_mode":"screen"})
