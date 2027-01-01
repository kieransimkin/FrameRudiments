from hashlib import sha256

import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import (
    _builtin_groups, annotate_native_comparisons, catalog_preview_graph,
)
from framerudiments.project_importers.filmora_catalog_nested import HDR_CUBES, inspect_hdr_cube


def fixture_cube(tmp_path,name):
    label,guid=HDR_CUBES[name]
    folder=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name
    data=folder/"Data"
    data.mkdir(parents=True)
    xml=data/"filter.xml"
    xml.write_text(f"<Filter><GUID>{guid}</GUID><Name>{label}</Name><Transition>0</Transition>"
                   f"<LUT><LutFile>{label}.cube</LutFile></LUT></Filter>")
    cube=data/(label+".cube")
    # Synthetic invert-red cube; never bundle installed vendor tables.
    cube.write_text("LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n"+
                    "\n".join(f"{1-r} {g} {b}" for b in range(2) for g in range(2) for r in range(2)))
    return folder,xml,cube


@pytest.mark.parametrize("name",sorted(HDR_CUBES))
def test_descriptor_selected_cube(tmp_path,name):
    folder,xml,cube=fixture_cube(tmp_path,name)
    # HLGCube has a second nearby table not selected by its descriptor.
    (cube.parent/"unused.cube").write_text("not used")
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["cube_sha256"]==sha256(cube.read_bytes()).hexdigest()
    assert row["nested_recipe"]["comparison_scope"]=="descriptor-selected-hdr-table-signal-preview"
    graph=catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=(32,32))
    a=Image.new("RGBA",(32,32),(170,80,32,117))
    with EffectGraph(graph).render({"a":a}) as out:
        assert out.getpixel((4,4))==(85,80,32,117)
    cube.write_text(cube.read_text()+"\n# changed")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=(32,32))
    xml.write_text(xml.read_text().replace(cube.name,"unused.cube"))
    assert inspect_hdr_cube(folder,name) is None


def test_reject_invalid_cube_and_unsafe_descriptor(tmp_path):
    folder,xml,cube=fixture_cube(tmp_path,"PQCube")
    cube.write_text(cube.read_text().replace("1 0 0","2.1 0 0"))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]=="PQCube")
    with pytest.raises(ValueError,match="outside bounded"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=(32,32))
    xml.write_text(xml.read_text().replace(cube.name,"../"+cube.name))
    assert inspect_hdr_cube(folder,"PQCube") is None


def test_extended_hdr_vertices_interpolate_before_display_saturation(tmp_path):
    from framerudiments.cube_lut import load_lut,render_lut,EXTENDED_DISPLAY_CUBE
    _,_,cube=fixture_cube(tmp_path,"HLGCube")
    cube.write_text("LUT_3D_SIZE 2\n"+"\n".join(
        f"{1.4*r} {g} {b}" for b in range(2) for g in range(2) for r in range(2)))
    ref={"path":str(cube),"sha256":sha256(cube.read_bytes()).hexdigest()}
    with pytest.raises(ValueError,match="normalized"):
        load_lut(ref,"cube-3d-red-fastest")
    im=Image.new("RGBA",(3,1))
    im.putdata([(0,0,0,0),(128,0,0,80),(255,0,0,255)])
    out=render_lut(im,ref,EXTENDED_DISPLAY_CUBE)
    assert [out.getpixel((x,0)) for x in range(3)]==[(0,0,0,0),(179,0,0,80),(255,0,0,255)]
