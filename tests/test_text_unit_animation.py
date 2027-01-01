from fractions import Fraction
from types import SimpleNamespace
from PIL import Image,ImageFont
import pytest

from framerudiments.compositor import TextBlock
from framerudiments.text_unit_animation import TextUnitAnimation


def block():
    try:
        font=ImageFont.truetype("DejaVuSans.ttf",12).path
    except OSError:
        from test_native_timeline_group import subtitle_font
        font=str(subtitle_font())
    p=SimpleNamespace(width=240,height=120,font_ref={"path":font},output_quality=SimpleNamespace(vector_scale=1))
    return TextBlock(p,{"box":[10,10,230,110],"font_size":30,"stroke":1,"colour":"white"},label="test")


def test_real_glyph_motion_static_endpoints_and_seek():
    b=block()
    animation=TextUnitAnimation({"clock":"beat","start":"8","duration":"4","scene":"in","opacity":0,
                                 "offset_y_em":1,"rotation":20,"stagger":.8})
    text="ABC DEF"
    ref=Image.new("RGBA",(240,120))
    b.draw(ref,text)
    outputs=[]
    for t in (8,10,12,10):
        tile=Image.new("RGBA",ref.size)
        progress=animation.progress(SimpleNamespace(beat=t))
        bounds,shaping=animation.draw(b,tile,text,progress)
        outputs.append(tile.tobytes())
        if t==8:
            assert not bounds and not tile.getbbox()
        elif t==12:
            assert tile.tobytes()==ref.tobytes()
        else:
            assert bounds and tile.getbbox() and tile.tobytes()!=ref.tobytes()
            assert shaping=="glyphs"
    assert outputs[1]==outputs[3]


def test_out_cue_time_and_stagger_order():
    a=TextUnitAnimation({"clock":"cue_seconds","duration":"1/2","scene":"out","stagger":.8})
    assert a.progress(None,cue_time=Fraction(1,2),cue_duration=Fraction(2))==0
    assert a.progress(None,cue_time=Fraction(7,4),cue_duration=Fraction(2))==.5
    assert a.progress(None,cue_time=Fraction(2),cue_duration=Fraction(2))==1
    s=list(a.states(4,.5))
    assert s[0]["opacity"]==0 and s[-1]["opacity"]==1


def test_random_units_are_stable_and_shaped_text_preserved():
    a=TextUnitAnimation({"clock":"beat","duration":2,"scene":"in","order":"random","seed":22,
                         "offset_x_em":1,"pattern":"alternate"})
    assert list(a.states(8,.4))==list(a.states(8,.4))
    canvas=Image.new("RGBA",(240,120))
    _,shaping=a.draw(block(),canvas,"café",.5)
    assert shaping=="shaped-row"
    assert canvas.getbbox()


def test_plain_styles_only():
    b=block()
    b.config["panel"]="black"
    a=TextUnitAnimation({"clock":"beat","duration":2,"scene":"in"})
    with pytest.raises(ValueError,match="plain"):
        a.draw(b,Image.new("RGBA",(240,120)),"ABC",.5)
