import json
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.audio_effect_graph import AudioEffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS,_builtin_groups
from framerudiments.project_importers.filmora_catalog_services import IDENTITIES,MASK_INPUT

DEFAULTS={
    ("default-effect-normal","audio_ducking"): {"DuckingLevel":0.5,"DuckingFadeLength":2},
    ("default-effect-normal","dehum"): {"Dehum_Gaindb":-25},
    ("default-effect-normal","dewind"): {},
    ("default-effect-advanced","Cinema_219"): {"borderH":0,"alpha":1},
    ("default-effect-advanced","HumanSegmentationBackChange"): {"Edge Thickness":0,"Edge Feather":0},
    ("default-effect-advanced","HumanSegmentationCaptureBlur"): {"Edge Thickness":0,"Edge Feather":0,"Back Blur":15},
    ("default-effect-advanced","HumanSegmentationHairEffect"): {},
    ("default-effect-advanced","Mosaic"): {"x":0.5,"y":0.5,"width":0.3,"height":0.3,"angle":0,"Type":0,"Intensity":50,"Opacity":100},
    ("default-effect-advanced","pipBorder"): {"Size":3,"Blur":0,"Opacity":100,"Start":16777215,"End":16777215,"Gradient Direction":0},
    ("core-effect","crop_pan_zoom"): {"AutoFitMode":0,"crop_x":0,"crop_y":0,"crop_width":1,"crop_height":1},
    ("core-effect","panoramicrectify"): {"show_mode":2,"fov":90,"yaw":0,"roll":0,"pitch":0,"distance":0},
    ("core-effect","trackmatte"): {"Track_matte_mode":0,"Track_matte_invert":0},
    ("core-effect","transform"): {"EnableTransform":1,"Anchor_x":0.5,"Anchor_y":0.5,"Position_x":0.5,"Position_y":0.5,"Scale_x":100,"Scale_y":100,"Rotation":0,"EnableShadow":0,"nDistance":10,"nBlur":20,"nAlpha":80,"dwValue":0,"uDirectAngle":135,"LeftTop":0,"RightTop":0,"LeftBottom":0,"RightBottom":0},
    ("service-effect","ai_mask"): {"PathScale":0,"PathFeather":0,"PathOpacity":1,"PathInvMask":0},
    ("service-effect","complex_mask"): {"DisplayMask":0,"Opacity":100,"PathScale":0,"PathFeather":0,"PathOpacity":1,"PathInvMask":0,"Position_x":0.5,"Position_y":0.5,"Scale":0.5,"Rotation":0,"Horizontal":1.5,"Vertical":0.9,"Radius":0,"Feather":0,"InvMask":0,"CharSpace":0,"LineSpace":0,"MaskMode":1},
    ("service-effect","custom_mask"): {"PathScale":0,"PathFeather":0,"PathOpacity":1,"PathInvMask":0},
    ("service-effect","DoubleLineMask"): {"Position_x":0.5,"Position_y":0.5,"Scale":0.5,"Rotation":0,"Horizontal":0.9,"Feather":0,"InvMask":0},
    ("service-effect","effect_chain_mask"): {},
    ("service-effect","EllipseMask"): {"Position_x":0.5,"Position_y":0.5,"Scale":0.5,"Rotation":0,"Horizontal":1.5,"Vertical":0.9,"Feather":0,"InvMask":0},
    ("service-effect","FiveStarMask"): {"Position_x":0.5,"Position_y":0.5,"Scale":0.5,"Rotation":0,"Horizontal":1,"Vertical":1,"Radius":0.5,"Feather":0,"InvMask":0},
    ("service-effect","HeartMask"): {"Position_x":0.5,"Position_y":0.5,"Scale":0.5,"Rotation":0,"Horizontal":0.9,"Vertical":0.9,"Feather":0,"InvMask":0},
    ("service-effect","horizontal_filp"): {},
    ("service-effect","motion"): {"Anchor_x":0.5,"Anchor_y":0.5,"Position_x":0.5,"Position_y":0.5,"Scale_x":100,"Scale_y":100,"Rotation":0,"Opacity":100},
    ("service-effect","path_dropshadow"): {"angle":135,"distance":10,"color":0,"blur":20,"alpha":80},
    ("service-effect","path_fill"): {"fillType":0,"color":14277081,"colorStart":16777215,"colorEnd":0,"alpha":100,"blur":0,"angle":0},
    ("service-effect","path_innershadow"): {"angle":-45,"distance":10,"color":1186339,"blur":20,"alpha":80},
    ("service-effect","path_stroke"): {"fillType":0,"color":12831440,"colorStart":16777215,"colorEnd":0,"alpha":100,"blur":0,"outlineType":0,"lineType":0,"lineSize":1,"lineCap":0,"lineJoin":0,"dashLength":1,"dashSpace":2,"dashLength_0":1,"dashSpace_0":1,"dashLength_1":5,"dashSpace_1":1},
    ("service-effect","RoundRectMask"): {"Position_x":0.5,"Position_y":0.5,"Scale":0.5,"Rotation":0,"Horizontal":1.5,"Vertical":0.9,"Radius":0,"Feather":0,"InvMask":0},
    ("service-effect","SingleLineMask"): {"Position_x":0.5,"Position_y":0.5,"Rotation":0,"Feather":0,"InvMask":0},
    ("service-effect","TextMask"): {"Position_x":0.5,"Position_y":0.5,"Scale":1,"Rotation":0,"CharSpace":0,"LineSpace":0,"InvMask":0,"DisplayMask":0},
    ("service-effect","transform_immediately"): {"EnableTransform":1,"Position_x":0.5,"Position_y":0.5,"Scale_x":100,"Scale_y":100,"Rotation":0,"EnableShadow":0,"nDistance":10,"nBlur":20,"nAlpha":80,"dwValue":0,"uDirect":7},
    ("service-effect","vertical_filp"): {},
    ("video-merge","colorBlending"): {"blendingMode":0,"kRender_Alpha":1,"ovlAlphaPreMul":0,"ovlResize":0,"samperType":0},
    ("video-merge","overlay"): {"theta":0,"mode":2,"blendingMode":0,"kRender_Alpha":1,"ovlAlphaPreMul":0,"inPlace":1,"origROI_X":0,"origROI_Y":0,"origROI_Width":1,"origROI_Height":1,"resultROI_X":0,"resultROI_Y":0,"resultROI_Width":1,"resultROI_Height":1},
}


@pytest.mark.parametrize("kind,name",sorted(IDENTITIES))
def test_installed_service_comparison(tmp_path,kind,name):
    rel,identity=IDENTITIES[(kind,name)]
    path=tmp_path/BUILTIN_GROUPS[kind]/name/rel
    path.parent.mkdir(parents=True)
    defaults=DEFAULTS[(kind,name)]
    if path.suffix==".json":
        doc={"unique_name":identity,"params":[{"name":k,"default_value":v} for k,v in defaults.items()]}
    else:
        doc={"GUID":identity,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in defaults.items()]}
    path.write_text(json.dumps(doc))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=report["entries"][0]
    assert row["native_status"]=="requires-local-service-descriptor"
    if name in MASK_INPUT:
        with pytest.raises(ValueError,match="Explicit source matte"):
            catalog_preview_graph(report,row["key"],install_root=tmp_path)
    graph=catalog_preview_graph(report,row["key"],install_root=tmp_path,source_matte=True,canvas=(96,64),
                                bpm=142,sample_rate=8000,audio_channels=2)
    if kind=="default-effect-normal":
        g=AudioEffectGraph(graph,2,master=bool(graph.get("inputs")),rate=8000)
        inp=[1000000,-1000000]*120
        branches={uid:inp for uid in graph.get("inputs",[])}
        assert len(g.process(inp,first=0,offset=0,rate=8000,source_values=branches))==len(inp)
    else:
        a=Image.new("RGBA",(96,64),(40,60,80,0))
        ImageDraw.Draw(a).rectangle((10,12,80,53),fill=(220,60,30,255))
        b=Image.new("RGBA",a.size,"blue")
        m=Image.new("RGBA",a.size,(0,0,0,0))
        ImageDraw.Draw(m).rectangle((30,20,60,42),fill="white")
        available={"a":a,"b":b,"source-matte":m}
        sources={n["id"]:available[n["id"]] for n in graph["nodes"] if n["type"]=="source"}
        with EffectGraph(graph).render(sources) as out:
            assert out.size==a.size
            if name=="HumanSegmentationBackChange":
                assert out.getpixel((0,0))==(0,0,255,255)
                assert out.getpixel((40,30))==a.getpixel((40,30))
            elif name in MASK_INPUT-MASK_INPUT.intersection({"HumanSegmentationBackChange","HumanSegmentationCaptureBlur"}):
                assert out.getpixel((15,20))[3]==0 and out.getpixel((40,30))[3]==255
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,source_matte=True)


def test_explicit_static_crop_and_transform_controls(tmp_path):
    for name,controls in (("crop_pan_zoom",{"crop_x":.25,"crop_y":.25,"crop_width":.5,"crop_height":.5}),
                          ("transform",{"Rotation":15,"Scale_x":130,"Position_x":.6})):
        kind="core-effect"
        rel,identity=IDENTITIES[(kind,name)]
        path=tmp_path/BUILTIN_GROUPS[kind]/name/rel
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"unique_name":identity,"params":[{"name":k,"default_value":v}
                                    for k,v in DEFAULTS[(kind,name)].items()]}))
        report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
        row=next(r for r in report["entries"] if r["name"]==name)
        a=Image.new("RGBA",(96,64),"blue")
        ImageDraw.Draw(a).rectangle((24,16,71,47),fill="red")
        with EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)).render({"a":a}) as out:
            assert out.tobytes()!=a.tobytes()
            if name=="crop_pan_zoom":
                assert out.getpixel((48,32))==(255,0,0,255)
                assert out.getpixel((10,10))==(255,0,0,255)
        with pytest.raises(ValueError,match="Unknown service"):
            catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls={"invented":1})


def test_unrecognized_duplicate_service_metadata_is_not_accepted(tmp_path):
    from framerudiments.project_importers.filmora_catalog_services import inspect_service
    kind,name="service-effect","complex_mask"
    rel,identity=IDENTITIES[(kind,name)]
    path=tmp_path/rel
    path.write_text('{"unique_name":"'+identity+'","params":[{"name":"test","default_value":0,'
                    '"ui_type": "Caption","ui_type":"NoShow"}]}')
    assert inspect_service(tmp_path,kind,name) is None
