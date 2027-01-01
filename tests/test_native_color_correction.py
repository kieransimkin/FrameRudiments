import pytest
from PIL import Image

from framerudiments.color_correction import color_correction, validate_color_correction
from framerudiments.effect_graph import EffectGraph


def test_global_correction_identity_and_alpha_preservation_across_blocks():
    with Image.new("RGBA",(3,257),(100,100,100,127)) as image:
        image.putpixel((2,256),(0,0,0,0))
        with color_correction(image,{}) as identity:
            assert identity.tobytes() == image.tobytes()
        with color_correction(image,{"brightness":.5}) as bright:
            assert bright.getpixel((0,0)) == (178,178,178,127)
            assert bright.getpixel((2,256)) == (128,128,128,0)
            assert bright.getchannel("A").tobytes() == image.getchannel("A").tobytes()


def test_native_optical_color_correction_reuses_exact_source_operator():
    graph = EffectGraph({"nodes":[{"id":"s","type":"source"},{"id":"c","type":"optical","inputs":["s"],
                                     "optic":"color_correction","optic_amount":1,"optic_brightness":.5,
                                     "optic_tint":.25,"optic_vibrance":.2}],"output":"c"})
    with Image.new("RGBA",(32,32),(100,150,45,180)) as image:
        with graph.render({"s":image}) as result, color_correction(image,{"brightness":.5,"tint":.25,"vibrance":.2}) as native:
            assert result.tobytes() == native.tobytes()
            assert graph.control_descriptors("c")["optic_tint"]["range"] == [-1,1]


@pytest.mark.parametrize("config", [{"warmth":2},{"brightness":True},{"exposure":4},{"unmapped":0},{"tint":float("nan")}])
def test_native_color_boundaries(config):
    with pytest.raises(ValueError):
        validate_color_correction(config)
