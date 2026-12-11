"""Actual generic native 60 fps layer-shatter example; no campaign media."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time
import wave

from PIL import Image, ImageDraw
from framerudiments import Project, Compositor, render, render_layer_transition
from framerudiments.compositor import TextBlock
from framerudiments.effect_graph import EffectGraph


def pinned(path):
    path = Path(path).resolve()
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def main(output, font, ffmpeg, style='shatter'):
    root = Path(__file__).resolve().parents[1]
    output.mkdir(parents=True, exist_ok=False)
    audio = output / 'silence.wav'
    samples = 115200 if style == 'tear' else 96000
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((2, 2, 48000, samples, 'NONE', 'not compressed'))
        stream.writeframes(b'\0'*(samples*4))
    data = dict(schema='framerudiments.project.v1', title=f'Native layer {style}',
        width=640, height=360, fps=60, purpose='visualiser', render_quality={'enabled': False},
        audio=dict(source=pinned(audio), sample_rate=48000, start_sample=0, end_sample=samples, fade_seconds=0),
        clock=dict(bpm=120, authority='synthetic demonstration', status='synthetic'),
        font=pinned(font), background={'colour': '#092136'})
    project = Project(data, output)
    effects = json.loads((root/'examples/text-materials/painted-effects-4k.json').read_text(encoding='utf-8'))
    for params in effects.values():
        for name in ('width', 'depth', 'dx', 'dy', 'blur'):
            if name in params:
                params[name] = max(1, round(params[name]/6))
    image = Image.new('RGBA', (640, 360))
    if style == 'tear':
        ImageDraw.Draw(image).rounded_rectangle((60, 95, 580, 235), radius=14, fill='#294b59', outline='#b8a07a', width=4)
    block = TextBlock(project, dict(box=[40, 100, 600, 220], font_size=75, min_font_size=48,
                      colour='#eee9d8', stroke=1, effects=effects), label='generic painted words')
    block.draw(image, 'ONE LAYER' if style == 'tear' else 'PAINTED WORDS')
    recipe = deepcopy(json.loads((root/'examples/text-materials/painted-4k.json').read_text(encoding='utf-8')))
    for node in recipe['nodes']:
        for key in ('warp_amplitude', 'warp_scale', 'pattern_scale'):
            if key in node:
                node[key] = [value/6 for value in node[key]]
    with Image.open(root/'examples/text-materials/paint-grain.png') as source:
        grain = source.convert('RGBA')
    image = EffectGraph(recipe).render({'text': image, 'paint': grain})
    wipe = EffectGraph(dict(nodes=[dict(id='clear', type='source'), dict(id='ink', type='source'),
        dict(id='entry', type='transition', inputs=['clear', 'ink'], transition_style='wipe', feather=.05)], output='entry'))
    clear = Image.new('RGBA', image.size)
    settings = {'transition_style': style}

    def scene(canvas, context):
        seconds = context.source_seconds
        if style == 'tear':
            if seconds < .3 or 1.7 <= seconds < 2.0:
                start = 0 if seconds < .3 else 1.7
                progress = (seconds-start)/.3
                canvas.alpha_composite(image, (0, round(270*(1-progress)**3)))
            elif seconds < .8 or seconds >= 2.0:
                canvas.alpha_composite(image)
            elif seconds < 1.45:
                canvas.alpha_composite(render_layer_transition(image, {**settings, 'progress': (seconds-.8)/.65}))
            return canvas
        if seconds < .2:
            ink = wipe.render({'clear': clear, 'ink': image}, parameter_values={('entry', 'progress'): seconds/.2})
        else:
            ink = render_layer_transition(image, {'progress': min(1, max(0, (seconds-.65)/.55))})
        canvas.alpha_composite(ink)
        return canvas

    sheet = Image.new('RGB', (1280, 720), '#092136')
    for index, progress in enumerate((0, .12 if style == 'tear' else .18, .35, .6)):
        tile = Image.new('RGBA', image.size, '#092136')
        tile.alpha_composite(render_layer_transition(image, {**settings, 'progress': progress}))
        TextBlock(project, dict(box=[20, 15, 620, 70], font_size=32, min_font_size=24),
                  label='phase').draw(tile, f'ACTUAL NATIVE {"TEAR" if style == "tear" else "SHARDS"} / PROGRESS {progress}')
        sheet.paste(tile.convert('RGB'), ((index % 2)*640, (index//2)*360))
    sheet.save(output/f'layer-{style}.png')
    (output/'project.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
    calibration = Compositor(project, scene=scene)
    started = time.monotonic()
    try:
        for frame in range(45, 51):
            calibration.frame(frame, apply_quality=False)
    finally:
        calibration.close()
    estimate = (time.monotonic()-started)/6*project.frame_count + 20
    (output/'ownership.json').write_text(json.dumps(dict(full_length=False, estimated_seconds=estimate,
        owner='active caller', fps=60, frames=project.frame_count)), encoding='utf-8')
    if estimate > 900:
        raise RuntimeError('Example exceeds foreground ownership threshold; do not encode')
    render(project, output/'encoded', scene=scene, ffmpeg=str(ffmpeg), preset='veryfast', crf=18)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ffmpeg', type=Path, required=True)
    parser.add_argument('--style', choices=('shatter', 'tear'), default='shatter')
    args = parser.parse_args()
    main(args.output, args.font, args.ffmpeg, args.style)
