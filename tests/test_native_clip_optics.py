import pytest
from PIL import Image
from framerudiments.clip_optics import validate_clip_optics, apply_clip_optics
from framerudiments.optics import render
from framerudiments.effect_graph import EffectGraph


def test_independent_channel_offsets_on_transparent_canvas():
    stage={"optic":"channel_offset","optic_red_offset":.25,"optic_green_offset":-.25}
    with Image.new("RGBA",(8,4)) as source:
        source.putpixel((3,2),(255,255,255,255))
        with render(source,stage) as result:
            assert result.getpixel((5,2))==(255,0,0,255)
            assert result.getpixel((1,2))==(0,255,0,255)
            assert result.getpixel((3,2))==(0,0,255,255)
            assert result.getpixel((0,0))[3]==0
        graph=EffectGraph({"nodes":[{"id":"s","type":"source"},
            {"id":"o","type":"optical","inputs":["s"],**stage}],"output":"o"})
        with graph.render({"s":source}) as a,render(source,stage) as b:
            assert a.tobytes()==b.tobytes()


def test_static_stack_applies_after_placement_and_expands_bounds():
    stages=[{"optic":"channel_offset","optic_red_offset":.25},{"optic":"hue","optic_amount":.5}]
    validate_clip_optics(stages,(8,4))
    tile=Image.new("RGBA",(1,1),(255,0,0,255))
    result,origin=apply_clip_optics((tile,(2,2)),(8,4),stages)
    with result:
        assert origin==(0,0)
        assert result.size==(8,4)
        r,g,b,a=result.getpixel((4,2))
        assert r<3 and g>250 and b>250 and a==255


@pytest.mark.parametrize("stages", [[{"optic":"shake"}],[{"optic":"hue","optic_keys":{"optic_amount":[[0,1]]}}],
                                      [{"optic":"channel_offset","optic_red_offset":1.1}],
                                      [{"optic":"hue"}]*17])
def test_reject_dynamic_invalid_or_excessive_stack(stages):
    with pytest.raises(ValueError):
        validate_clip_optics(stages,(32,32))
