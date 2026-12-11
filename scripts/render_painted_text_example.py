"""Native still comparison for the painted-text recipe; no song media."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from PIL import Image

from framerudiments import Project
from framerudiments.compositor import TextBlock
from framerudiments.demo import create_demo
from framerudiments.effect_graph import EffectGraph


def render_example(output,font):
    root=Path(__file__).resolve().parents[1]
    recipe=root/'examples/text-materials'
    output=Path(output)
    path=create_demo(output/'inputs',Path(font),width=1920,height=1080)
    project=Project.load(path)
    effects=json.loads((recipe/'painted-effects-4k.json').read_text(encoding='utf-8'))
    style=dict(box=[120,340,1800,740],font_size=210,min_font_size=170,colour='#eee9d8',stroke=1,
               effects=effects)
    text=Image.new('RGBA',(1920,1080))
    block=TextBlock(project,style,label='painted-text example')
    block.draw(text,'PAINTED WORDS')
    with Image.open(recipe/'paint-grain.png') as source:
        texture=source.convert('RGBA')
    spec=deepcopy(json.loads((recipe/'painted-4k.json').read_text(encoding='utf-8')))
    spec['nodes'][2]['warp_amplitude']=[1.5,2.5]
    spec['nodes'][2]['warp_scale']=[18.5,41.5]
    spec['nodes'][3]['pattern_scale']=[614,345.5]
    painted=EffectGraph(spec).render({'text':text,'paint':texture})
    sheet=Image.new('RGB',(1920,1080),'#091b24')
    first=text.crop((100,300,1820,780)).resize((860,240),Image.Resampling.LANCZOS)
    second=painted.crop((100,300,1820,780)).resize((860,240),Image.Resampling.LANCZOS)
    sheet.paste(first,(50,150),first)
    sheet.paste(second,(1010,150),second)
    label=dict(box=[60,50,920,130],font_size=54,min_font_size=40,colour='#f5f1e8')
    labels=Image.new('RGBA',sheet.size)
    TextBlock(project,label,label='plain label').draw(labels,'BEVEL + SHADOW')
    label['box']=[1020,50,1880,130]
    TextBlock(project,label,label='paint label').draw(labels,'PAINT MATERIAL + UNEVEN EDGES')
    sheet.paste(labels,(0,0),labels)
    detail=painted.crop((380,380,1540,670))
    sheet.paste(detail,(380,590),detail)
    label['box']=[60,930,1860,1030]
    more=Image.new('RGBA',sheet.size)
    TextBlock(project,label,label='detail label').draw(more,'ACTUAL NATIVE RGBA TEXT / FIXED SEED / EXACT SOURCE WORDS')
    sheet.paste(more,(0,0),more)
    destination=output/'textured-lettering.png'
    sheet.save(destination)
    result=dict(kind='actual native still comparison',size=sheet.size,
                font_family=block.layout('PAINTED WORDS')[0].getname(),
                texture_sha256=hashlib.sha256((recipe/'paint-grain.png').read_bytes()).hexdigest(),
                output_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
                animation='Static material comparison; no motion or frame-rate claim.')
    (output/'evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--font',type=Path,required=True)
    args=parser.parse_args()
    render_example(args.output,args.font)
