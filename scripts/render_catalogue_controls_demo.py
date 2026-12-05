"""Actual 60 fps catalogue controls using existing, source-pinned StemLab evidence."""
import argparse
import json
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.io import sha256, write_json
from render_material_modulation_demo import prepare


def projects(output, previous, font, *, tear=False):
    path = prepare(output, previous, font)
    data = json.loads(path.read_text(encoding='utf-8'))
    fft = data['layers'][0]['modulations'][0]['motion']
    peaks = data['layers'][0]['modulations'][1]['motion']
    native = dict(kind='named', pattern='circle', rate=.25)

    def driver(target, interval, source=fft, axis='band_000'):
        return dict(target=target, motion=source, axis=axis, range=interval,
                    curve='linear', smoothing_frames=3)

    data.update(title='Catalogue controls: retained FFT + peak + native movement', layers=[], identity=[])
    data['layers'] = [
        dict(id='ice', type='material', kind='ice', bounds=[0, 0, 480, 270],
            style={'seed': 17, 'resolution': .5}, modulations=[
                driver('style.scale', [.5, 3]), driver('style.drive', [.3, 1], peaks, 'peak'),
                driver('style.glow', [.1, 1.6], native, 'x')]),
        dict(id='petals', type='rudiment', renderer='rangoli', bounds=[0, 270, 480, 540],
            motion=native, style={'radius': .6, 'petal_length': .35, 'glow': .03},
            modulations=[driver('style.petals', [8, 40]), driver('style.angle', [-45, 45], native, 'x'),
                dict(target='style.fill', choices=['#1bd6cfa0', '#ffb744a0'], motion=peaks, axis='peak')]),
    ]
    for key, size in [('shards', (340, 150)), ('grid', (440, 210))]:
        image = Image.new('RGBA', size)
        draw = ImageDraw.Draw(image)
        if key == 'shards':
            draw.text((size[0] / 2, 38), 'GROOVE', font=ImageFont.truetype(str(font), 66),
                      fill='#ffbe58', anchor='mt', stroke_width=1)
        else:
            for y in range(0, size[1], 24):
                for x in range(0, size[0], 24):
                    draw.rectangle((x, y, x + 20, y + 20), fill=(
                        '#139eb5' if (x // 24 + y // 24) % 2 else '#f0ba52'))
        asset = output / 'inputs' / (key + '.png')
        image.save(asset)
        data['layers'].append(dict(id=key, type='sprite', asset=dict(
            path=asset.relative_to(output).as_posix(), sha256=sha256(asset)),
            width=size[0], center=[720, 145 if key == 'shards' else 415]))
    for x, y, label in [(0, 0, 'ICE / scale, intensity, glow'), (480, 0, 'SHATTER / gravity, spin, scatter'),
                         (0, 270, 'RANGOLI / count, colour, angle'), (480, 270, 'WARP / amplitude, phase, opacity')]:
        data['identity'].append(dict(text=label, style=dict(box=[x+12, y+10, x+468, y+42],
            font_size=20, min_font_size=16, colour='#fff4da', panel='#081120dd')))
    nodes = [dict(id=name, type='source') for name in
             ['background', 'layer:ice', 'layer:petals', 'layer:shards', 'layer:grid',
              *(f'identity:{i}' for i in range(4))]]
    nodes += [dict(id='shatter', type='layer_transition', inputs=['layer:shards'],
                   shard_duration=.35, shard_gravity=2, progress=.25),
              dict(id='wave', type='spatial_warp', inputs=['layer:grid'], warp_type='wave',
                   warp_scale=[100, 140], warp_amplitude=[8, 0], warp_border='transparent'),
              dict(id='final', type='composite', inputs=['background', 'layer:ice', 'layer:petals',
                   'shatter', 'wave', *(f'identity:{i}' for i in range(4))])]
    data['effect_graph'] = dict(nodes=nodes, output='final')
    controls = []
    for node, prop, bounds, source, axis in [
        ('shatter', 'shard_gravity', [0, 10], fft, 'band_000'),
        ('shatter', 'shard_spin', [0, 360], peaks, 'peak'),
        ('shatter', 'shard_scatter', [.02, .35], native, 'x'),
        ('wave', 'warp_amplitude.x', [0, 36], fft, 'band_000'),
        ('wave', 'opacity', [.35, 1], peaks, 'peak'),
        ('wave', 'warp_phase', [-3.14, 3.14], native, 'x'),
    ]:
        row = driver('unused', bounds, source, axis)
        row.pop('target')
        controls.append(dict(node=node, property=prop, **row))
    data['effect_graph_controls'] = controls
    if tear:
        node = next(row for row in nodes if row['id'] == 'shatter')
        node.clear()
        node.update(id='tear', type='layer_transition', transition_style='tear',
                    inputs=['layer:shards'], tear_duration=.35, progress=.25)
        final = next(row for row in nodes if row['id'] == 'final')
        final['inputs'] = ['tear' if key == 'shatter' else key for key in final['inputs']]
        data['identity'][1]['text'] = 'TEAR / gravity, spin, separation'
        data['effect_graph_controls'] = [row for row in controls if row['node'] != 'shatter']
        for prop, bounds, source, axis in [
            ('tear_gravity', [0, 10], fft, 'band_000'),
            ('tear_duration', [.15, .65], fft, 'band_000'),
            ('tear_spin', [0, 360], peaks, 'peak'),
            ('tear_separation', [.04, .6], native, 'x'),
            ('tear_open_fraction', [.05, .2], peaks, 'peak'),
        ]:
            row = driver('unused', bounds, source, axis)
            row.pop('target')
            data['effect_graph_controls'].append(dict(node='tear', property=prop, **row))
    write_json(path, data)
    if tear:
        return [('tear', path)]
    temporal = json.loads(json.dumps(data))
    temporal['title'] = 'Bounded native temporal controls'
    temporal['post_effects'] = {'temporal_fx': {
        'motion_echoes': {'count': 3, 'delay_frames': 2, 'strength': .35},
        'directional_blur': {'samples': 3, 'history_frames': 3, 'strength': .25},
        'modulations': [driver('temporal_fx.motion_echoes.shift_x', [-18, 18], native, 'x'),
                        driver('temporal_fx.motion_echoes.decay', [.1, .9]),
                        driver('temporal_fx.directional_blur.distance_px', [0, 12], peaks, 'peak'),
                        driver('temporal_fx.directional_blur.angle_degrees', [-90, 90], native, 'y')]}}
    second = output / 'temporal-project.json'
    write_json(second, temporal)
    return [('catalogue', path), ('temporal', second)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--analysis-demo', type=Path, required=True)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--ffmpeg', required=True)
    parser.add_argument('--tear-only', action='store_true', help='Demonstrate all five native tear movement controls')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for name, path in projects(args.output, args.analysis_demo, args.font, tear=args.tear_only):
        project = Project.load(path)
        owner = Compositor(project)
        try:
            started = time.monotonic()
            for n in range(12):
                owner.frame(n)
            estimate = (time.monotonic() - started) / 12 * project.frame_count
            write_json(args.output / (name + '-ownership.json'), dict(
                owner='active caller', estimated_seconds=estimate, frames=project.frame_count, fps=60))
            if estimate > 900:
                raise RuntimeError('Measured preflight exceeds 15 minutes; use an owned OS scheduler')
            owner.frame(68)[0].save(args.output / (name + '-controls.png'))
            write_json(args.output / (name + '-evidence.json'), owner.evidence())
        finally:
            owner.close()
        destination = args.output / (name + '-render')
        started = time.monotonic()
        render(project, destination, ffmpeg=args.ffmpeg, preset='veryfast', crf=18)
        movie = destination / 'video.mp4'
        checksum = subprocess.run([args.ffmpeg, '-v', 'error', '-i', str(movie), '-map', '0:v:0',
            '-an', '-f', 'framemd5', '-'], check=True, capture_output=True, text=True).stdout
        frames = [row.split(',')[-1].strip() for row in checksum.splitlines() if row and not row.startswith('#')]
        if len(frames) != 240 or len(set(frames)) != 240:
            raise RuntimeError('Expected 240 distinct decoded frames at 60 fps')
        write_json(args.output / (name + '-decoded.json'), dict(frames=240, distinct=240, fps=60,
            render_wall_seconds=time.monotonic() - started, sha256=sha256(movie)))


if __name__ == '__main__':
    main()
