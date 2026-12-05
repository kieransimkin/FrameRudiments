"""The saved recipe preserves the existing native RGBA material contract."""
from copy import deepcopy
import json
from pathlib import Path

from PIL import Image,ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.rich_subtitles import RichTextAppearance

ROOT=Path(__file__).resolve().parents[1]/'examples/text-materials'


def fixture_images():
    text=Image.new('RGBA',(192,96))
    draw=ImageDraw.Draw(text)
    draw.rounded_rectangle((24,18,168,78),radius=9,fill=(245,235,210,190))
    draw.rectangle((67,37,125,59),fill=(255,0,0,0))
    texture=Image.new('RGBA',(21,13),'#f8e8ce')
    ImageDraw.Draw(texture).line((0,0,20,12),fill='#444444',width=3)
    return text,texture


def test_recipe_is_deterministic_and_does_not_mutate_inputs():
    spec=json.loads((ROOT/'painted-4k.json').read_text())
    text,texture=fixture_images()
    originals=(text.tobytes(),texture.tobytes(),deepcopy(spec))
    graph=EffectGraph(spec)
    first=graph.render({'text':text,'paint':texture})
    assert first.tobytes()==graph.render({'text':text,'paint':texture}).tobytes()
    assert (text.tobytes(),texture.tobytes(),spec)==originals
    assert first.size==text.size and first.mode=='RGBA'
    assert first.getpixel((0,0))[3]==0
    assert first.getpixel((96,48))[3]==0
    assert first.tobytes()!=text.tobytes()


def test_zero_edge_warp_keeps_exact_coverage_with_visible_texture():
    spec=json.loads((ROOT/'painted-4k.json').read_text())
    spec['nodes'][2]['warp_amplitude']=[0,0]
    text,texture=fixture_images()
    result=EffectGraph(spec).render({'text':text,'paint':texture})
    assert result.getchannel('A').tobytes()==text.getchannel('A').tobytes()
    assert result.getpixel((35,30))[:3]!=text.getpixel((35,30))[:3]


def test_recipe_appearance_uses_existing_rich_subtitles():
    effects=json.loads((ROOT/'painted-effects-4k.json').read_text())
    native=RichTextAppearance(effects)
    assert native.bevel['depth']>0 and native.emboss['depth']>0
    assert native.shadow['opacity']>0 and native.gradient
