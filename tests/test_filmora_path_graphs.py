import json
from PIL import Image
import pytest
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS
from framerudiments.project_importers.filmora_catalog_services import PATH_IDENTITIES

DEFAULTS = {'path_graphic_arrow': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1, 'rect_height': 50, 'triangle_ratio': 50}, 'path_graphic_circle': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1}, 'path_graphic_line': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 0.01}, 'path_graphic_polygon': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1, 'sides': 5, 'inner_radius': 0}, 'path_graphic_rect': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1, 'corner_radius': 0}, 'path_graphic_star': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1, 'points': 5, 'inner_radius_ratio': 50, 'inner_corner_radius': 0, 'outer_corner_radius': 0}, 'path_graphic_triangle': {'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1, 'top_offset': 50}, 'path_slider': {'progress': 0, 'start_x': 0, 'start_y': 0, 'width': 1, 'height': 1, 'corner_radius': 0, 'corner_type': 0}}

@pytest.mark.parametrize("kind,name",sorted(PATH_IDENTITIES))
def test_installed_path_comparison(tmp_path,kind,name):
    rel,identity=PATH_IDENTITIES[kind,name]
    path=tmp_path/BUILTIN_GROUPS[kind]/name/rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"unique_name":identity,"params":[{"name":k,"default_value":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-service-descriptor"
    assert row["service_recipe"]["comparison_scope"]=="parameterized-path-alpha-plate"
    a=Image.new("RGBA",(120,80),"red")
    controls={"start_x":.2,"start_y":.2,"width":.6,"height":.6}
    if name=="path_slider":
        controls["progress"]=.5
    graph=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls))
    with graph.render({"a":a}) as out:
        assert out.size==a.size and out.getpixel((0,0))[3]==0
        assert out.getchannel("A").getbbox() is not None
        assert out.getpixel((45,40))[0:3]==(255,255,255)
        if name=="path_slider":
            assert out.getpixel((40,40))[3]==255 and out.getpixel((80,40))[3]==0
        if name=="path_graphic_circle":
            assert out.getpixel((25,17))[3]==0 and out.getpixel((60,40))[3]==255
        if name=="path_graphic_rect":
            assert out.getpixel((25,17))[3]==255 and out.getpixel((60,40))[3]==255
    with pytest.raises(ValueError,match="bounds"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls={"start_x":.5,"width":.8})
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)


def test_native_polygon_points_and_slider_are_controllable():
    from framerudiments.project_importers.filmora_path_graphs import path_graph
    a=Image.new("RGBA",(100,100),"black")
    graph=EffectGraph(path_graph("path_graphic_polygon",DEFAULTS["path_graphic_polygon"],a.size))
    with graph.render({"a":a},parameter_values={("shape","optic_path_sides"):3}) as tri,graph.render({"a":a},parameter_values={("shape","optic_path_sides"):8}) as octagon:
        assert tri.tobytes()!=octagon.tobytes()
    slider=EffectGraph(path_graph("path_slider",DEFAULTS["path_slider"],a.size))
    for progress in (0,.5,1,.5):
        with slider.render({"a":a},parameter_values={("shape","optic_path_progress"):progress}) as out:
            assert out.getpixel((25,50))[3]==(0 if progress==0 else 255)
            assert out.getpixel((75,50))[3]==(255 if progress==1 else 0)


def test_unsupported_vendor_rounded_star_is_not_silently_applied():
    from framerudiments.project_importers.filmora_path_graphs import path_graph
    with pytest.raises(ValueError,match="unverified"):
        path_graph("path_graphic_star",DEFAULTS["path_graphic_star"],(96,64),{"inner_corner_radius":10})
